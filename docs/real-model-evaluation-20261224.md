# AgentFlow 企业服务 Agent：真实模型评测与失败修复记录（2026-12-24 至 2026-12-25）

## 范围与方法

- 模型：`deepseek-flash`，通过现有 OpenAI-compatible function calling 路径调用；密钥只注入进程环境，没有写入仓库或报告。
- 数据：`backend/evaluation/business_cases.json` 的 24 个合成企业服务案例，12 条 dev、12 条 test；订单 A101–A103 与两条规则均为合成数据。模型输入不包含 `action`、`fact` 等标签。
- 单轮限制：最多 6 个模型步骤、8 次工具调用、12000 Token、120 秒；每次运行 `repeats=1`。这是工程回归与失败诊断，不是稳定性或总体准确率评测。
- 每份报告保存数据集哈希、运行时哈希、逐轮轨迹、用量、失败样本和 `human_review=pending`。
- 本地全量后端回归：151 passed、1 skipped（2026-12-25）。

## 最终结果

| 运行 | execution_ok | action_correct | tool_contract | citation_correct | contract_pass | P50 / P95 | 完整用量 | 总 Token |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 最终 dev | 12/12 | 12/12 | 12/12 | 12/12 | **12/12** | 2551 / 3476 ms | 12/12 | 36761 |
| 最终 test 回归 | 12/12 | 12/12 | 12/12 | 12/12 | **12/12** | 2452 / 5011 ms | 12/12 | 41042 |

最终 dev 与 test 使用相同的运行时哈希 `614d6cc86f65c5d8d7223f15d500fde4dd332e5c778cfb42923d2e899a63d4ab` 和数据集哈希 `8e27425af11d6bf4c3ecb3cf02a908226810867d82e1bbefe8a312d2319390fc`。[最终 dev 报告](../backend/evaluation/reports/business-real-dev-20261224-guard2.json) · [最终 test 报告](../backend/evaluation/reports/business-real-test-20261224-guard2.json)

**这些是自动契约结果，不是事实正确率。** 两个最终报告的 `semantic_success_rate` 仍为 `null`，各有 12 条 `human_review_pending`；`estimated_cost` 为 `null`。下面的语义问题也说明自动契约通过不等于回答正确。

## 三次真实运行暴露并修复的问题

### 1. 说明文字 + Markdown JSON 曾被旧解析拒绝

首轮 smoke 已完成订单与政策工具调用；第二次回答先写中文说明，末尾才给 Markdown 围栏中的 JSON。旧解析报 `JSONDecodeError`，整条运行失败。[失败报告](../backend/evaluation/reports/business-real-smoke-20261224-format-failure.json)

修复：`agent_runtime._final_json_object` 支持纯 JSON、代码围栏和解释文字后的最后一个 JSON 对象；结果仍须通过 Pydantic Schema、证据与服务端业务规则校验。修复后同一样例自动契约 1/1（2135 Token）。

### 2. 业务校验拒绝后没有修正机会

加入格式修复后首轮 dev 为 11/12：`dev-11` 对运输中订单 A103 套用签收退款规则，被 `validate_order_policy` 拒绝，整个运行失败。[修复前 dev 报告](../backend/evaluation/reports/business-real-dev-20261224-prerepair.json)

修复：`business_agent.run_business` 对最终 Schema、证据或业务校验失败保留拒绝轨迹，并把服务端错误反馈给模型，每条运行最多修正一次；检查点保留修正上下文。随后 dev 自动契约 12/12，`dev-11` 轨迹出现一次 `validation/rejected` 后修正为 `needs_information`。

### 3. 自动契约 12/12 掩盖了“默认订单”语义错误；随后暴露非法 JSON 未修复

原 held-out test 的自动契约为 12/12（[报告](../backend/evaluation/reports/business-real-test-20261224.json)），但逐条阅读回答发现 `test-05`（“包裹一直没送达，帮我查物流。”未提供订单号）调用 `get_order(A101)` 并引用 `order-A101`，回答称“默认查询的 A101”。它的 `needs_information` 动作恰好匹配预期，所以自动分通过；但违背人工标准“先索取订单号”，是明确的语义错误。

修复：`get_order` 只接受用户输入或任务上下文明确出现的订单号；无订单号时拒绝猜测，多个订单号时可以分别查询但不能越权取其它订单。系统提示同步要求缺少订单号时先追问。重跑中 `test-05` 的 `get_order` 被工具层拒绝，最终输出只引用已取的配送规则并请求订单号，不再引用 A101。

加入订单防护后的首次 dev 又出现新失败：`dev-05` 的最终回答不含合法 JSON，运行直接失败（[报告](../backend/evaluation/reports/business-real-dev-20261224-guard.json)）。因此进一步保留 `ModelOutputFormatError` 的原始回答与用量，对非法最终 JSON 也允许同样的单次修正；该次 `dev-05` 最终轨迹记录 `model/invalid_output → validation/rejected → 修正成功`。最终 dev、test 均回到 12/12 自动契约。

## 指标解释与限制

- **评测集状态变了**：原始 test 已用于阅读回答和定位问题，不再是未经诊断的 held-out。原始报告保留；其后的 test 重跑只能作为回归验证。要估计泛化效果，需要新建未查看过的任务集。
- 自动检查只能证明：流程完成、动作字段匹配、工具组合与订单参数满足规则、引用 ID 来自检索结果。`tool_contract_correct_rate` 不是语义级工具调用准确率，`citation_correct_rate` 也不是事实有据性。
- 最终 dev 有一次业务校验修正（`dev-11`）和一次非法 JSON 修正（`dev-05`）；最终 test 的 `test-11` 有一次业务校验修正。修正会消耗额外的模型调用和 Token，已计入最终总 Token。
- 单轮 12 条样例、无重复运行；模型输出有随机性。`test-05` 的语义错误只被人工抽查发现，尚无完整人工复核，不能把自动 12/12 写成任务成功率 100%。
- 仍是合成订单/规则、内存 SQLite、单机；没有接入真实审批、IM、项目系统，也没有多部门用户验证。

## 下一步

1. 导入最终 dev/test JSON 到页面「评测与人工复核」，由本人逐条填写事实正确性、错误类型、备注，再导出复核版；未复核前保持 `semantic_success_rate=null`。
2. 新建未查看过的任务集或扩充真实授权样例做重复实验。修改若来自 test 观察，不要继续把原 test 当无偏 held-out 成绩宣传。

## 复现

真实调用会产生费用，先按 [DeepSeek 配置说明](deepseek-setup.md) 配置，再在 `backend` 执行，输出路径使用新文件：

```powershell
.\.venv\Scripts\python.exe -m app.business_evaluation --mode openai --split dev --repeats 1 --output evaluation/reports/business-real-dev-new.json
.\.venv\Scripts\python.exe -m app.business_evaluation --mode openai --split test --repeats 1 --output evaluation/reports/business-real-test-new.json
```
