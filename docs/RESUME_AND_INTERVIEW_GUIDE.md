# InvestGenius（投资天才）— 简历写法与 AI Engineer 面试复盘手册

> **定位**：与工作经历（CityU 300 人 FSA 课程 RAG 助教）形成完美互补的 **企业级 Multi-Agent 金融投研与全栈 AI 工程代表作**。  
> **适用岗位**：香港 / 大湾区 AI Engineer、AI Application Engineer、FinTech AI Developer、Full-Stack AI Engineer。

---

## 一、简历 Project Experience 可直接复制模板

### 英文简历版（直接替换原简历中重复的 FSA 项目）

> **InvestGenius — Multi-Agent Equity Research & Hybrid RAG Analytics Platform** *(GitHub / Private Prod)*  
> **Tech Stack:** Python, FastAPI, LangGraph, FastMCP, PostgreSQL (`pgvector`), Alembic, Langfuse (OpenTelemetry), React, TypeScript, Docker, GitHub Actions (GHCR)  
> - Architected a bilingual (EN/ZH) multi-agent equity & ETF research terminal using **LangGraph** (parallel quant/news fan-out, **Checkpointer** persistence, optional **Human-in-the-Loop** focus review) and **2 custom FastMCP servers** (`market-data`, `news-intel`) with real-time **SSE** tracing and resilient OpenRouter fallback routing.
> - Engineered a **deterministic Python financial engine & Critic Guardrail** (Equity/ETF auto-routing, HKD/CNY/USD FX normalization, 2D Quality × Valuation anti-value-trap scoring, ±1.5% numeric/URL self-correction) plus a **PostgreSQL `pgvector` + BM25 + RRF Hybrid RAG** filings knowledge base with page citations, raising numerical grounding accuracy from **25.7% to 99.1%** over a Direct-LLM baseline.
> - Built a full-stack **React + TypeScript** console (Lite/Pro modes, multimodal AI Copilot, zero-token daily portfolio anomaly monitor) with **Langfuse (OpenTelemetry)** observability, **Alembic** migrations, **32 automated pytest tests**, and a **GitHub Actions → GHCR multi-stage Docker CI/CD** pipeline running inside a ≤510MB 2-container VPS budget.

### 中文简历版

> **InvestGenius（投资天才）— 多智能体港美股投研与财报 Hybrid RAG 平台**  
> **技术栈**：Python, FastAPI, LangGraph, FastMCP, PostgreSQL (`pgvector`), Alembic, Langfuse (OpenTelemetry), React, TypeScript, Docker, GitHub Actions (GHCR)  
> - 基于 **LangGraph** 与 **2 个自研 FastMCP 服务**（行情数据 + 新闻/SEC EDGAR）构建中英双语多智能体投研终端：支持量化与新闻节点并行扇出、**Checkpointer 状态存档**与可选 **HITL（指定分析重点）断点续跑**，并通过 SSE 实时流式推送执行轨迹与抗限流多模型降级路由。
> - 设计**确定性 Python 财务引擎 + Critic Guardrail 零幻觉护栏**（港股跨币种 FX 归一化、质量×估值 4 象限防价值陷阱评分、±1.5% 数值与 URL 自动校验重试），结合 **PostgreSQL `pgvector` + BM25 + RRF 混合检索**财报 PDF 知识库（带页码引用），将基准评测数值对齐率从 Direct-LLM 的 **25.7% 提升至 99.1%**。
> - 交付 **React + TypeScript** 全栈交互控制台（简易/专业双模式、多模态 Copilot、零 Token 每日持仓异动巡检推送），接入 **Langfuse（OpenTelemetry）** 全链路可观测性、**Alembic** 数据库迁移、**32 条 pytest 自动化测试**，以及 **GitHub Actions 自动构建不可变镜像推 GHCR** 的低内存（≤510MB）容器化 CI/CD 流水线。

---

## 二、怎么跟不同面试官介绍这个项目？（两套话术）

