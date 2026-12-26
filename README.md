# AgentFlow

## 真实模型评测与失败修复（2026-12-24 至 12-25）

使用 `deepseek-flash` 在 24 个合成企业服务案例上跑通真实工具调用与回答闭环，并修复了三个实测问题：模型在 JSON 前输出说明文字、业务校验拒绝后直接失败、未提供订单号时模型擅自查询默认订单 A101。现在最终 JSON 可提取自说明文字或代码围栏；最终输出格式或业务校验被拒时，最多在预算内给模型一次修正机会；`get_order` 只接受用户明确提供的订单号。

最终回归：dev 12/12、test 12/12 自动契约通过（P50/P95 分别 2551/3476 ms、2452/5011 ms，完整用量合计 36761、41042 Token）。**这些只是自动契约结果，不是准确率**：原始 test 的自动评分曾漏掉“默认查询 A101”的语义错误；test 已用于诊断修复，不再是未查看的 held-out。人工事实复核仍为 pending，`semantic_success_rate` 为 null。详见 [真实模型评测与失败修复记录](docs/real-model-evaluation-20261224.md)。

## 政策索引基础模块（2026-11-02）

新增政策索引状态 API、租户与角色校验、幂等建索引、租约隔离和有次数上限的重试，以及本地 embedding 适配和显式批处理入口。升级数据库后使用：`python -m app.migrations`。

**业务检索默认仍为词法模式。** 已用本地 BGE 权重完成独立离线检索与拒答阈值实验，并接入显式 `RETRIEVAL_MODE=hybrid` 的售后 Agent 实验路径；索引缺失、版本不匹配或 embedding 超时会记录原因并回退到词法，工作台显示检索状态。36 条手工合成查询的结果与边界见 [离线检索评测](docs/retrieval-offline-evaluation.md)；实验不等于生产 RAG 能力。

业务 Agent 现在支持显式 `RETRIEVAL_MODE=hybrid` 实验：仅使用当前租户快照中 ready 且 revision 匹配的政策索引，证据无法映射或索引不完整时会在轨迹中标记 `lexical_fallback`。默认仍为 `lexical`；`RETRIEVAL_ABSTENTION_THRESHOLD` 留空时不按分数拒答。配置示例见 `backend/.env.deepseek.example`。

## 企业售后工作台 v2

**断网后核对提交结果**　新建会话和补充消息使用请求编号。服务端提交成功但响应丢失时，前端通过租户内只读回执找回任务，不自动重发写请求。若无法核实，先刷新查看记录。同一标签页、同一账号和相同输入可重用待确认编号，补充消息还绑定任务及修订号。会话存储只记录摘要与随机编号。关闭标签页会丢失待确认编号，审批仍由独立的版本校验保护。

在 frontend 执行 `npm run test:e2e`，浏览器会在临时数据库中模拟两次提交后断网，验证恢复、工单审核冲突、解决工单和反馈资料检索。

默认页面现支持持久会话、补充信息、租户订单CSV导入、政策文件与版本、可编辑审核工单、处理状态及服务端评测实验。首次点击「加载明确标注的演示数据」即可用Mock完成售后流程。

已接入独立Celery业务/评测队列，增加版本化增量建表、依赖就绪检查、普通登录及GitHub Actions配置。详细操作与验证边界见 [本轮交付说明](docs/service-agent-v2.md)。

## 企业服务 Agent 实习面试版

DeepSeek 接入：在 `backend/.env` 填写密钥，双击 `test-deepseek.bat` 验证一个真实任务。详细步骤和后续评测命令见 [DeepSeek 配置说明](docs/deepseek-setup.md)。

新增默认入口“企业服务 Agent”：订单查询、规则检索、多轮工具调用、证据引用、工单草稿、人工确认/拒绝、取消和失败后检查点恢复。支持无密钥 Mock 演示及真实模型工具调用。具体演示步骤、运行方式及实现边界见 [企业服务 Agent 说明](docs/business-agent.md)。

