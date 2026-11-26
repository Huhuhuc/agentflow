import pytest

from app.config import settings
from app.service_catalogue import seed_catalogue
from app.workflow_agent import run_workflow_agent
from test_agent import store
from app.engine import execute_graph
from app.models import Execution, Workflow


@pytest.fixture
def service_tenant(store):
    db, _, user, _ = store
    seed_catalogue(db, user.tenant_id)
    return db, user


def agent_config(**overrides):
    return {"mode": "mock", "tools": ["get_order", "search_policy"], **overrides}


def test_workflow_agent_runs_model_tool_observation_loop_with_tenant_evidence(service_tenant):
    db, user = service_tenant
    result, tokens = run_workflow_agent(db, user.tenant_id, agent_config(),
                                        {"trigger": {"message": "A101 退款条件是什么？"}})

    assert result["agent"]["mode"] == "mock"
    assert result["agent"]["model"] == "deterministic-demo"
    assert result["agent"]["steps"] == 2
    assert result["agent"]["tool_calls"] == 2
    assert [event["kind"] for event in result["agent"]["trace"]] == ["model", "tool", "tool", "model"]
    assert result["next_action"] == "answer"
    assert set(result["evidence_ids"]) == {"order-A101", "refund@1#p1-c1"}
    assert tokens == 0


def test_workflow_agent_never_executes_a_tool_outside_node_allowlist(service_tenant, monkeypatch):
    db, user = service_tenant
    replies = iter([
        {"calls": [{"id": "draft", "name": "draft_ticket", "arguments": {}}], "tokens": 1},
        {"result": {"summary": "工具不可用，需要人工处理。", "evidence_ids": [], "next_action": "needs_information"}, "tokens": 1},
    ])
    monkeypatch.setattr("app.workflow_agent.mock_turn", lambda *_: next(replies))

    result, _ = run_workflow_agent(db, user.tenant_id, agent_config(), {"trigger": {"message": "申请退款"}})

    tool_event = next(event for event in result["agent"]["trace"] if event["kind"] == "tool")
    assert tool_event["status"] == "failed"
    assert "not enabled" in tool_event["output"]["error"]
    assert result["next_action"] == "needs_information"


def test_workflow_agent_explains_read_only_boundary_for_ticket_requests(service_tenant):
    db, user = service_tenant
    result, _ = run_workflow_agent(db, user.tenant_id, agent_config(),
                                   {"trigger": {"message": "A101 退款并创建工单"}})

    assert result["next_action"] == "needs_information"
    assert "不能创建或提交工单" in result["summary"]
    assert all(event.get("name") != "draft_ticket" for event in result["agent"]["trace"])


def test_openai_mode_rejects_missing_key_without_falling_back(service_tenant, monkeypatch):
    db, user = service_tenant
    monkeypatch.setattr(settings, "openai_api_key", "")
    with pytest.raises(ValueError, match="no silent Mock fallback"):
        run_workflow_agent(db, user.tenant_id, agent_config(mode="openai"),
                           {"trigger": {"message": "A101 退款"}})


def test_openai_mode_uses_function_call_runtime_and_node_model(service_tenant, monkeypatch):
    db, user = service_tenant
    monkeypatch.setattr(settings, "openai_api_key", "test-key")
    responses = iter([
        {"calls": [
            {"id": "order", "name": "get_order", "arguments": {"order_id": "A101"}},
            {"id": "policy", "name": "search_policy", "arguments": {"query": "退款"}},
        ], "tokens": 8, "attempts": 1},
        {"result": {"summary": "订单符合申请条件，仍需人工审核。", "evidence_ids": ["order-A101", "refund@1#p1-c1"], "next_action": "answer"}, "tokens": 5, "attempts": 1},
    ])
    calls = []

    def fake_real_turn(messages, snapshot):
        calls.append((messages, snapshot))
        return next(responses)

    monkeypatch.setattr("app.workflow_agent.real_turn", fake_real_turn)
    result, tokens = run_workflow_agent(db, user.tenant_id,
                                        agent_config(mode="openai", model="test-model"),
                                        {"trigger": {"message": "A101 退款条件是什么？"}})

    assert len(calls) == 2
    assert all(call[1]["mode"] == "openai" and call[1]["model"] == "test-model" for call in calls)
    assert {tool["function"]["name"] for tool in calls[0][1]["tools"]} == {"get_order", "search_policy"}
    assert result["agent"]["mode"] == "openai"
    assert result["agent"]["model"] == "test-model"
    assert tokens == 13


