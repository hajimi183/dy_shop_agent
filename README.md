# dy_shop_agent

> 面向抖音电商的 AI Agent：把**抖店运营、飞鸽客服与知识库、市场选品与差评洞察、happywan 视频生成与抖音发布**串成一条自然语言工作流。

[![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-1.x-1C3C3C)](https://github.com/langchain-ai/langgraph)
[![Playwright](https://img.shields.io/badge/Playwright-1.49%2B-2EAD33?logo=playwright&logoColor=white)](https://playwright.dev/)
[![Vue](https://img.shields.io/badge/Vue-3-42B883?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![Nacos](https://img.shields.io/badge/Config-Nacos-0079C1)](https://nacos.io/)
[![GitHub Stars](https://img.shields.io/github/stars/hajimi183/dy_shop_agent?style=social)](https://github.com/hajimi183/dy_shop_agent)

用一句话描述它：**你说需求，Agent 拆解并调用子 Agent 和工具去操作真实的抖店后台、飞鸽客服、知识库与市场数据；涉及资金或对外生效的写操作，一律经过人工确认。**

## 核心亮点

- **多用户账号与数据隔离**：门户服务 `8933` 提供管理员建号、邀请码注册、登录签发 JWT；Agent Server 校验 JWT 并按 `metadata.owner` 隔离会话历史；市场服务差评按用户隔离；Browser Worker 按用户维护独立、加密存储的浏览器上下文；Langfuse trace 自动写入 `user_id`。
- **自然语言操作店铺**：商品查询 / 创建 / 编辑 / 发布 / 上下架、类目属性补全、订单查询与发货、售后查询与同意退款、优惠券与联盟状态查询。
- **飞鸽 IM 与知识库**：会话与消息读取、消息回复、商品知识库通用属性写入、问答知识文档（xlsx 等）上传解析。
- **多 Agent 编排**：基于 Deep Agents 的 `main_agent` 调度 `douyin_shop_agent`、`market_analysis_agent`、`video_agent`，职责清晰、可独立扩展。
- **浏览器 Worker（Playwright）**：按当前用户（`context_key=u_<user_id>`）从加密存储加载 / 回写 Playwright `storage_state`，每个用户拥有独立浏览器上下文；在同一个上下文里串行完成抖店 / 飞鸽 / 抖音创作者中心操作；动作失败时自动截图 + 视觉诊断，回传给模型自纠错。
- **人工确认中间件**：LangGraph `interrupt / resume` 实现表单式人工确认，可展示动态提示、逐字段修改参数，确认后才真正执行。
- **市场洞察闭环**：蝉妈妈热销榜选品、抖音商品详情与商城差评库（SQLite 本地缓存 + 手机 ADB 采集），自带选品页 `/` 与差评库页 `/reviews`。
- **视频生成与发布**：`video_agent` 直接调用阿里云百炼 happywan，一段文本 + 一张照片生成带原生人声的视频并直传阿里云 OSS；`douyin_shop_agent` 负责扫码登录创作者中心，并通过 `video_url` 下载远程视频后上传发布抖音（不再要求用户提供本地路径）。
- **配置化 Agent 资源**：AgentSpec、Prompt、MCP 配置可托管在 Nacos，但 Nacos 是可选的：不可用或留空时自动读取仓库内置快照 `default_agentspecs.json`。
- **可观测**：Langfuse 追踪与评测（可选），前端 SSE 流式展示执行过程与工具调用。

## 系统架构

```mermaid
flowchart LR
  U[用户] --> FE["Vue 3 前端<br/>127.0.0.1:5173<br/>登录 / 邀请码注册 / 管理员面板"]
  FE -->|"登录 / 注册 / 管理 API"| PT["门户服务 8933<br/>账号 + JWT 签发"]
  FE -->|"Bearer JWT · LangGraph API / SSE"| AG["Agent Server 2024<br/>JWT 验签 + owner 隔离"]
  PT -.->|共享 AUTH_TOKEN_SECRET 签发/校验 JWT| AG
  PT -.-> MS
  PT --> PG[("PostgreSQL 5432<br/>用户 / 邀请码 / 加密浏览器上下文")]
  AG --> SA["douyin_shop_agent<br/>34 个抖店 / 飞鸽 / 抖音上传工具"]
  AG --> MA["market_analysis_agent<br/>选品与差评分析"]
  AG --> VA["video_agent<br/>happywan 文本 + 图片生成视频"]
  AG -.-> NACOS[("Nacos 8848（可选）<br/>AgentSpec / Prompt / MCP")]
  AG -.-> LF[("Langfuse（可选）<br/>trace 自动打 user_id")]
  AG --> SNAP["内置快照 default_agentspecs.json"]
  SA --> WK["Browser Worker 8931<br/>按用户加载/回写加密 storage_state"]
  WK --> PG
  WK --> DY["抖店后台 / 飞鸽 IM / 飞鸽知识库 / 抖音创作者中心"]
  MA --> MS["市场分析服务 8932<br/>JWT 验签 + 差评按用户隔离"]
  MS --> CM["蝉妈妈 / 抖音详情"]
  MS --> SQ[("SQLite 差评库<br/>~/.ecom_agent/reviews.sqlite3")]
  VA --> OSS[("阿里云 OSS<br/>输入图片 + 生成视频")]
  OSS --> HW["阿里云百炼 happywan"]
```

| 服务 | 默认地址 | 说明 |
| --- | --- | --- |
| 前端 | `http://127.0.0.1:5173` | Vue 3 登录/注册、管理员面板、对话界面、人工确认表单、二维码登录卡片、会话列表 |
| 门户服务 | `http://127.0.0.1:8933` | FastAPI，负责账号/邀请码、登录签发 JWT、加密浏览器上下文存取 |
| Agent Server | `http://127.0.0.1:2024` | LangGraph dev，JWT 鉴权，提供 `main_agent` 及子 Agent/图 |
| Browser Worker | `http://127.0.0.1:8931` | FastAPI + Playwright，按用户隔离浏览器上下文并执行页面自动化动作 |
| 市场分析服务 | `http://127.0.0.1:8932` | 蝉妈妈选品与抖音差评库接口及展示页，JWT 鉴权、差评按用户隔离 |
| PostgreSQL | `127.0.0.1:5432` | 用户、邀请码、加密浏览器上下文存储（库名 `ecom_reviews`） |
| Nacos | `http://127.0.0.1:8848` | 可选配置中心（控制台默认 `8080`）；不用时自动读内置快照 |
| Langfuse | `http://127.0.0.1:3000` | 可选，链路追踪与评测（trace 自动带 user_id） |

## 功能一览

### 0. 用户系统与多用户隔离

| 层次 | 能力 |
| --- | --- |
| 门户服务（8933） | 账号 + PBKDF2 密码哈希；管理员建号、生成/查看邀请码；新用户凭邀请码注册；登录签发 JWT（HS256，默认 7 天有效）；首次启动按 `PORTAL_ADMIN_USERNAME` / `PORTAL_ADMIN_PASSWORD` 自动创建管理员 |
| Agent Server（2024） | `ecom_agent.security.auth:auth` 校验 `Authorization: Bearer <JWT>`，无/错 token 返回 401；Thread 创建时自动写入 `metadata.owner = identity`，列表/查询/重命名/删除只允许本人；Assistant 作为共享资源放行；Langfuse trace 自动记录 `user_id` |
| 浏览器上下文 | 每个用户在 PostgreSQL `portal_browser_states` 中保存一份 AES-GCM 加密的 Playwright `storage_state`；Worker 按 `context_key = u_<user_id>` 加载、动作结束后按版本条件回写；Agent 工具从运行时身份自动推导当前用户，无需逐个改造工具。登录态通过对话内扫码工具（`shop_login` / `douyin_creator_login`）获取 |
| 市场服务（8932） | `/api/reviews/*` 同样校验 JWT，差评表带 `user_id`，每个用户只能查询/写入自己的差评（历史无主数据默认归属管理员） |
| 前端 | 未登录显示登录/邀请码注册页；管理员可进入「用户与邀请码管理」；侧边栏会话列表支持切换、重命名、删除（运行中禁用切换）；所有 LangGraph 与门户请求自动携带 Bearer token；Vite 以 `/portal-api` 代理门户服务避免跨域 |

> 管理员初始账号在 `.env` 的 `PORTAL_ADMIN_USERNAME` / `PORTAL_ADMIN_PASSWORD` 配置；后续账号可由管理员直接创建或发放邀请码注册。

### 1. 抖店运营与抖音视频发布（`douyin_shop_agent`，34 个工具）

| 模块 | 工具 | 说明 |
| --- | --- | --- |
| 店铺 | `shop_snapshot`、`shop_login`、`shop_logout` | 店铺快照与登录态管理；注销需人工确认 |
| 抖音视频 | `douyin_creator_login`、`douyin_video_upload` | 获取抖音创作者中心登录二维码；上传视频并发布（立即 / 定时），发布前需人工确认 |
| 商品查询 | `listing_status`、`listing_all`、`listing_pending_review`、`listing_rejected`、`listing_banned`、`listing_selling`、`listing_sold_out`、`listing_offline`、`listing_approved` | 按状态查询商品与审核记录 |
| 商品写操作 | `listing_create`、`listing_update`、`listing_attributes_update`、`listing_publish`、`listing_off_shelf`、`listing_on_shelf` | 需人工确认，支持动态校验提示与失败诊断 |
| 订单 | `order_list`、`order_detail`、`order_pending_ship`、`order_ship` | 全状态订单查询、详情、待发货与发货（发货需确认） |
| 售后 | `aftersale_list`、`aftersale_detail`、`aftersale_approve_refund` | 售后单查询与同意退款（需确认） |
| 营销 | `coupon_list`、`alliance_status` | 优惠券与精选联盟状态 |
| 飞鸽 IM | `im_conversations`、`im_messages`、`im_send_message` | 会话 / 消息读取、回复消息（需确认） |
| 飞鸽知识库 | `im_product_property_add`、`im_knowledge_doc_upload` | 给商品知识库添加通用属性（如「长度多长 = 13cm」）；上传问答知识文档，支持 `不限商品` 与 `指定商品` |

### 2. 市场分析（`market_analysis_agent`）

| 工具 / 页面 | 说明 |
| --- | --- |
| `market_hot_products` | 通过市场服务查询蝉妈妈热销榜，做价格、销量、佣金、店铺等统计分析 |
| `market_collect_negative_reviews` | 专门通过 ADB 连接安卓手机，按关键词取销量排序前 `shops` 家商家/商品、每家前 `per_shop` 条差评，写入 SQLite 缓存；没有手机或云端不可用时返回明确失败原因 |
| `market_query_stored_reviews` | 只读查询已写入 SQLite 的差评：关键词留空返回已入库关键词清单，填写关键词返回该关键词差评（支持按商家过滤与分页），绝不触发 ADB 采集 |
| 选品页 `/` | 浏览器访问 `http://127.0.0.1:8932/`，表单查询热销榜与商品详情 |
| 差评库页 `/reviews` | 浏览器访问 `http://127.0.0.1:8932/reviews`，浏览已缓存的差评与搜索历史 |

### 3. 视频生成与抖音发布

- `video_agent` 只挂载 `happywan_generate_video`：直接调用阿里云百炼 happywan，输入一段文本 + 一张照片（本地路径或图片 URL）即可生成带原生人声的视频；`duration` 支持 2~45 秒，默认读 `DASHSCOPE_I2V_DURATION`。
- 本地照片会先自动上传到阿里云 OSS 换取 URL；生成后的视频在内存中直传 OSS，不落本地磁盘，工具返回 `video_url`（默认 7 天签名链接）与 `object_key`。
- 发布到抖音时由主 Agent 转交 `douyin_shop_agent`：未登录创作者中心时先调用 `douyin_creator_login` 返回扫码二维码，登录后 `douyin_video_upload` 上传并发布（需人工确认弹窗确认，支持立即/定时发布）。
- **线上部署视频来源**：`douyin_video_upload` 支持 `video_url`（happywan 返回的 OSS 链接或任意可访问的 http/https 视频链接），Worker 会先下载远程视频到临时目录再上传；提示词与人工确认弹窗已改为视频链接优先，不会向用户索要本地视频路径（`file_path` 仅保留兼容服务器本地已有文件的场景）。

### 4. 人工确认（Human-in-the-loop）

以下高风险动作在真正执行前都会触发人工确认弹窗，可在弹窗内直接修改字段后再确认：

`listing_create`、`listing_update`、`listing_attributes_update`、`listing_publish`、`listing_off_shelf`、`listing_on_shelf`、`order_ship`、`aftersale_approve_refund`、`im_send_message`、`im_product_property_add`、`im_knowledge_doc_upload`、`shop_logout`、`douyin_video_upload`。

> 未显式传入 `confirm=true` 时，工具与 Worker 均会拒绝执行写操作。

## 快速开始

### 环境要求

- Windows 10/11 或 Ubuntu 22.04/24.04（Linux 需安装 Chromium + 中文字体，见部署说明）
- Python **3.13.11** + [uv](https://docs.astral.sh/uv/)（或自行使用 `.venv` + pip）
- Node.js 18+ / npm（仅构建/开发前端需要）
- Nacos / Langfuse：**可选**，不部署也能运行（自动使用仓库内置快照）
- PostgreSQL 16（或兼容版本）：门户服务与多用户浏览器上下文必需
- 可选组件：
  - SQLite：差评库缓存（Python 内置，无需额外安装）
  - ADB + 开启 USB 调试的安卓手机：抖音商城差评自动采集（只在运行市场服务的机器需要）
  - 阿里云 OSS：登录二维码展示、happywan 输入图片与生成视频存储
  - 阿里云百炼 `DASHSCOPE_API_KEY`：happywan 视频生成

### 1. 安装依赖

```powershell
# Python 依赖
uv sync

# 前端依赖
Set-Location frontend
npm install
Set-Location ..
```

### 2. 配置环境变量

```powershell
Copy-Item .env.example .env
# 编辑 .env，至少填写对话模型、百炼、OSS 与用户系统配置：
# OPENAI_API_KEY / OPENAI_BASE_URL / OPENAI_DEFAULT_MODEL
# DASHSCOPE_API_KEY / BROWSER_WORKER_OSS_*
# AUTH_TOKEN_SECRET / PORTAL_STATE_SECRET / PORTAL_ADMIN_PASSWORD / PORTAL_DATABASE_URL
```

启动 PostgreSQL（如已有 PostgreSQL 实例则只需建好库并保证 `PORTAL_DATABASE_URL` 指向它）：

```powershell
docker run -d --name ecom-reviews-postgres `
  -e POSTGRES_USER=ecom -e POSTGRES_PASSWORD=ecom_reviews_local -e POSTGRES_DB=ecom_reviews `
  -p 5432:5432 postgres:16
```

门户服务启动时会自动创建 `portal_users`、`portal_invite_codes`、`portal_sessions`、`portal_browser_states` 等表，并按环境变量创建管理员账号。

如需同时使用 Langfuse + Nacos 的 Docker Compose：

```powershell
Copy-Item deploy/langfuse/.env.example deploy/langfuse/.env
# 编辑 deploy/langfuse/.env，修改各项密码与密钥
```

主要配置分组：

| 分组 | 关键变量 | 说明 |
| --- | --- | --- |
| 模型 | `OPENAI_API_KEY`、`OPENAI_BASE_URL`、`OPENAI_DEFAULT_MODEL` | OpenAI 兼容模型服务 |
| Nacos（可选） | `NACOS_SERVER_ADDRESS`、`NACOS_NAMESPACE_ID`、`NACOS_USERNAME`、`NACOS_PASSWORD`、`NACOS_TTL` | 留空则不连接 Nacos，直接读内置快照 |
| Langfuse（可选） | `LANGFUSE_PUBLIC_KEY`、`LANGFUSE_SECRET_KEY`、`LANGFUSE_BASE_URL`、`TRACE_ENVIRONMENT` | 追踪与评测 |
| Browser Worker | `BROWSER_WORKER_URL`、`BROWSER_WORKER_CHANNEL`、`BROWSER_WORKER_PROFILE_DIR`、`BROWSER_WORKER_HEADLESS` | Worker 地址、浏览器通道（Linux 留空用 Chromium）、登录态目录 |
| OSS | `BROWSER_WORKER_OSS_*` | 登录二维码、happywan 输入图片与生成视频存储 |
| 视频模型 | `DASHSCOPE_API_KEY`、`DASHSCOPE_I2V_RESOLUTION`、`DASHSCOPE_I2V_DURATION`、`HAPPYWAN_VIDEO_URL_EXPIRES_SECONDS` | happywan 生成视频与输出链接有效期 |
| 市场服务 | `CHANMAMA_SERVICE_URL`、`CHANMAMA_SESSION_FILE`、`MARKET_BROWSER_CHANNEL` | 市场服务地址、蝉妈妈登录态、详情页浏览器通道 |
| 差评库 | `DOUYIN_REVIEWS_SQLITE_PATH`、`DOUYIN_REVIEW_OUTPUT_DIR` | SQLite 文件路径（默认 `~/.ecom_agent/reviews.sqlite3`）与采集 CSV 目录 |
| 用户系统 / 门户 | `AUTH_TOKEN_SECRET`、`PORTAL_DATABASE_URL`、`PORTAL_STATE_SECRET`、`PORTAL_ADMIN_USERNAME`、`PORTAL_ADMIN_PASSWORD`、`PORTAL_PORT`、`PORTAL_TOKEN_TTL_DAYS`、`PORTAL_BIND_HEADLESS` | `AUTH_TOKEN_SECRET`（≥32 字节随机串）由门户、Agent Server、市场服务共用；`PORTAL_STATE_SECRET` 加密用户浏览器上下文；管理员账号首次启动自动创建；`PORTAL_DATABASE_URL` 默认回退到 `DOUYIN_REVIEWS_DATABASE_URL` |

### 3. 启动 Nacos 并发布 Agent 配置（可选）

不启动 Nacos 时，Agent 会自动读取内置快照 [`default_agentspecs.json`](src/ecom_agent/config/nacos/default_agentspecs.json)，无需执行本节。需要在线维护配置时再执行：

```powershell
# 启动 Nacos + Langfuse（如只需要 Nacos，可在命令末尾加服务名 nacos）
docker compose -f deploy/langfuse/docker-compose.yml --env-file deploy/langfuse/.env up -d

# 检查配置是否需要同步
uv run python deploy/nacos/bootstrap_nacos.py --check
# 幂等写入并发布 AgentSpec / Prompt / 业务配置
uv run python deploy/nacos/bootstrap_nacos.py
```

- Nacos 控制台默认 `http://127.0.0.1:8080`，HTTP API 默认 `http://127.0.0.1:8848`。
- 即使 Nacos 暂时不可用，Agent 也会自动回退到仓库内置快照 [`default_agentspecs.json`](src/ecom_agent/config/nacos/default_agentspecs.json)。

> **Windows 系统代理提示**：若开启了系统代理，`httpx` 可能把 `127.0.0.1` 请求也转发给代理导致 502/超时。请将 `127.0.0.1;localhost` 加入系统代理绕过列表，或为相关脚本设置 `NO_PROXY=127.0.0.1,localhost`。

### 4. 依次启动五个服务

**终端 1 · 门户服务（8933）**

```powershell
uv run python -m ecom_agent.portal.app
```

首次启动会自动建表并根据 `.env` 创建管理员账号。健康检查：`curl.exe -sS http://127.0.0.1:8933/api/health`。

**终端 2 · Browser Worker（8931）**

```powershell
$env:BROWSER_WORKER_PROFILE_DIR="$PWD\.browser-profile"
.\.venv\Scripts\python.exe -m ecom_agent.browser_worker
```

首次启动会打开可见 Edge 窗口，请人工登录抖店 / 飞鸽并处理验证码。登录态保存在 `.browser-profile`（已在 `.gitignore` 中，不会提交）。健康检查：

```powershell
curl.exe -sS http://127.0.0.1:8931/health
```

**终端 3 · Agent Server（2024）**

```powershell
uv run langgraph dev --no-browser
```

可用图定义见 [`langgraph.json`](langgraph.json)：`main_agent`、`douyin_shop_agent`、`market_analysis_agent`、`video_agent`；已启用 JWT 鉴权（`ecom_agent.security.auth:auth`），未带有效 Bearer token 的请求返回 401。

**终端 4 · 市场分析服务（8932）**

```powershell
# 首次使用蝉妈妈前，人工扫码登录并保存本机会话（~/.ecom_agent/chanmama-session.json）
uv run python deploy/chanmama_login.py

uv run python -m ecom_agent.market.app
```

差评采集（可选，需要手机 USB 调试）：

```powershell
# 按销量排序取前 3 家商家/商品，每家前 10 条差评；入库时同时记录商家名称与销量排名
python deploy/douyin_mall_reviews.py 扳手 --shops 3 --per-shop 10
```

**终端 5 · 前端（5173）**

```powershell
Set-Location frontend
npm run dev
```

打开 `http://127.0.0.1:5173`，先使用 `.env` 中的管理员账号登录（或使用管理员创建的账号/邀请码注册），再进入对话。登录后所有请求自动携带 Bearer token；会话列表按当前账号隔离。

### 5. 快速验证

```powershell
curl.exe -sS http://127.0.0.1:8933/api/health   # 门户服务
curl.exe -sS http://127.0.0.1:8931/health       # Worker
curl.exe -sS http://127.0.0.1:2024/ok           # Agent Server
curl.exe -sS http://127.0.0.1:8932/health       # 市场服务
```

## 使用示例

直接在聊天框用自然语言描述需求，主 Agent 会自动路由给子 Agent：

- 「看一下店铺当前状态和在售商品」
- 「把商品 `3861867836339257408` 的标题改成……并提交审核」
- 「给商品 `3861867836339257408` 补全类目属性：型号、生产企业名称、产地」
- 「查一下待发货订单，并给订单 `xxxx` 用顺丰发货，单号 `SFxxxx`」
- 「查看售后单 `xxxx`，符合条件的话同意退款」
- 「查看最近飞鸽会话，并给会话 `xxxx` 回复：已为您安排补发」
- 「给商品 `3861867836339257408` 的知识库添加通用属性：长度多长 = 13cm」
- 「把 `C:\Users\30331\Desktop\扳手_商品知识问答.xlsx` 上传到飞鸽问答知识库，指定商品 `3861867836339257408`」
- 「把 `C:\Users\30331\Desktop\扳手_商品知识问答.xlsx` 上传到飞鸽问答知识库，不限商品」
- 「用蝉妈妈看看最近 7 天热销榜，挑几个适合店铺的品」
- 「查一下已入库的「扳手」差评；如果是新关键词，再用 ADB 采集前 3 家商家、每家前 10 条差评并入库」
- 「用这张照片生成一段 5 秒视频：`C:\Users\30331\Desktop\扳手.jpg`，文本：人物手持扳手面向镜头介绍……」
- 「把刚生成的视频发布到抖音，标题 xxx，话题 AI短剧，立即发布」

几点使用说明：

- **知识库文档上传**：`file_path` 填 Worker 所在电脑上的绝对路径即可，无需上传到公网或解析内容；`scope` 取 `all`（不限商品）或 `product`（指定商品，需 `product_id`）。点击「下一步」后页面出现“正在解析中”即代表上传成功；解析完成后需在飞鸽「文档管理 → 查看/修改」中人工采纳才会生效。
- **人工确认**：写操作会弹出确认表单，字段可修改，确认后才会执行；`confirm` 由系统在确认后自动置为 `true`。
- **验证结果**：工具会回读页面或接口校验操作结果，返回 `verified` / `status` 等字段，避免“假成功”。

## 新增一个工具

1. **Worker 动作（可选）**：在 [`actions.py`](src/ecom_agent/browser_worker/actions.py) 的 `dispatch` 注册动作名并实现方法；页面地址放在 [`settings.py`](src/ecom_agent/browser_worker/settings.py)。
2. **Agent 工具**：在 [`tools/shop.py`](src/ecom_agent/tools/shop.py) 等文件定义 Pydantic 入参模型与 `@tool`，通过 `run_action` 调用 Worker；在 [`tools/__init__.py`](src/ecom_agent/tools/__init__.py) 注册工具名。
3. **人工确认**：高风险写操作在 [`human_confirm.py`](src/ecom_agent/middlewares/human_confirm.py) 的 `HUMAN_GATES` 中增加字段定义。
4. **更新 AgentSpec**：在 `default_agentspecs.json` 对应 Agent 的 `content.tools` 中加入工具名并补充 instruction（如提示词中包含工具说明）；执行 `bootstrap_nacos.py` 发布，然后重启 Agent Server。
5. **重启服务**：改了 Worker 代码只需重启 Worker（8931）；改了工具定义 / instruction / 人工确认后，需要发布 Nacos 并重启 Agent Server（2024）。AgentSpec 在进程启动时装配成图，目前不支持热重建。

## 项目结构

```text
exercise/
├── src/ecom_agent/
│   ├── agents/                # main_agent、douyin_shop_agent、market_analysis_agent、video_agent
│   ├── browser/               # Agent → Worker HTTP 客户端
│   ├── browser_worker/        # FastAPI + Playwright Worker（actions/session/diagnose）
│   ├── config/                # 基础配置、Nacos AgentSpec/Prompt/MCP 读取与本地快照
│   ├── market/                # 市场服务（蝉妈妈、抖音详情、SQLite 差评库、静态页面）
│   ├── middlewares/           # 人工确认、对话摘要等中间件
│   ├── portal/                # 门户服务：账号/邀请码、JWT、加密浏览器上下文、扫码绑定接口
│   ├── security/              # 共享 JWT 签发/校验与 LangGraph Agent Server 鉴权
│   ├── tools/                 # shop.py / douyin_video.py / market.py / video_gen.py 及统一注册
│   └── utils/                 # 模型创建、追踪包装、工具缓存
├── frontend/                  # Vue 3 + Vite + Naive UI 对话界面（登录/注册/管理员面板/会话列表）
├── deploy/
│   ├── langfuse/              # Langfuse + Nacos 等 Docker Compose 与 .env.example
│   ├── nacos/                 # Nacos AgentSpec 幂等自举脚本
│   ├── chanmama_login.py      # 蝉妈妈登录态保存脚本
│   └── douyin_mall_reviews.py # 抖音商城差评 ADB 采集脚本
├── docs/                      # 阶段进展与设计记录
├── 电商Agent架构设计.md       # 整体架构设计说明
├── 项目开发规范与模板速查.md  # 开发规范与代码模板
├── docker-compose.yml         # 容器化部署示例（agent / worker / market / frontend）
├── langgraph.json             # LangGraph 图定义与 JWT 鉴权配置
├── pyproject.toml / uv.lock   # Python 依赖
└── .env.example               # 环境变量示例
```

## Roadmap

- [ ] 巨量千川接入：官方 MCP / 开放平台只读报表 + AI 投放诊断日报（写操作需人工确认与预算/ROI 硬网关）
- [ ] 飞鸽按商品的问答知识 / 欢迎语配置
- [ ] 竞品对比诊断
- [ ] 飞鸽知识库通用属性 / 文档的列表、修改与删除工具
- [ ] 更多抖店运营场景：评价管理、优惠券创建、达人合作等
- [ ] 抖店开放平台 API 替换商品 / 订单 / 售后 / 优惠券等浏览器操作（仓库授权 OAuth + 失败回退 Worker）
- [ ] 一键 Docker Compose 部署与云端部署脚本（含门户与 PostgreSQL 服务编排）
- [ ] 自动化测试与 CI

## 注意事项与免责声明

- 本项目通过 Playwright 操作你已授权的真实店铺后台与客服系统，**请仅用于自有或已获授权的店铺**，并遵守抖音电商 / 抖店 / 飞鸽相关平台规则；高频或不当操作可能触发平台风控。
- **不要提交** `.env`、`.browser-profile`、`var/` 生成产物、本机会话文件（如 `~/.ecom_agent/chanmama-session.json`、`~/.ecom_agent/reviews.sqlite3`）、数据库文件或任何密钥（`AUTH_TOKEN_SECRET`、`PORTAL_STATE_SECRET`、`PORTAL_ADMIN_PASSWORD`、`DASHSCOPE_API_KEY` 等）。
- 当前浏览器自动化登录采用**对话内扫码登录工具**（`shop_login` / `douyin_creator_login`），登录态按用户加密保存；平台风控（如刷脸/风险拦截）由平台判定，请遵守平台规则，避免高频、多账号或异常操作。
- 平台页面结构可能随时调整导致选择器失效；Worker 会在失败时返回截图诊断信息，可按日志排查或更新对应页面动作。
- 市场数据来自第三方平台，请合理使用并遵守数据来源方的使用条款；广告投放、价格、库存、退款等决策请以人工确认为准。

## 相关文档

- [电商Agent架构设计.md](电商Agent架构设计.md)
- [项目开发规范与模板速查.md](项目开发规范与模板速查.md)
- [docs/browser-worker-progress.md](docs/browser-worker-progress.md)

---

如果这个项目对你有帮助，欢迎点一个 ⭐ Star；有问题或想法也欢迎提 Issue / PR。
