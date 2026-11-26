# 可视化工作流 Agent

画布中的 Agent 节点可以配置模型模式、模型名、System/User Prompt、只读工具白名单和执行预算。节点启用 `get_order` 或 `search_policy` 后，工作流引擎会运行“模型决策 → 工具执行 → 观察结果 → 最终回答”循环；不启用工具时保留旧的一次 LLM 节点行为，便于兼容已有工作流。

## 配置与运行

1. 在工作流构建器选择 Agent 节点。
2. 选择 `Mock` 做无密钥演示，或选择 `真实模型` 使用服务端 OpenAI-compatible 配置。真实模式要求后端 `.env` 已配置 `OPENAI_API_KEY`、`OPENAI_BASE_URL` 和 `OPENAI_MODEL`；节点配置不能覆盖或暴露密钥。
3. 只勾选任务需要的只读工具。订单和政策数据按当前登录用户的租户读取。
4. 设置最大推理轮数、工具调用数、Token 和时间预算，保存草稿后点击试运行。
5. 到“运行监控”展开 Agent 节点日志，检查模型轮次、工具参数/结果、耗时、Token、预算和停止原因。预算或模型错误时，已完成的部分轨迹也会保存。

## 执行边界

- 可用工具只有 `get_order` 与 `search_policy`，并在后端再次校验节点白名单；未知工具不会执行。
- 工具只读取当前租户订单和政策，不会创建工单、修改订单或调用外部通知/HTTP 服务。
- 最终回答只能引用本轮实际取回的证据。无证据回答、伪造证据引用和创建工单动作会被服务端拒绝。
- Mock 是用于可重复流程演示的规则驱动适配器，不代表 LLM 质量或模型评测结果。真实模式的模型和凭证由服务端环境变量控制。
- 节点日志保存结构化轨迹；模型请求失败、Token/时间/工具/轮数预算停止时，记录可用的部分轨迹、Token 用量和停止原因。

## 验证

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests\test_workflow_agent.py -q
.\.venv\Scripts\python.exe -m pytest -q

cd ..\frontend
npm run build
```