### 1. 讲给业务 / 非技术面试官（30 秒通俗版）
> “普通散户看港美股最大的问题是容易追高（FOMO）或者看不懂几百页年报，直接问通用大模型又经常编造假股价、算错港股汇率。我按企业内部软件标准做了一个叫 **InvestGenius** 的 AI 投研终端：它先把所有财务计算和港股汇率换算交给确定性 Python 算准，再让多个 AI 分工查新闻、查你上传的财报 PDF 并做多空辩论，最后还有一道自动质检程序核对每一个数字，错了打回重写。平时收盘后它还会零成本自动扫描我的持仓异动，真正做成了一个每天能用的投研助手。”

### 2. 讲给 AI Engineer 技术面试官（2 分钟 STAR 版）
> “这是我用企业级工程标准从零搭建的多智能体金融投研系统，正好补齐了我工作里偏单 Agent 文档 RAG 之外的 **Multi-Agent、MCP、Hybrid RAG、可观测性与容器化 CI/CD** 能力。
> 架构上，前端用 React + TypeScript，后端用 FastAPI + LangGraph 编排 2 个自研 FastMCP 工具服务（行情与新闻/SEC EDGAR）。在 AI 工程侧我重点解决了四个核心问题：
> 第一，**计算与叙事分离 + 确定性护栏**：所有估值评分、港股 HKD/CNY 汇率归一化和 4 象限防价值陷阱计算都在 Python 完成，大模型只负责综合研判与多空辩论，输出前必须经过纯 Python `critic_guardrail` 对每个数字（±1.5%）和新闻 URL 逐一核验，不通过自动打回重试，实测把数值对齐率从裸大模型的 25.7% 提到了 99.1%；
> 第二，**财报 Hybrid RAG**：用 PostgreSQL `pgvector` 向量索引结合 `tsvector` 全文检索（BM25）做 RRF 融合和轻量金融术语精排，解决了纯向量搜 `Non-IFRS`、`0700.HK` 等金融专有名词召回弱的问题，且支持带页码引用；
> 第三，**LangGraph Checkpointer + 可选 HITL**：支持初筛后暂停由用户指定分析重点，确认后从检查点直接续跑辩论，不重复抓行情和新闻；
> 第四，**企业级可观测与交付闭环**：接入 Langfuse（OpenTelemetry）追踪每个节点耗时、Prompt、Token 与 Guardrail 评分，用 Alembic 管数据库版本，32 条 pytest 跑在 GitHub Actions CI 里，通过多阶段 Dockerfile 自动构建不可变镜像推到 GHCR，VPS 只需拉镜像即可部署，整套控制在 510MB 内存内。”

---

## 三、关键技术选型与 Trade-off（面试必问“为什么选 A 不选 B？”）

| 选型决策 | 我的选择 | 背后的工程权衡（高分回答要点） |
| :--- | :--- | :--- |
| **防幻觉策略** | **确定性 Python 算指标 + Critic Guardrail 校验**，而不是纯靠 Prompt | 金融场景容错率为 0，靠 Prompt 祈祷模型不胡说不可靠；把数学交给 Python、把校验写成确定性代码，再配合最多 2 次自纠错，才真正可控。 |
| **财报知识库存储** | **PostgreSQL `pgvector` + `tsvector`（单库混合检索）**，而非另起 Chroma/Milvus | 2C2G 内存宝贵，单库同时支持关系数据 + 向量 HNSW + 全文 GIN 少维护一套集群；且本地开发无缝降级 SQLite 便携算法，零 Docker 也能跑全套测试。 |
| **Embedding & Reranker** | **零 PyTorch 轻量双语哈希向量 + 金融术语/数值感知精排** | 生产 VPS 只有 2GB 内存，引入 PyTorch + 大型 Cross-Encoder 会直接 OOM；双语分词（保留 `0700.HK`/`Non-IFRS` + 中文二元组）配合 BM25 + RRF 在低内存下精度极高，架构上也预留了无缝切换 API Embedding 的接口。 |
| **可观测性** | **Langfuse（OpenTelemetry 底层）云端免费版** | 0 VPS 内存占用、0 美元成本、5 分钟接入，直接获得大厂级别的瀑布流 Trace、Token/费用看板与 Guardrail 评分追踪。 |
| **定时持仓监控** | **纯 Python 零 Token 阈值扫描 + 触发才推送**，而不是定时调 LLM | 每天无脑让 LLM 扫 20 只股票会白烧 Token；用纯 Python 免费监控 200 日线/回撤/买区，**0 Token 成本**就能实现每日盯盘，触发异动再按需点开 AI 深度研判。 |
| **部署与 CI/CD** | **GitHub Actions 云端 Multi-Stage Docker Build → GHCR → VPS `docker pull`** | 绝不在 2G VPS 上跑 `npm run build` 或 `docker build`；云端 7GB Runner 统一出不可变镜像（`:latest` + `:git-sha`），VPS 只负责拉镜像启动，10 秒可回滚任意版本。 |

