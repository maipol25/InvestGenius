# InvestGenius — 企业级演进与项目更新期望文档 (Upgrade Roadmap)

> **项目定位**：私人自用 + 模拟企业内部生产软件标准（Internal AI Equity Research Platform），同时作为香港 AI Engineer / AI Application Engineer 求职的核心差异化代表作（与工作经历中的 FSA 课程 RAG 平台形成互补）。
>
> **核心原则**：
> 1. **先清晰、后动手**：每个模块上线前先明确「真实自用价值」「成本与资源开销」「面试/简历含金量」。
> 2. **严格成本与内存控制**：适配 **2 vCPU / 2GB RAM** Linux VPS，LLM 成本可控（优先确定性 Python 计算与免费/低价模型，杜绝无意义 Token 燃烧）。
> 3. **高质量工程流程**：按企业级标准交付（容器化部署、数据库迁移、CI 自动质检、可观测性、量化评测）。

---

## 一、与现有工作经历（FSA）的能力互补矩阵

| 维度 | 工作经历：FSA（CityU 300 人试点） | 项目经历：InvestGenius（内部投研系统） |
| :--- | :--- | :--- |
| **核心 AI 范式** | 单 Agent 文档 RAG（Chroma + 本地 ONNX） | **Multi-Agent 编排（LangGraph）+ FastMCP 工具层 + Hybrid RAG** |
| **前端技术栈** | 原生 HTML / CSS / JS 单进程 | **React + TypeScript + Tailwind + Recharts** |
| **存储与部署** | SQLite + 裸机 systemd | **Docker Compose + PostgreSQL (`pgvector`) + Nginx** |
| **工程治理** | 121 条 pytest + 成本面板 + 排障闭环 | **Langfuse 可观测性 + GitHub Actions CI + Alembic 迁移 + 30-Ticker Eval** |
| **行业赛道** | 教育知识库问答 | **港美股金融投研（香港招聘最高需求赛道）** |

---

## 二、五大待讨论与迭代模块清单（按优先级 & 决策状态）

> 状态说明：`[待确认]` 需求讨论中 · `[已确认]` 纳入计划 · `[暂缓/砍掉]` 暂不做 · `[已完成]` 已上线验证

### 模块 1：财报 / 研报 Hybrid RAG（PostgreSQL `pgvector` + BM25 + Reranker）
- **状态**：`[已完成]`（Sprint 2 已落地 Alembic 0002 迁移、`pgvector`+`tsvector`/BM25+RRF+Reranker 引擎、API 路由、Copilot/Graph 接入与前端财报库）
- **通俗目标**：把公司年报（10-K / 港交所年报 PDF）和个人研报存进 PostgreSQL，同时用 **关键词精确匹配（BM25）+ 语义向量搜索（`pgvector`）** 混合检索，再精排，让分析报告和 Copilot 能精准引用财报原话与页码。
- **可行性与成本**：
  - 数据库直接将现有 `postgres:16-alpine` 换为 `pgvector/pgvector:pg16`，**不额外增加 Chroma 进程，0 额外服务器费用**；
  - 内存预算仍控在 `~150MB` 以内。
- **自用价值**：深度分析个股时，不再只看行情数字和简短新闻，能直接查证财报细节。
- **简历/面试加分**：直接补齐香港 AI Engineer JD 高频词 `PostgreSQL + pgvector`、`Hybrid Search (BM25 + Vector + RRF)`、`Reranker`。

### 模块 2：AI 专用可观测性后台（Langfuse Tracing & Cost Dashboard）
- **状态**：`[已完成]`（Sprint 1 已落地 `backend/app/observability.py` + Router/Graph 埋点 + 单元测试）
- **通俗目标**：接入专业开源 AI 监控平台 **Langfuse**，相当于给 Multi-Agent 装上“黑匣子 + 自动化后台 Dashboard”——无需手写前端后台页面，即可可视化追踪每个 Agent 节点的耗时、完整 Prompt/输出、Guardrail 重试原因、Token 消耗与费用。
- **可行性与成本**：
  - 使用 Langfuse 官方免费云端版（每月 5 万条免费观测额度），**0 美元费用、0 VPS 内存占用**；
  - 仅需在 Python LLM Router / LangGraph 回调处加少量埋点代码（约 0.5 天完成）。
