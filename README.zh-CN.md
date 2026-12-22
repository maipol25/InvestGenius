# InvestGenius（投资天才）— 多智能体港美股投研与财报 Hybrid RAG 终端

[English](README.md) | **简体中文**

> **免责声明**：*本项目仅用于信息整理与投资研究参考，不构成任何持牌投资建议。*

**InvestGenius（投资天才）** 是一款面向长期价值投资者的中英双语（**EN / 中文**）生产级多智能体股票与 ETF 投研终端。系统坚持 **“确定性 Python 财务计算与 LLM 叙事生成彻底分离”** 的工程原则，结合 **PostgreSQL `pgvector` + BM25 混合检索财报知识库** 与纯 Python **Critic Guardrail 自动防幻觉护栏**，在每份研报输出前逐一核验财务数字与新闻链接。

---

## 快速上手（本地零 Docker，1 条命令启动）

本地开发默认使用零配置 **SQLite**，无需安装 Docker 或 PostgreSQL 即可一键跑通完整体验。

### 1. 克隆并配置环境变量

```bash
git clone https://github.com/maipol25/InvestGenius.git
cd InvestGenius
cp .env.example .env
# 编辑 .env，填入 OPENROUTER_API_KEY（可在 https://openrouter.ai 免费申请）
```

### 2. 一键启动

- **Windows**：双击 `start.bat`，或在终端执行：
  ```powershell
  .\start.bat
  ```
- **macOS / Linux**：
  ```bash
  ./start.sh
  ```

启动器会自动创建 `.venv`、安装后端依赖、启动 FastAPI 与前端并打开浏览器。内置 5 份中英双语预置研报（`VOO`、`QQQM`、`AAPL`、`NVDA`、`TTWO`），**`<500ms` 秒开且零 LLM 消耗**。

> **提示**：如已有 Python 环境，可直接运行 `python run.py`（加 `--dev` 可开启 Vite 前端热更新）。

---

## 核心工程亮点

- **确定性财务计算 + 零幻觉 Critic Guardrail**：所有核心估值指标（质量×估值 4 象限防价值陷阱评分、3 年价格分位、200 日均线、年化复合增长率 CAGR、最大回撤等）均通过自研 FastMCP 工具由纯 Python 计算。报告输出前经纯 Python `critic_guardrail_node` 逐一比对每个数字（±1.5% 容差）与新闻 URL，不通过自动携错误清单打回重写（最多 2 次）——相比裸大模型 Baseline，数值对齐率从 **25.7% 提升至 99.1%**。
- **资产类型自动路由（个股 vs ETF）与港股跨币种归一化**：自动区分个股与 ETF（`VOO`、`QQQM` 等切换为费率/3 年年化/前十大持仓集中度），针对负 PE 标的（如 `TTWO`）自动降级采用 Forward PE / P/S / 现金债务比；自动识别港股交易币种（HKD）与财报币种（CNY/USD）错配（如 `0700.HK`、`9988.HK`），实时换算汇率并展示币种审计标识。
- **LangGraph 并行编排 + Checkpointer 存档 + 可选 HITL（指定分析重点）**：并行扇出 `quant_agent` 与 `news_agent` 缩短延迟；内置 **Checkpointer** 状态持久化，支持开启 **「指定分析重点（Human-in-the-Loop）」** 开关——初筛行情与新闻后暂停，由用户选定研判方向后从检查点直接续跑（`/api/analyze/resume`），**不重复抓取行情和新闻**；底层 OpenRouter 路由自带并发信号量、429/5xx 退避重试、多模型降级与 1-shot Pydantic JSON 自动修复。
- **财报 / 研报 Hybrid RAG 知识库（`PostgreSQL pgvector` + `BM25` + `RRF`）**：支持按股票代码上传 10-K / 港交所年报 PDF 或研报，生产环境原生调用 PostgreSQL `pgvector`（HNSW 向量索引）+ `tsvector`（GIN 全文检索 BM25）结合 **RRF 融合与金融术语精排**，在 AI Copilot 与深度报告中提供精确到**页码（`p.X-Y`）**的原文引用。
- **AI 可观测性、零 Token 持仓监控与企业级 CI/CD**：接入 **Langfuse（OpenTelemetry）** 实时追踪全链路耗时、Prompt、Token 费用与 Guardrail 评分（自动隔离 `pytest` 测试）；采用 **Alembic** 管理数据库迁移；内置纯 Python **零 Token 每日持仓异动巡检**（支持 Telegram / Webhook 推送）；配备 **32 条 pytest 自动化测试** 与 **GitHub Actions → GHCR 多阶段 Docker CI/CD**，2 容器生产实测仅占 **277 MiB** 内存。
- **简易版 / 专业终端双模式 + 多模态 AI 投研助手**：一键切换零术语 **简易版**、暗色 **专业终端** 与多币种 **持仓看板**；内置可拖拽缩放的 **AI Copilot**（支持截图、PDF、Excel 上传分析）与可选 HMAC 签名登录门禁。

