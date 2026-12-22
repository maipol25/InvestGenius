# InvestGenius — 企业级 Docker + CI/CD (GHCR) 生产迁移方案

> **目标**：将 InvestGenius 从当前的「本地打包 + 裸机 systemd + SQLite」升级为 **100% 对标真实企业的容器化交付流水线**（GitHub Actions 云端自动构建镜像 → GHCR 镜像仓库 → 腾讯云 VPS 拉镜像启动 `FastAPI + PostgreSQL/pgvector + Nginx`），同时严格控制 2C2G 共享 VPS 内存开销并保留 30 秒一键回退方案。

---

## 一、企业级交付架构图（代码走 Git，环境走镜像，CI 统一出厂）

```mermaid
flowchart LR
    DEV["本地开发 PC\ngit push main"] -->|"触发 CI/CD"| GHA["GitHub Actions (7GB RAM 免费云端)\n1. pytest (32+) & Alembic 校验\n2. Multi-stage Docker Build\n   (Node 20 构建前端 + Python 3.12 打包后端)"]
    GHA -->|"自动推送不可变镜像\n(:latest + :git-sha)"| GHCR["GitHub Container Registry\nghcr.io/maipol25/investgenius"]
    GHCR -->|"VPS 仅执行 pull\n(0 编译压力)"| VPS["腾讯云香港 2C2G VPS (<YOUR_VPS_IP>)"]

    subgraph VPS_BOX["VPS Docker Compose 生产栈 (端口 8080)"]
        APP["investgenius-app\nFastAPI + 静态 SPA + Alembic\nmem_limit: 350m"]
        PG[("investgenius-postgres\npgvector/pgvector:pg16\nHNSW 向量 + GIN 全文索引\nmem_limit: 160m")]
        VOL[("持久化卷\npostgres_data + ./backend/data")]
        APP <--> PG
        PG --- VOL
        APP --- VOL
    end
```

> **为什么推荐 2 容器（`app` + `postgres`）而不是 3 容器（再多一个 `nginx`）？**
> - FastAPI 已内置高效的静态文件挂载 + SSE 流式输出；在 2C2G 共享机上省掉独立 Nginx 容器既能**少占一个进程/端口转发层**，又把前后端打进**同一个不可变 Docker 镜像**，彻底告别手动 `scp frontend/dist`！
> - 如果未来要配域名 + 自动 HTTPS，再在最外层加一个 `caddy:alpine`（~25MB）统一反代 `8080 / 8081 / 8082` 即可。

---

## 二、2C2G 共享 VPS 内存账本与安全评估

当前腾讯云服务器（`<YOUR_VPS_IP>`，2 核 2GB RAM + 2GB Swap）同时运行着 FSA（`8081`）和 Portfolio（`8082`）：

| 组件 | 内存估算 | 说明 |
| :--- | :---: | :--- |
| 现有系统 + FSA (`8081`) + Portfolio (`8082`) | ~730 MB | 停掉旧版裸机 `investgenius.service` 后释放 ~150 MB |
| Docker Daemon 基础开销 | ~70 MB | 容器运行时常驻 |
| `investgenius-app`（FastAPI 单 worker + 静态 SPA） | ~180–220 MB | `mem_limit: 350m` 硬上限保护 |
| `investgenius-postgres`（`pgvector/pgvector:pg16`） | ~90–130 MB | `mem_limit: 160m`，`shared_buffers=32MB`，`max_connections=20` |
| **预计总内存占用** | **~1.10 – 1.25 GB / 2.0 GB** | 仍有 **750+ MB 富余内存** + 2GB Swap 兜底，稳定运行 |

**铁律（防 OOM 死机）**：
- 绝不在 2G VPS 上跑 `docker build` 或 `npm run build`；
- 所有前端编译与 Docker 镜像构建全部交给 **GitHub Actions（免费 7GB RAM 云端 runner）**，VPS 永远只做 `docker compose pull && docker compose up -d`。

---

## 三、对比现状：升级后你真正收获了什么？