---

## 四、香港 AI Engineer 高频面试 8 问（真实踩坑 + 满分答法）

### Q1：你的 LangGraph 用到了哪些特性？和普通 Python 串行调用有什么区别？
**答**：不是把 LangGraph 当普通函数套壳，而是用齐了四个生产特性：① **Parallel Fan-out/Fan-in**（`quant_agent` 与 `news_agent` 并行抓取，缩短延迟）；② **Conditional Self-Correction Loop**（`critic_guardrail` 校验不通过时带具体错误列表回退 `strategy_and_debate` 最多重试 2 次）；③ **Checkpointer 持久化状态**；④ **Human-in-the-Loop (`interrupt` + `Command(resume=...)`)**——初筛完暂停由用户指定重点，续跑时从检查点恢复，单元测试严格验证 `quant_calls == 1`，绝不重复调外部 API。

### Q2：Hybrid RAG 怎么做的？为什么金融财报不能只用向量搜索？
**答**：财报里充斥着 `Non-IFRS`、`EBITDA`、`0700.HK`、`74.2%` 等精确缩写和数字，纯向量检索容易把意思相近但指标不对的段落排前面。我采用 **双路召回 + RRF（Reciprocal Rank Fusion, k=60）融合 + 金融感知 Reranker**：一路用 BM25 / PostgreSQL `tsvector` 死咬精确金融术语，一路用 `pgvector` 抓语义，最后结合词组覆盖率与数值证据密度精排，并保留 `page_start`–`page_end` 页码元数据展示在前端引用标签上。

### Q3：Multi-Agent 线上出幻觉、变慢或接口报错，你怎么排查？
**答**：全链路接了 **Langfuse（OpenTelemetry）**：每次分析会自动生成带 `environment`（`development`/`production`）标签的完整 Trace，点开就能看到每个 LLM 调用的完整 Prompt、原始返回、Token、延迟、是否触发 JSON 修复（`repaired: true`）、`rag.hybrid_search` 命中了哪几页，以及 `guardrail_passed` 评分。

### Q4：你在项目里踩过哪些真实生产坑？（🌟 高分 STAR 故事库，随便挑 2 个讲）
1. **Langfuse 同步 Flush 拖慢接口 + 污染线上看板**：接入 Langfuse 后，原本 0.2s 的并行单测突然暴涨到 1.6s，且假测试数据飞进了线上看板。定位发现两个根因：一是请求结束时调了同步 `obs.flush()` 阻塞主线程 ~1.4s；二是测试未隔离 `.env`。根治：去掉请求内同步 flush（交给 SDK 后台异步批量上报）+ 检测 `PYTEST_CURRENT_TEST` 自动禁用真实上报，接口恢复零延迟、看板零污染。
2. **老数据库首次接入 Alembic 报错 `table reports already exists`**：线上已有旧 SQLite 表但没有 `alembic_version` 版本记录，首次跑 `alembic upgrade head` 触发建表冲突。根治：用 `alembic stamp 0001_initial_schema` 无损认领基线再升级 `0002`，并把自动兜底逻辑固化进部署脚本，一条历史数据没丢。
3. **Yahoo Finance 云服务器 IP 429 限流**：上线香港 VPS 后 Yahoo 频繁返回 429 导致行情空白。根治：实现腾讯财经批量行情主/备自动降级 + 15 分钟内存去重锁缓存 + 低完整度数据缩短缓存 TTL（5 分钟而非 6 小时），彻底稳住线上行情。