示例：“订单 A102 为什么无法退款？请生成申诉工单。” 数据为合成订单，工单保存在本地平台。默认仍是关键词检索；hybrid 只作为显式本地实验模式，不代表已经接入生产订单系统或完成线上向量 RAG 验收。

## 反馈处理 Agent

在「反馈处理 Agent → 知识库」创建资料库，上传带游戏版本的 PDF、DOCX、MD 或 TXT。试查原文后点击「使用此库分析反馈」，可对照运行轨迹查看引用位置。升级时重新安装 backend/requirements.txt 并重启服务，容器部署需重建镜像。详见[知识库演示](docs/feedback-agent.md#知识库演示)。

主目录已增加反馈处理 Agent 工作台：真实模式使用 function calling 选择版本资料查询、相似反馈查询与工单草稿工具；Mock 模式提供明确标注的无密钥演示。支持固定运行快照、步骤与调用预算、逐步轨迹、人工确认及离线评估。详见 [实现与演示说明](docs/feedback-agent.md)。游戏策划平台的独立 worktree 尚未整体合并。

默认进入 Agent 工作台，提交反馈后可以检查检索证据、工具结果与待确认草稿，并查看政策检索的模式、耗时、回退原因和拒答状态。确认仅保存本项目工单，不调用外部系统。知识资料和评估样本为合成示例；不能将 Mock 评估写成真实模型准确率。

AgentFlow 是一个适合作品集展示的 AI Agent 工作流编排平台。项目将可视化 React Flow 编辑器、FastAPI 后端、持久化工作流版本、DAG 执行引擎、节点级日志、模型用量统计，以及确定性 Mock LLM 模式组合成一套完整的前后端工程。

## 项目与文档入口

- [项目介绍](docs/project-introduction.md)：项目定位、核心能力、技术方案、演示亮点与简历表述。
- [文档介绍](docs/documentation-guide.md)：仓库文档结构、推荐阅读顺序与各文档用途。

## 核心能力

- 可视化触发器、Agent、条件判断、HTTP、通知和输出节点。
- 画布 Agent 节点支持显式工具白名单、可调提示词与执行预算；启用订单查询/政策检索后执行模型决策、工具观察和最终回答循环，并在运行日志中展示完整轨迹。Mock 可无密钥演示；真实模式使用 OpenAI-compatible function calling，未配置密钥时明确失败。
- DAG 环检测与拓扑执行。
- 发布后不可变的工作流版本。
- 基于 PostgreSQL 的持久化存储，并按租户隔离数据。
- Docker 环境下使用 Redis/Celery 异步执行；本地开发支持 background task 异步执行模式。
- 真实 LLM 网关：通过 `llm_mode` 切换，OpenAI-compatible 模式支持 system/user 提示词模板、温度与 JSON 结构化输出；Mock 模式零 API Key 完整演示。
- LLM 调用具备指数退避重试：仅对 429/408 与 5xx 等瞬时故障及网络异常重试，并优先遵守服务端 `Retry-After`；鉴权、参数等确定性错误立即失败不空转。重试次数支持全局（`LLM_MAX_RETRIES`）与节点级（`config.max_retries`）配置，实际尝试次数写入节点日志。
- 执行终点由图结构推导（取无出边节点，优先 output 类型），条件分支跳过部分终点时仍能取到实际走通分支的结果。
- 执行日志、Token/成本分析、模板能力，以及便于审计的系统架构。

画布 Agent 节点的配置、限制和演示步骤见 [可视化工作流 Agent](docs/visual-workflow-agent.md)。当前内置工具仅支持当前租户的订单查询和政策检索，不执行外部写操作。

## 本地开发

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

```powershell
cd frontend
npm install
npm run dev
```

打开 `http://127.0.0.1:5173`。前端会自动使用演示账号 `demo@agentflow.dev` / `demo1234`。

## Docker Compose

```powershell
docker compose up --build
```

- 产品页面：`http://localhost:8080`
- API 文档：`http://localhost:8000/docs`
- 健康检查：`http://localhost:8000/health/live`

## 演示流程

1. 查看总览看板中的可靠性指标和模型成本指标。
2. 打开 `工作流构建器`，选择一个节点并编辑节点名称。
3. 保存并发布工作流。
4. 点击 `试运行`。
5. 打开 `运行监控`，查看持久化节点日志和 Token 成本。

## 系统架构

```text
React/Vite/React Flow
        |
   FastAPI REST + SSE
        |
Workflow services + DAG engine
        |
PostgreSQL ---- Redis/Celery
        |
OpenAI-compatible / deterministic mock gateway
```

## 验证

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q

cd ..\frontend
npm test
npm run build
```

### 工作台验收

前端回归测试需要 Node.js 22.6+（推荐最新 22 LTS 或 24 LTS），使用内置测试运行器，无需额外安装测试框架。覆盖慢响应覆盖、轮询重叠、页面卸载和登录凭证保留。工作台连接故障会展示重试入口；仅明确的 401 会清除已失效凭证。任务切换会丢弃旧请求的结果，轮询不会抢占手动刷新。

安装后端依赖到 backend/.venv，在 frontend 运行 `npm ci` 和 `npm run test:e2e`。使用已安装的 Chrome，也可通过 E2E_CHANNEL=msedge 选择 Edge，通过 E2E_PYTHON 指定 Python 路径。脚本以临时 SQLite 库和 Mock 模型启动真实 API 及 Vite，用两个浏览器会话检查补充订单、过期选择、历史会话恢复、草稿冲突、审批和解决工单。该检查不调用云端模型，不覆盖 PostgreSQL 多实例并发。

## 简历描述

**AgentFlow - AI 工作流与反馈处理 Agent | 全栈个人项目**

- 基于 React Flow 与 FastAPI 搭建可视化 AI 工作流平台，支持图结构校验、拓扑执行、条件分支、重试、节点日志和工作流版本管理。
- 设计 PostgreSQL 租户隔离、Redis/Celery 异步执行、JWT 鉴权、SSE 状态推送和 Docker Compose 部署方案。
- 实现真实/Mock 双模式 LLM 网关（OpenAI-compatible，支持提示词模板与 JSON 结构化输出），并按错误类型分级重试——瞬时故障指数退避且遵守 `Retry-After`，确定性错误快速失败；Mock 模式使面试官无需付费 API 凭证也能跑通完整演示。
- 构建本地 BGE 离线检索对照：冻结 36 条合成查询，按政策组隔离 dev/test，仅用 dev 校准拒答阈值，并在 test 统计 Recall@5、误答与误拒；发现 RRF 混合策略在 3 条无答案留出样本中误答 2 条，因此未将其设为线上默认检索。
- 为 36 条检索查询增加不含答案标签和数据划分的双人盲审包、原文完整性校验及分歧报告；尚未收到独立复核结果，不据此声称标签已验证。

## 诚实范围说明

生产级计费、数百个第三方连接器、Kubernetes、多人协同编辑，以及完整 RAG 管理后台仍属于路线图内容，本文档不会将它们描述为已完成功能。

## 企业服务 Agent：新增评测与崩溃恢复

双击 `evaluate-business.bat` 生成 Mock 开发集 JSON / CSV / Markdown 报告。在企业服务工作台底部「评测与人工复核」导入 JSON，可检查失败样本、逐条复核并导出。

业务执行现支持租约回收、检查点恢复、过期执行器写入校验及并发确认去重。真实模型评测需配置后端密钥，Mock 成绩不代表模型准确率。

完整运行命令、费用口径和恢复边界见 [企业 Agent 评测与可靠性](docs/business-evaluation-reliability.md)。

「订单与政策」工作区现在支持按租户配置词法/Hybrid 检索和可选拒答阈值。每次政策检索会在运行轨迹中记录候选、引用证据、索引版本、耗时、阈值判定和回退原因；审计字段不会发送给模型。Hybrid 仍需显式启用，并要求当前政策版本索引就绪。