- **自用价值**：出 Bug 或模型变慢时一秒定位是哪个节点、哪句 Prompt 出问题，清楚掌握每笔开销。
- **简历/面试加分**：直击中大厂面试必问题——“Multi-Agent 线上出现幻觉、超时或费用异常如何追踪排障？”

### 模块 3：LangGraph 进阶（Checkpointer 持久化存档 + Human-in-the-Loop 交互确认）
- **状态**：`[已完成]`（Sprint 3 已落地 `MemorySaver` Checkpointer、`hitl_review_node` (`interrupt`)、`/api/analyze/resume` 断点续跑接口与前端「老板确认 (HITL)」开关/确认卡片）
- **通俗目标**：
  1. **Checkpointer（游戏存档点）**：把 LangGraph 每一步执行状态持久化到数据库，支持断线恢复、历史推演回溯，不必因局部失败从头重跑烧钱。
  2. **Human-in-the-Loop（关键节点问老板）**：提供可选开关——在扫描完基础数据后先暂停，让用户勾选本次最关心的维度（如估值安全边际 / 财报风险 / 成长性），再继续多空辩论与成文。
- **可行性与成本**：
  - 复用现有 PostgreSQL，**0 额外基础设施成本**；
  - HITL 做成可选开关，不增加额外 Token（聚焦重点后报告质量反而更高）。
- **简历/面试加分**：证明真正掌握 LangGraph 的核心生产特性（`StateGraph` + `Parallel Fan-out` + `Conditional Retry` + `Checkpointer` + `HITL`），而不是把 LangGraph 当普通函数调用。

### 模块 4：持仓每日自动巡检与异动推送（低成本零 Token 触发 + 暂缓 Redis）
- **状态**：`[已完成]`（Sprint 4 已落地纯 Python 零 Token 持仓异常扫描器、`POST /api/alerts/scan`、Telegram/Webhook 推送与轻量 `asyncio` 每日定时巡检）
- **通俗目标**：每天港美股收盘后，后台定时用**纯 Python 免费扫描**持仓和自选股的估值温度计、200 日线与异常涨跌幅；**仅在触发阈值时**推送提醒到 Telegram / 邮件（用户想看深度解读再手动点 AI 分析）。
- **可行性与成本**：
  - **Token 成本几乎为 0**（不触发绝不调 LLM）；
  - **关于 Redis**：对 1 人私人使用**非必需**（PostgreSQL 缓存表已够快）；若仅为异步队列/缓存简历加分，可限制 `redis:alpine` 内存 `25MB`，不会拖慢系统；也可先用轻量 APScheduler，后续按需再加 Redis。
- **自用价值**：让系统从“想起来才打开的工具”变成“每天主动帮你盯盘的私人投研助理”。

### 模块 5：企业级工程底座与自动化流程（Docker Compose + Alembic + GitHub Actions CI + 备份/HTTPS + 30-Ticker Eval）
- **状态**：`[已完成]`（CI、Docker `pgvector`、Alembic、`scripts/backup_db.sh` 自动备份、LLM-as-a-Judge 评测均已落地）
- **通俗目标**：把项目从“本地能跑”升级为“符合企业生产交付规范”的内部软件：
  1. **Docker Compose 生产部署**：容器化隔离 Nginx / FastAPI / PostgreSQL，硬锁内存上限防 2G VPS 宕机；
  2. **Alembic 数据库迁移**：给数据库表结构加上“Git 式版本管理”，以后新增字段不删库、不丢历史投研记录；
  3. **GitHub Actions CI**：每次 `git push` 自动跑 `pytest` + 前端 `tsc`/构建质检，拦截带 Bug 代码；
  4. **HTTPS + 自动定时备份**：加密传输登录密码，定时自动备份数据库防数据丢失；
  5. **完整 30-Ticker Eval（+ LLM-as-a-Judge）**：把评测从 6 只标的扩到 30 只，并补上 AI 裁判评分，固化简历硬核数据。