| 维度 | 迁移前（裸机 systemd + SQLite） | 迁移后（企业 Docker + GHCR + pgvector） |
| :--- | :--- | :--- |
| **发布方式** | 本地跑 PowerShell `tar + scp` 传包、输 3 次密码 | 本地只管 `git push` → GitHub Actions 自动打镜像 → VPS 一行 `docker compose pull && up -d` |
| **版本回滚** | 很难精准回退 | 改镜像 tag 为上一个 commit SHA，**10 秒回滚** |
| **Hybrid RAG 引擎** | SQLite 便携版（Python 内存算余弦+BM25） | **真 PostgreSQL `pgvector` HNSW 向量索引 + `tsvector` GIN 全文索引** |
| **环境隔离与防爆内存** | 与宿主机共享环境，无硬性内存封顶 | Linux Namespace 隔离 + Cgroups 硬锁内存上限 |
| **简历/面试含金量** | 单机部署 | **完整企业 CI/CD（GHCR 不可变镜像）+ 多容器编排 + 真 `pgvector` 生产落地** |

---

## 四、分步实施清单（确认后预计 20~30 分钟完成）

### Step 1：改造为多阶段企业级 `Dockerfile`（Multi-Stage Build）
- **Stage 1 (`node:20-alpine`)**：自动执行 `npm ci && npm run build` 编译出最新 `frontend/dist`；
- **Stage 2 (`python:3.12-slim`)**：安装后端依赖，拷贝 `backend/`、`mcp_servers/` 以及 Stage 1 产出的 `frontend/dist`；
- **最终镜像零 Node.js 残留**，体积小、启动自动执行 `alembic upgrade head && uvicorn ... --workers 1`。

### Step 2：升级 GitHub Actions（`.github/workflows/ci.yml`）自动推送镜像到 GHCR
- 在现有 `backend-test` 和 `frontend-build` 全部绿灯后，新增 `publish-image` job（仅在 `push` 到 `main` 时触发）；
- 使用 GitHub 内置 `GITHUB_TOKEN`（**无需额外注册或配置密码**），自动构建并推送：
  - `ghcr.io/maipol25/investgenius:latest`
  - `ghcr.io/maipol25/investgenius:<git-sha>`

### Step 3：新增生产编排文件 `docker-compose.prod.yml`
- 拉取 `ghcr.io/maipol25/investgenius:latest`（替代本地 build）；
- 编排 `pgvector/pgvector:pg16` + `investgenius-app`，端口映射到 `8080:8000`；
- 挂载 `./backend/data:/app/backend/data`（保留你的私人持仓 `private_portfolio.json`）与命名卷 `postgres_data`。

### Step 4：腾讯云 VPS 一次性平滑切换（零数据丢失 + 30 秒回退）
1. **数据备份**：备份现有 `/opt/investgenius/backend/data/investgenius.db` 与 `private_portfolio.json`；
2. **安装 Docker**（若 VPS 尚未安装 Docker & Compose 插件）；
3. **交接端口**：`sudo systemctl stop investgenius && sudo systemctl disable investgenius`（释放 8080 端口，不删旧文件以便随时回退）；
4. **拉镜像启动**：在 `/opt/investgenius` 放好 `docker-compose.prod.yml` 和 `.env`（将 `DATABASE_URL` 切换为容器内 PostgreSQL），执行：
   ```bash
   docker compose -f docker-compose.prod.yml pull
   docker compose -f docker-compose.prod.yml up -d
   docker stats --no-stream
   ```
5. **验收**：
   - 打开 `http://<YOUR_VPS_IP>:8080` 登录正常、持仓完整；
   - 上传一份财报 PDF 验证 PostgreSQL 原生 `pgvector + tsvector` Hybrid Search；
   - 刷新 Langfuse 看到 `production` 环境 Trace；
   - 配置 `crontab` 每日凌晨 3:30 自动跑 `scripts/backup_db.sh` 执行 `pg_dump` 备份。

---

## 五、30 秒紧急回退预案（万一觉得内存偏紧或想切回旧版）

旧版裸机环境与 SQLite 数据库全程保留不动，随时可以执行以下 2 行在 30 秒内切回原状：
```bash
cd /opt/investgenius && docker compose -f docker-compose.prod.yml down
sudo systemctl enable --now investgenius
```

---

## 六、待确认决策项

在动手修改前，请确认以下 2 个小问题：
1. **GHCR 镜像权限**：你的仓库 `maipol25/InvestGenius` 是公开仓库还是私有仓库？（公开仓库推到 GHCR 后 VPS 无需登录即可直接 `docker pull`；私有仓库只需在 VPS 执行一次 `docker login ghcr.io`）。
2. **旧版历史报告**：你 VPS 里之前的几条测试报告需要迁移进新的 PostgreSQL 吗，还是保留你的私人持仓 `private_portfolio.json` + 自动导入 5 份预置演示报告即可？（后者零迁移风险、最干净。）