### Q5：你们怎么保护私有数据（如个人持仓和 API Key）不进 Git 或 Docker 镜像？
**答**：三层隔离：① `.gitignore` 与 `.dockerignore` 双重排除 `.env*`、`backend/data/`、`*.db`；② 生产凭据仅存在服务器本地 `.env`（权限 `600`）；③ 个人持仓 `private_portfolio.json` 通过 Docker Volume 挂载进容器，代码镜像本身完全无状态、无敏感信息。

### Q6：如何评估你的 Multi-Agent 系统好不好？
**答**：双层评测体系——① **离线确定性基准 + LLM-as-a-Judge**（`evals/run_eval.py`）：跨美股/港股/ETF 30 标的对比 Direct-LLM Baseline，量化数值对齐率（25.7% → 99.1%）、零幻觉通过率、并行省时与单次成本，并支持 `--judge` 从忠实度/多空平衡性/可执行性 1–5 分裁判；② **CI 回归防线**：GitHub Actions 每次 push 自动跑 32 条 pytest + Alembic 升降级测试 + 前端 `tsc` 构建。

### Q7：为什么用 Multi-Stage Dockerfile + GHCR？
**答**：前端 React 编译需要 Node.js 和几百 MB 依赖，如果直接塞进生产镜像既臃肿又有安全面；Multi-Stage Build 在 Stage 1 用 `node:20-alpine` 编译出静态 `dist`，Stage 2 只把成品拷贝进干净的 `python:3.12-slim`，最终镜像零 Node.js 残留。配合 GitHub Actions 推送带 `:git-sha` 标签的不可变镜像到 GHCR，实现 2G 低配机零编译部署和 10 秒版本回滚。

### Q8：如果扩展到 1000 人同时用的公司级内部投研平台，怎么演进？
**答**：① 把 LangGraph `MemorySaver` 切换为 `AsyncPostgresSaver` 跨进程持久化 Checkpointer，Uvicorn 扩到多 Worker；② 引入 **Redis + ARQ/Celery** 把耗时财报 PDF 切块/向量化与定时巡检迁出 Web 进程，加语义缓存降低 30%+ LLM 成本；③ 在 Nginx/Caddy 前加 SSO/OAuth2 与角色权限（Analyst / PM / Admin），并把 Langfuse 切到私有化自托管满足金融合规。

---

## 五、面试前 1 分钟速览小抄

- **核心数字**：2 个 FastMCP Server · 6 节点 LangGraph 状态机 · **99.1%** 数值对齐率（Baseline 25.7%）· **32 条** pytest 自动化测试 · **2 个** Alembic 迁移版本（含 `pgvector` HNSW + `tsvector` GIN）· **≤510MB** 2 容器生产内存预算 · **0 Token** 每日持仓异动巡检。
- **核心模块地图**：
  - `backend/app/agents/graph.py` & `nodes.py`：LangGraph 并行编排、Checkpointer、`hitl_review_node` (`interrupt`)
  - `backend/app/agents/guardrail.py`：纯 Python ±1.5% 数值与 URL 零幻觉校验
  - `backend/app/rag/`：`embeddings.py` + `chunker.py` + `retriever.py`（`pgvector` + BM25 + RRF + 金融 Reranker）
  - `backend/app/observability.py`：Langfuse (OpenTelemetry) 全链路埋点 + `PYTEST_CURRENT_TEST` 隔离
  - `backend/app/monitor/alerts.py`：纯 Python 零 Token 持仓异常扫描 + Telegram/Webhook 推送
  - `Dockerfile` + `docker-compose.prod.yml` + `.github/workflows/ci.yml`：Multi-Stage 容器化与 GHCR 自动发布流水线
- **3 句黄金总结**：
  1. “**数学交给 Python，叙事交给 LLM，质检交给 Guardrail**。”
  2. “**代码走 Git，环境走不可变镜像，CI 统一出厂，私有数据走挂载卷**。”
  3. “**高配架构按低配约束做权衡——2C2G 照样跑出企业级 Multi-Agent + Hybrid RAG + Observability 闭环**。”
