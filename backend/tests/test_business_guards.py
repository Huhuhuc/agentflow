import json
import httpx
import pytest
from test_agent import store
from test_business import task
from app.business_agent import snapshot, invoke, run_business
from app.agent_runtime import ModelOutputFormatError, _final_json_object, real_turn
from app.config import settings


@pytest.mark.parametrize("text,status", [
    ("A102 退款需要审核吗？不要生成工单。", "completed"),
    ("A103 配送情况怎样，无需创建工单。", "completed"),
    ("A101 和 A102 退款请给其中一个写申诉。", "needs_information"),
    ("A103 正在运输，能使用退款规则吗？", "needs_information"),
    ("A101 的配送逾期规则？", "needs_information"),
    ("A102 退款申请，请创建工单。", "awaiting_confirmation"),
    ("订单 a101 退款，A101 是我的订单。", "completed"),
])
def test_business_intent_and_applicability(store, text, status):
    run = run_business(store[0], task(store, text))
    assert run.status == status
    if status != "awaiting_confirmation":
        assert not run.result.get("draft")
        assert not any(t.get("name") == "draft_ticket" for t in run.trace)


@pytest.mark.parametrize("text,order,policy", [
    ("A102 退款不要工单", "A102", "refund-v1"),
    ("A102 和 A101 退款生成工单", "A102", "refund-v1"),
    ("A103 退款生成工单", "A103", "refund-v1"),
])
def test_real_tool_requests_cannot_bypass_guards(text, order, policy):
    snap = snapshot(text, "openai")
    evidence = {}
    invoke("get_order", {"order_id": order}, snap, evidence)
    invoke("search_policy", {"query": "退款"}, snap, evidence)
    with pytest.raises(ValueError):
        invoke("draft_ticket", {"order_id": order, "title": "服务工单", "summary": "模型声称可以提交", "evidence_ids": ["order-" + order, policy]}, snap, evidence)


@pytest.mark.parametrize("text,order", [
    ("包裹一直没送达，帮我查物流。", "A101"),
    ("请查询 A102 的物流。", "A101"),
])
def test_get_order_requires_an_order_referenced_by_the_user(text, order):
    with pytest.raises(ValueError, match="order"):
        invoke("get_order", {"order_id": order}, snapshot(text, "openai"), {})


def test_get_order_allows_both_orders_explicitly_named_for_clarification():
    snap = snapshot("A101 或 A102 的退款问题，请帮我看看。", "openai")
    evidence = {}
    assert invoke("get_order", {"order_id": "A101"}, snap, evidence)["order"]["id"] == "A101"
    assert invoke("get_order", {"order_id": "A102"}, snap, evidence)["order"]["id"] == "A102"


def test_model_cannot_answer_with_inapplicable_retrieved_policy(store):
    count = 0
    def bad_model(*_):
        nonlocal count
        count += 1
        if count == 1:
            return {"calls": [{"id": "order", "name": "get_order", "arguments": {"order_id": "A103"}}, {"id": "policy", "name": "search_policy", "arguments": {"query": "退款"}}]}
        return {"result": {"summary": "运输中的订单可以套用签收退款规则", "next_action": "answer", "evidence_ids": ["order-A103", "refund-v1"]}}
    run = run_business(store[0], task(store, "A103 退款政策"), bad_model)
    assert run.status == "failed" and "applicable" in run.error_message


def test_model_gets_one_bounded_repair_after_failed_business_validation(store):
    calls = []
    def model(messages, snap):
        calls.append(messages)
        if len(calls) == 1:
            return {"calls": [
                {"id": "order", "name": "get_order", "arguments": {"order_id": "A103"}},
                {"id": "policy", "name": "search_policy", "arguments": {"query": "退款"}}],
                "tokens": 20, "attempts": 1, "usage": {"prompt_tokens": 15, "completion_tokens": 5}}
        if len(calls) == 2:
            return {"result": {"summary": "运输中订单可以使用签收退款规则", "next_action": "answer",
                               "evidence_ids": ["order-A103", "refund-v1"]},
                    "tokens": 20, "attempts": 1, "usage": {"prompt_tokens": 15, "completion_tokens": 5}}
        assert messages[-1]["role"] == "user"
        assert "未通过服务端校验" in messages[-1]["content"]
        assert messages[-2]["role"] == "assistant"
        return {"result": {"summary": "该订单运输中，退款规则不适用；如需配送帮助请确认。",
                           "next_action": "needs_information", "evidence_ids": []},
                "tokens": 20, "attempts": 1, "usage": {"prompt_tokens": 15, "completion_tokens": 5}}

    run = run_business(store[0], task(store, "A103 尚未签收，退款条件适用吗？"), model)
    assert run.status == "needs_information"
    assert len(calls) == 3
    assert any(t.get("kind") == "validation" and t.get("status") == "rejected" for t in run.trace)
    assert run.result["next_action"] == "needs_information"
    assert run.token_used == 60