---

## 系统架构

```mermaid
flowchart TD
    UI["Vite + React + TypeScript + Tailwind (中英双语)\nMulti-Stage Docker 镜像由 FastAPI 托管"]
    API["FastAPI REST & SSE 流式接口\n登录门禁 + 限流 + Hybrid RAG + 异动巡检"]
    DB[("SQLite (本地) 或 PostgreSQL 16 + pgvector (VPS)\nreports | market_cache | research_documents | research_chunks")]
    OBS["Langfuse (OpenTelemetry)\n链路追踪 · 耗时 · Token 费用 · Guardrail 评分"]

    UI <-->|"REST + SSE 流式推送"| API
    API <--> DB
    API -.->|"后台异步上报"| OBS

    subgraph LG["LangGraph 多智能体状态机 (Checkpointer + 可选 HITL)"]
        P["1. planner_node\n标的校验与 3 条风险检索词"]
        Q["2a. quant_agent_node\n确定性财务指标与港股 FX 归一化"]
        N["2b. news_agent_node\n近 90 天催化事件与 SEC EDGAR 公告"]
        H{"3. hitl_review_node\n可选暂停：用户指定分析重点"}
        S["4. strategy_and_debate_node\nPython 信号灯 + Hybrid RAG + 多空辩论"]
        G{"5. critic_guardrail_node\n纯 Python 数值与 URL 零幻觉质检"}
        C["6. composer_node\n生成最终 AnalysisReport"]

        P --> Q
        P --> N
        Q --> H
        N --> H
        H --> S
        S --> G
        G -->|"未通过且重试 < 2\n(自动打回纠错)"| S
        G -->|"通过 (或重试 >= 2)"| C
    end

    MCP1["FastMCP: market-data-mcp\nyfinance + 腾讯财经 429 降级 + 汇率归一化"]
    MCP2["FastMCP: news-intel-mcp\nyfinance 新闻 + DuckDuckGo + SEC EDGAR"]
    RAG["Hybrid RAG 引擎\npgvector HNSW + BM25 tsvector + RRF + 精排"]
    LLM["抗限流 OpenRouter 路由\n并发信号量 + 退避重试 + 多模型降级 + JSON 修复"]

    API --> P
    P -.-> MCP1
    Q -.-> MCP1
    N -.-> MCP2
    S -.-> RAG
    RAG <--> DB
    P -.-> LLM
    S -.-> LLM
    C --> API
```

---

## 量化评测基准（`evals/run_eval.py`）

基于 `evals/tickers_30.json` 分层抽样（美股 `AAPL`、`MSFT`；需汇率归一化的港股 `0700.HK`、`9988.HK`；美股 ETF `VOO`、`QQQM`），对比 **裸大模型对照组（Baseline Direct-LLM）** 与 **InvestGenius（MCP + Python 计算 + Critic Guardrail）**：

| 评测指标 | 裸大模型对照组 (Baseline) | InvestGenius（MCP + Python + 护栏） |
| :--- | :---: | :---: |
| **财务数值对齐准确率** | 25.7% (9 / 35) | **99.1% (112 / 113)** |
| **零幻觉报告通过率** | 0.0% | **83.3%** *(含自动打回自纠错)* |
| **端到端耗时 (P50 / P95)** | 串行估算: 28.7s / 39.6s | **并行实测: 28.5s / 39.3s** |
| **单份报告平均 Token** | — | ~10,850 tokens (8,541 输入 + 2,309 输出) |
| **单份报告平均成本** | — | **$0.00**（`:free` 模型）/ **~$0.0026**（Flash 付费等效） |

自行运行完整 30 标的基准测试（支持加 `--judge` 开启 LLM-as-a-Judge 1–5 分多维评分）：

```bash
python evals/run_eval.py --limit 30 --judge
```

---