def test_agent_rejects_invalid_budget_and_unknown_tools(service_tenant):
    db, user = service_tenant
    with pytest.raises(ValueError, match="Unsupported Agent tool"):
        run_workflow_agent(db, user.tenant_id, agent_config(tools=["delete_order"]),
                           {"trigger": {"message": "A101"}})
    with pytest.raises(ValueError, match="max_steps"):
        run_workflow_agent(db, user.tenant_id, agent_config(max_steps=9),
                           {"trigger": {"message": "A101"}})


def test_workflow_engine_executes_tool_agent_and_persists_trace(service_tenant):
    db, user = service_tenant
    graph = {
        "nodes": [
            {"id": "trigger", "type": "trigger", "data": {"label": "输入", "config": {}}},
            {"id": "agent", "type": "agent", "data": {"label": "售后 Agent", "config": agent_config()}},
            {"id": "output", "type": "output", "data": {"label": "结果", "config": {"template": "{{agent.summary}}"}}},
        ],
        "edges": [
            {"source": "trigger", "target": "agent"},
            {"source": "agent", "target": "output"},
        ],
    }
    workflow = Workflow(tenant_id=user.tenant_id, name="工具 Agent 测试", graph=graph)
    db.add(workflow)
    db.flush()
    execution = Execution(tenant_id=user.tenant_id, workflow_id=workflow.id,
                          input_data={"message": "A101 退款条件是什么？"})
    db.add(execution)
    db.commit()

    completed = execute_graph(db, execution, graph)

    assert completed.status == "success"
    agent_log = next(log for log in completed.logs if log.node_id == "agent")
    assert agent_log.output_data["agent"]["mode"] == "mock"
    assert [event["kind"] for event in agent_log.output_data["agent"]["trace"]] == [
        "model", "tool", "tool", "model"
    ]
    assert "订单 A101" in completed.output_data["result"]


def test_budget_failure_keeps_partial_agent_trace_and_tokens(service_tenant, monkeypatch):
    db, user = service_tenant
    responses = iter([
        {"calls": [{"id": "order", "name": "get_order", "arguments": {"order_id": "A101"}}], "tokens": 4},
        {"result": {"summary": "订单已核验，可申请退款。", "evidence_ids": ["order-A101"], "next_action": "answer"}, "tokens": 6},
    ])
    monkeypatch.setattr("app.workflow_agent.mock_turn", lambda *_: next(responses))
    graph = {
        "nodes": [
            {"id": "trigger", "type": "trigger", "data": {"config": {}}},
            {"id": "agent", "type": "agent", "data": {"label": "售后 Agent", "config": agent_config(max_tokens=5)}},
        ],
        "edges": [{"source": "trigger", "target": "agent"}],
    }
    workflow = Workflow(tenant_id=user.tenant_id, name="预算失败测试", graph=graph)
    db.add(workflow)
    db.flush()
    execution = Execution(tenant_id=user.tenant_id, workflow_id=workflow.id,
                          input_data={"message": "A101 退款"})
    db.add(execution)
    db.commit()

    completed = execute_graph(db, execution, graph)

    assert completed.status == "failed"
    assert "token budget" in completed.error_message.lower()
    agent_log = next(log for log in completed.logs if log.node_id == "agent")
    assert agent_log.token_used == 10
    assert completed.cost > 0
    assert agent_log.output_data["agent"]["stopped_by"] == "token_budget"
    assert [event["kind"] for event in agent_log.output_data["agent"]["trace"]] == [
        "model", "tool", "model"
    ]