def test_model_gets_one_bounded_repair_after_invalid_final_json(store):
    calls = []
    def model(messages, snap):
        calls.append(messages)
        if len(calls) == 1:
            return {"calls": [
                {"id": "order", "name": "get_order", "arguments": {"order_id": "A101"}},
                {"id": "policy", "name": "search_policy", "arguments": {"query": "退款"}}],
                "tokens": 20, "attempts": 1, "usage": {"prompt_tokens": 15, "completion_tokens": 5}}
        if len(calls) == 2:
            raise ModelOutputFormatError("No valid JSON object", content="A101 已签收三天且未使用，可申请退款。",
                                         tokens=20, attempts=1, usage={"prompt_tokens": 15, "completion_tokens": 5})
        assert "未通过输出格式校验" in messages[-1]["content"]
        assert messages[-2]["role"] == "assistant"
        return {"result": {"summary": "A101 已签收 3 天且未使用，可申请退款，申请不等于退款成功。",
                           "next_action": "answer", "evidence_ids": ["order-A101", "refund-v1"]},
                "tokens": 20, "attempts": 1, "usage": {"prompt_tokens": 15, "completion_tokens": 5}}

    run = run_business(store[0], task(store, "A101 退款条件是什么？"), model)
    assert run.status == "completed"
    assert len(calls) == 3
    assert any(t.get("kind") == "model" and t.get("status") == "invalid_output" for t in run.trace)
    assert any(t.get("kind") == "validation" and t.get("status") == "rejected" for t in run.trace)
    assert run.token_used == 60


@pytest.mark.parametrize("endpoint,deepseek", [("https://api.deepseek.com", True), ("https://api.deepseek.com/v1", True), ("https://example.test/v1", False)])
def test_deepseek_request_contract(monkeypatch, endpoint, deepseek):
    monkeypatch.setattr(settings, "openai_base_url", endpoint)
    monkeypatch.setattr(settings, "openai_api_key", "test-key")
    def post(url, json, **kwargs):
        assert (json.get("thinking") == {"type": "disabled"}) == deepseek
        assert url == endpoint + "/chat/completions"
        assert kwargs["headers"]["Authorization"] == "Bearer test-key"
        return httpx.Response(200, request=httpx.Request("POST", url), json={"choices": [{"message": {"content": '```json\n{"summary":"请补充订单号","next_action":"needs_information"}\n```'}}], "usage": {"total_tokens": 30, "prompt_tokens": 20, "completion_tokens": 10}})
    monkeypatch.setattr("app.llm.httpx.post", post)
    response = real_turn([], snapshot("我想退款", "openai"))
    assert response["result"]["next_action"] == "needs_information"
    assert response["usage"]["completion_tokens"] == 10


@pytest.mark.parametrize("content", [
    '{"summary":"ok","next_action":"answer"}',
    '```json\n{"summary":"ok","next_action":"answer"}\n```',
    '说明文字。\n\n```json\n{"summary":"ok","next_action":"answer"}\n```',
    '说明文字，最终结果：{"summary":"ok","next_action":"answer"}',
])
def test_final_json_object_tolerates_provider_wrapping(content):
    assert _final_json_object(content) == {"summary": "ok", "next_action": "answer"}


@pytest.mark.parametrize("content", ['', '没有 JSON 的纯文本', '```json\n{broken}\n```', '[1,2,3]'])
def test_final_json_object_rejects_missing_or_non_object_output(content):
    with pytest.raises(ValueError, match="JSON"):
        _final_json_object(content)


def test_configuration_check_never_echoes_key(monkeypatch):
    from app.check_model import configuration_errors
    monkeypatch.setattr(settings, "openai_api_key", "do-not-echo-this")
    monkeypatch.setattr(settings, "openai_base_url", "https://api.deepseek.com")
    assert configuration_errors() == []
    monkeypatch.setattr(settings, "openai_base_url", "https://api.deepseek.com/incorrect")
    assert "do-not-echo-this" not in json.dumps(configuration_errors())
    monkeypatch.setattr(settings, "openai_api_key", "")
    assert any("Missing" in e for e in configuration_errors())
