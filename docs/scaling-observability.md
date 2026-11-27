# 多实例与请求观测演示

这份文档描述一个独立的 Docker Compose 演示编排。默认 `docker-compose.yml` 和默认 FastAPI 入口保持不变；多实例部署通过 `deploy/compose.scale.yml` 与 `app.observability_app:app` 显式启用。

## 结构

```text
Browser :8082
    |
  Web UI
    |
Browser API calls -> Nginx :8081 -> api-1 / api-2
                                      |       |
                                      +---+---+
                                          |
                                    PostgreSQL + Redis
                                      |           |
                              worker-business  worker-evaluation
                              celery,business       evaluation
```

API 实例共享 PostgreSQL 和 Redis。`api-2` 等待 `api-1` 健康后再启动，避免两个冷启动进程同时进行首次迁移和演示账号种子初始化；API readiness 同时检查数据库和 Redis。此顺序只降低初始化竞争，不把当前启动逻辑宣称为通用的并行迁移方案。

所有服务使用 `restart: unless-stopped`。Docker Desktop 或 Windows 重启后，Docker 引擎会重新启动此前运行的演示服务；用户明确停止的服务仍保持停止。重新打开应用前可用 `docker compose -p agentflow-scale-demo -f deploy/compose.scale.yml ps` 查看状态。

工作流 Celery 默认队列是 `celery`，因此业务 worker 同时监听 `celery,business`；评测任务由独立 worker 监听 `evaluation`。两者使用 `--pool=solo`。业务 Agent 的租约回收仍由每个 API lifespan 中的 watchdog 启动；数据库状态条件更新和租约 token 用于多实例间领取与旧 worker 写入隔离。此演示不包含生产调度器或多区域故障管理。

## 请求观测

可选纯 ASGI 中间件为每个 HTTP 请求记录一行 JSON：时间、请求 ID、实例 ID、method、path、状态码和耗时。合法的入站 `X-Request-ID` 会被透传；缺失或格式不合法时生成 UUID。响应会带 `X-Request-ID` 和服务端 `X-Instance-Id`。访问 `/health/instance` 可以检查负载均衡实际命中的 API 实例。

日志不记录查询参数、认证头、Cookie、请求体或响应体。流式响应在最后一个 body chunk 完成时写日志；异常中断时保留已发送的 HTTP 状态码并增加异常类型字段。实例 ID 来自服务端 `INSTANCE_ID` 环境变量，不能由客户端选择。

## 启动和清理

以下命令使用专属 Compose project name 和独立命名空间卷。不要移除 `-p agentflow-scale-demo` 后运行 `down -v`。

```powershell
docker compose -p agentflow-scale-demo -f deploy/compose.scale.yml config --quiet
docker compose -p agentflow-scale-demo -f deploy/compose.scale.yml up -d --build
```

演示界面为 `http://localhost:8082`，API 入口为 `http://localhost:8081`。服务就绪后运行：

```powershell
cd backend
.\.venv\Scripts\python.exe -m evaluation.scale_smoke
cd ..
docker compose -p agentflow-scale-demo -f deploy/compose.scale.yml down -v
```

冒烟脚本记录实例分布、请求 ID 唯一数、ready 成功率、失败请求和健康端点 p50/p95，并要求健康端点至少命中两个实例。报告仅在实际运行后生成；失败时也会保存观测结果并返回非零退出码。可从 GitHub Actions 的 `workflow_dispatch` 手动运行同一检查。

## 本机验收状态

2026-11-27 已在本机通过 `docker compose config --quiet`、镜像构建和多实例启动；8 个服务均 healthy。60 组 readiness / instance 检查全部成功，两个 API 实例都命中，请求 ID 120/120 唯一。随后使用演示 Compose 中的 Redis 服务验证自动复启：触发 Redis 进程正常退出后，容器由 `unless-stopped` 策略自动拉起，`RestartCount` 从 0 增至 1，最终状态为 `running / healthy`。本次无法重建完整 API 栈，因为 Docker Hub 对 `python:3.12-slim` 与 `node:22-alpine` 的匿名授权请求超时；API 容器本轮未重复做进程级复启验收。详细合成冒烟记录见 `backend/evaluation/reports/scale-smoke-2026-11-27.md`。这些数据仅是本机合成并发，不代表生产容量或线上流量。

## 边界

**多实例是本地 Docker Compose 演示**，不是 K8s、不是生产部署、不是真实高并发压测；冒烟数据是本地合成并发，不是线上流量或性能基准。

该演示说明 API 共享数据库/队列、请求可关联、实例可辨识，不代表生产级微服务、弹性伸缩、真实流量容量规划或跨团队交付。