- **可行性与成本**：全部基于免费开源工具与 GitHub 免费 CI 额度，**0 额外现金成本**。
- **简历/面试加分**：这是香港正规企业区分“个人 Demo 玩家”和“成熟 AI/后端工程师”的核心门槛。

---

## 三、已确认的四阶段 Sprint 施工蓝图（一步一步验收）

| Sprint | 核心交付 | 验收标准 | 状态 |
| :--- | :--- | :--- | :---: |
| **Sprint 1：企业底座 + 黑匣子** | ① GitHub Actions CI（`pytest` + `tsc` + `build`）；<br>② Docker Compose 切 `pgvector/pgvector:pg16` + **Alembic** 初始迁移；<br>③ 接入 **Langfuse** 全链路观测回调（无 Key 静默跳过）；<br>④ 清理 `ValueGuard` 旧名与 `.gitignore`。 | CI 绿灯；`alembic upgrade head` 通过；Langfuse 后台看到完整多 Agent Trace 与耗时/Token | `[已完成]` |
| **Sprint 2：财报 Hybrid RAG** | ① 通过 **Alembic** 新增财报文档/切块表（`pgvector` + `tsvector`）；<br>② 财报 PDF 上传与管理界面（按 ticker 归档）；<br>③ **BM25 + 向量 + RRF 融合 + 轻量 Reranker** 混合检索；<br>④ 接入分析报告与 Copilot（带页码引用）。 | 上传财报 PDF 后能精准命中金融术语与语义问题并返回页码；单测全通过 | `[已完成]` |
| **Sprint 3：LangGraph 进阶编排** | ① 接入 **Checkpointer**（`AsyncPostgresSaver` / `AsyncSqliteSaver`）持久化状态；<br>② 增加可选 **HITL（`interrupt`）** 开关：初筛后暂停由老板选关注维度，点击后断点续跑。 | 自动模式零退化；HITL 暂停→确认→续跑全链路打通；单测通过 | `[已完成]` |
| **Sprint 4：自动巡检 + 30-Eval + 上 VPS** | ① **每日零 Token 持仓巡检** + Telegram/Webhook 异动推送；<br>② 升级 `evals/` 加 **LLM-as-a-Judge**；<br>③ 升级 `deploy_vps.ps1` + **每日自动备份脚本 `scripts/backup_db.sh`**。 | 32/32 pytest 全过；零 Token 巡检与备份脚本就绪；一键上 VPS | `[已完成]` |

---

## 四、变更与决策日志

- **2026-12-21**：创建初始期望文档，逐项澄清 5 大模块的原理、成本与可行性。
- **2026-12-21**：负责人确认 5 大模块全部纳入，采用 **4-Sprint 渐进式交付**（每步独立测试验收，暂不上 Redis 保持 2C2G 轻量稳定）。
- **2026-12-21**：**Sprint 1 完成并验收通过**（24/24 pytest 零警告全过、Alembic 升降级验证通过、前端 `tsc + build` 通过、CI & Langfuse & `pgvector` Docker 就绪）。
- **2026-12-21**：**Sprint 2 完成并验收通过**（28/28 pytest 全过、Alembic `0002_research_documents` 升降级验证通过、Hybrid RAG `pgvector+BM25+RRF+Reranker` 已接入 Copilot/LangGraph/前端财报库，前端构建通过）。
- **2026-12-21**：**Sprint 3 完成并验收通过**（29/29 pytest 全过，新增 `test_hitl_checkpoint.py` 验证断点续跑绝不重复执行 quant/news；前端 HITL 开关与老板拍板卡片构建通过）。
- **2026-12-21**：**Sprint 4 完成并验收通过**（32/32 pytest 全过；新增纯 Python 零 Token 持仓异动监控与 Telegram/Webhook 推送、`evals/` LLM-as-a-Judge 裁判、数据库自动备份脚本 `scripts/backup_db.sh`）。