## 自动化测试与命令行运行

```bash
# 运行全部 32 条 pytest 测试（MCP、汇率归一化、护栏、Hybrid RAG、HITL 断点续跑、零 Token 监控、Alembic、Langfuse）
pytest backend/tests/

# 校验 Alembic 数据库迁移
alembic -c backend/alembic.ini upgrade head

# 命令行直接分析任意美股/港股/ETF
python backend/app/agents/cli_run.py NVDA
python backend/app/agents/cli_run.py 0700.HK --lang zh
```

---

## 生产部署（Multi-Stage Docker + GHCR CI/CD — 实测仅 277 MiB 内存）

> **低配 VPS 铁律**：绝不在 2GB 内存 VPS 上跑 `npm run build` 或 `docker build`。每次 push 到 `main` 分支后，GitHub Actions 会自动在云端跑完 **32 条 pytest + Alembic 升降级校验 + 前端编译**，并推送不可变多阶段镜像到 **GHCR**（`ghcr.io/maipol25/investgenius:latest` 与 `:<git-sha>`）。

```bash
# 在 2C2G Linux VPS 上直接拉取云端预构建镜像 + pgvector/postgres16 启动
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
docker stats --no-stream
# 生产实测内存：investgenius-app (~215 MiB) + investgenius-postgres (~62 MiB) = ~277 MiB
```

### 私人持仓安全隔离（绝不入库 Git / Docker 镜像）

个人持仓保存在本地或 VPS 硬盘的 `backend/data/private_portfolio.json`（已被 `.gitignore` 与 `.dockerignore` 双重排除），容器通过 Volume 挂载读写，配合 `.env` 中的 `AUTH_USERNAME` / `AUTH_PASSWORD` 登录门禁保护隐私。

---

## 项目目录结构

```text
InvestGenius/
├── Dockerfile                   # 多阶段生产镜像（Node 20 编译前端 -> Python 3.12 运行时）
├── docker-compose.prod.yml      # 实测 277 MiB 双容器生产编排（GHCR 应用 + pgvector/postgres16）
├── .github/workflows/ci.yml     # CI/CD：32 pytest + Alembic 校验 + 前端构建 + GHCR 自动发布
├── run.py                       # 跨平台零 Docker 本地启动器（SQLite）
├── start.bat / start.sh         # 一键本地启动脚本
├── scripts/
│   ├── backup_db.sh             # 每日定时数据库备份脚本（支持 SQLite / pg_dump，保留 14 天）
│   └── deploy_vps.ps1           # 可选裸机 systemd 部署脚本
├── mcp_servers/
│   ├── market_data_mcp/         # FastMCP：个股/ETF 路由、港股汇率归一化、4 象限估值评分
│   └── news_intel_mcp/          # FastMCP：近 90 天 yfinance + DuckDuckGo + SEC EDGAR
├── backend/
│   ├── alembic/                 # 异步 Alembic 迁移（0001 基础表 + 0002 pgvector/tsvector 财报库）
│   ├── app/
│   │   ├── main.py              # FastAPI 入口、鉴权中间件、定时巡检与静态 SPA 托管
│   │   ├── auth.py              # 无状态 HMAC-SHA256 Cookie 登录鉴权
│   │   ├── observability.py     # Langfuse (OpenTelemetry) 全链路埋点 + pytest 自动隔离
│   │   ├── llm/router.py        # 抗限流 OpenRouter 路由（信号量 + 退避 + 降级 + JSON 修复）
│   │   ├── agents/              # LangGraph 状态机、Checkpointer、HITL 节点与防幻觉护栏
│   │   ├── rag/                 # Hybrid RAG（pgvector HNSW + BM25 tsvector + RRF + 精排）
│   │   ├── monitor/alerts.py    # 纯 Python 零 Token 持仓异动巡检（Telegram / Webhook）
│   │   ├── db/                  # 异步 SQLAlchemy（SQLite / PostgreSQL）、缓存与限流
│   │   ├── strategies/          # 3 套可编辑投资策略（中英双语）
│   │   └── api/routes.py        # REST + SSE 流式 + HITL 续跑 + RAG + 异动巡检接口
│   └── tests/                   # 32 条 pytest 自动化测试
├── frontend/                    # Vite + React + TypeScript + Tailwind + Recharts（中英双语）
└── evals/                       # 30 标的评测集与自动化评测脚本（含 LLM-as-a-Judge）
```

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
