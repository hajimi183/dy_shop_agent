# dy_shop_agent

> 面向抖音电商的 AI Agent：把**抖店运营、飞鸽客服与知识库、市场选品与差评洞察、短视频素材生成**串成一条自然语言工作流。

[![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-1.x-1C3C3C)](https://github.com/langchain-ai/langgraph)
[![Playwright](https://img.shields.io/badge/Playwright-1.49%2B-2EAD33?logo=playwright&logoColor=white)](https://playwright.dev/)
[![Vue](https://img.shields.io/badge/Vue-3-42B883?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![Nacos](https://img.shields.io/badge/Config-Nacos-0079C1)](https://nacos.io/)
[![GitHub Stars](https://img.shields.io/github/stars/hajimi183/dy_shop_agent?style=social)](https://github.com/hajimi183/dy_shop_agent)

用一句话描述它：**你说需求，Agent 拆解并调用子 Agent 和工具去操作真实的抖店后台、飞鸽客服、知识库与市场数据；涉及资金或对外生效的写操作，一律经过人工确认。**

## 核心亮点

- **自然语言操作店铺**：商品查询 / 创建 / 编辑 / 发布 / 上下架、类目属性补全、订单查询与发货、售后查询与同意退款、优惠券与联盟状态查询。
- **飞鸽 IM 与知识库**：会话与消息读取、消息回复、商品知识库通用属性写入、问答知识文档（xlsx 等）上传解析。
- **多 Agent 编排**：基于 Deep Agents 的 `main_agent` 调度 `douyin_shop_agent` 与 `market_analysis_agent`，职责清晰、可独立扩展。
- **浏览器 Worker（Playwright）**：持久化 Edge 登录态，直接复用你已登录的抖店 / 飞鸽会话；动作失败时自动截图 + 视觉诊断，回传给模型自纠错。
- **人工确认中间件**：LangGraph `interrupt / resume` 实现表单式人工确认，可展示动态提示、逐字段修改参数，确认后才真正执行。
- **市场洞察闭环**：蝉妈妈热销榜选品、抖音商品详情与商城差评库（PostgreSQL 缓存 + 手机 ADB 采集），自带选品页 `/` 与差评库页 `/reviews`。
- **素材生成**：脚本 → 图像 / TTS / 视频合成 → 质检的短视频管线，可作为视频 Agent 或独立工作流使用。
- **配置化 Agent 资源**：AgentSpec、Prompt、MCP 配置托管在 Nacos，支持本地快照兜底与幂等自举脚本。
- **可观测**：Langfuse 追踪与评测，前端 SSE 流式展示执行过程与工具调用。

## 系统架构

```mermaid
flowchart LR
  U[用户] --> FE["Vue 3 前端<br/>127.0.0.1:5173"]
  FE -->|"LangGraph API / SSE"| AG["Agent Server 2024<br/>main_agent"]
  AG --> SA["douyin_shop_agent<br/>32 个抖店 / 飞鸽工具"]
  AG --> MA["market_analysis_agent<br/>选品与差评分析"]
  AG --> VA["video_agent / video_pipeline<br/>短视频素材"]
  AG -.-> NACOS[("Nacos 8848<br/>AgentSpec / Prompt / MCP")]
  AG -.-> LF[("Langfuse<br/>追踪与评测")]
  SA --> WK["Browser Worker 8931<br/>Playwright + Edge 持久化会话"]
  WK --> DY["抖店后台 / 飞鸽 IM / 飞鸽知识库"]
  MA --> MS["市场分析服务 8932"]
  MS --> CM["蝉妈妈 / 抖音详情"]
  MS --> PG[("PostgreSQL 差评库")]
  VA --> MEDIA["素材生成服务<br/>图像 / TTS / 视频合成"]
```

| 服务 | 默认地址 | 说明 |
| --- | --- | --- |
| 前端 | `http://127.0.0.1:5173` | Vue 3 对话界面、人工确认表单、二维码登录卡片 |
| Agent Server | `http://127.0.0.1:2024` | LangGraph dev，提供 `main_agent` 及子 Agent/图 |
| Browser Worker | `http://127.0.0.1:8931` | FastAPI + Playwright，负责所有页面自动化动作 |
| 市场分析服务 | `http://127.0.0.1:8932` | 蝉妈妈选品与抖音差评库接口及展示页 |
| Nacos | `http://127.0.0.1:8848` | 配置中心（控制台默认 `8080`） |
| Langfuse | `http://127.0.0.1:3000` | 可选，链路追踪与评测 |

## 功能一览

### 1. 抖店运营（`douyin_shop_agent`，32 个工具）

| 模块 | 工具 | 说明 |
| --- | --- | --- |
| 店铺 | `shop_snapshot`、`shop_login`、`shop_logout` | 店铺快照与登录态管理；注销需人工确认 |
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
| `market_hot_product_negative_reviews` | 按关键词抓取/读取抖音商城热销商品的差评，写入 PostgreSQL 缓存并做痛点归纳 |
| 选品页 `/` | 浏览器访问 `http://127.0.0.1:8932/`，表单查询热销榜与商品详情 |
| 差评库页 `/reviews` | 浏览器访问 `http://127.0.0.1:8932/reviews`，浏览已缓存的差评与搜索历史 |

### 3. 素材生成

- `video_agent` / `video_pipeline_run`：根据商品、卖点、人群、时长与风格生成分镜脚本，调用图像、TTS 与视频合成服务产出成片并质检。
- 需要配置 `MEDIA_BASE_URL`、`MEDIA_API_KEY` 等素材服务参数。

### 4. 人工确认（Human-in-the-loop）

以下高风险动作在真正执行前都会触发人工确认弹窗，可在弹窗内直接修改字段后再确认：

`listing_create`、`listing_update`、`listing_attributes_update`、`listing_publish`、`listing_off_shelf`、`listing_on_shelf`、`order_ship`、`aftersale_approve_refund`、`im_send_message`、`im_product_property_add`、`im_knowledge_doc_upload`、`shop_logout`。

> 未显式传入 `confirm=true` 时，工具与 Worker 均会拒绝执行写操作。

## 快速开始

### 环境要求

- Windows 10/11（脚本以 PowerShell 为例；Worker 默认使用系统 Microsoft Edge，无需额外安装 Chromium）
- Python **3.13.11** + [uv](https://docs.astral.sh/uv/)（或自行使用 `.venv` + pip）
- Node.js 18+ / npm
- Docker Desktop（用于启动 Nacos，可选同时启动 Langfuse）
- 可选组件：
  - PostgreSQL：差评库缓存
  - ADB + 开启 USB 调试的安卓手机：抖音商城差评自动采集
  - 阿里云 OSS：把登录二维码上传为可公网访问的签名 URL
  - 素材生成服务：短视频管线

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
# 编辑 .env，至少填写模型与 Nacos 配置：
# OPENAI_API_KEY / OPENAI_BASE_URL / OPENAI_DEFAULT_MODEL
# NACOS_SERVER_ADDRESS / NACOS_USERNAME / NACOS_PASSWORD
```

如需同时使用 Langfuse + Nacos 的 Docker Compose：

```powershell
Copy-Item deploy/langfuse/.env.example deploy/langfuse/.env
# 编辑 deploy/langfuse/.env，修改各项密码与密钥
```

主要配置分组：

| 分组 | 关键变量 | 说明 |
| --- | --- | --- |
| 模型 | `OPENAI_API_KEY`、`OPENAI_BASE_URL`、`OPENAI_DEFAULT_MODEL` | OpenAI 兼容模型服务 |
| Nacos | `NACOS_SERVER_ADDRESS`、`NACOS_NAMESPACE_ID`、`NACOS_USERNAME`、`NACOS_PASSWORD`、`NACOS_TTL` | AgentSpec / Prompt / MCP / 业务配置 |
| Langfuse | `LANGFUSE_PUBLIC_KEY`、`LANGFUSE_SECRET_KEY`、`LANGFUSE_BASE_URL` | 追踪与评测（可选） |
| Browser Worker | `BROWSER_WORKER_URL`、`BROWSER_WORKER_CHANNEL`、`BROWSER_WORKER_PROFILE_DIR`、`BROWSER_WORKER_HEADLESS` | Worker 地址、Edge 通道、登录态目录 |
| OSS 二维码 | `BROWSER_WORKER_OSS_*` | 不配置时退回本地 `file://` 地址 |
| 差评库 | `DOUYIN_REVIEWS_DATABASE_URL`、`DOUYIN_REVIEW_OUTPUT_DIR` | PostgreSQL 连接与采集 CSV 目录 |
| 素材服务 | `MEDIA_BASE_URL`、`MEDIA_API_KEY` | 图像 / TTS / 视频合成 |

### 3. 启动 Nacos 并发布 Agent 配置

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

### 4. 依次启动四个服务

**终端 1 · Browser Worker（8931）**

```powershell
$env:BROWSER_WORKER_PROFILE_DIR="$PWD\.browser-profile"
.\.venv\Scripts\python.exe -m ecom_agent.browser_worker
```

首次启动会打开可见 Edge 窗口，请人工登录抖店 / 飞鸽并处理验证码。登录态保存在 `.browser-profile`（已在 `.gitignore` 中，不会提交）。健康检查：

```powershell
curl.exe -sS http://127.0.0.1:8931/health
```

**终端 2 · Agent Server（2024）**

```powershell
uv run langgraph dev --no-browser
```

可用图定义见 [`langgraph.json`](langgraph.json)：`main_agent`、`douyin_shop_agent`、`market_analysis_agent`、`video_agent`、`video_pipeline`。

**终端 3 · 市场分析服务（8932）**

```powershell
# 首次使用蝉妈妈前，人工扫码登录并保存本机会话（~/.ecom_agent/chanmama-session.json）
uv run python deploy/chanmama_login.py

uv run python -m ecom_agent.market.app
```

差评采集（可选，需要手机 USB 调试）：

```powershell
python deploy/douyin_mall_reviews.py 扳手 10
```

**终端 4 · 前端（5173）**

```powershell
Set-Location frontend
npm run dev
```

打开 `http://127.0.0.1:5173` 即可对话。

### 5. 快速验证

```powershell
curl.exe -sS http://127.0.0.1:8931/health   # Worker
curl.exe -sS http://127.0.0.1:2024/ok       # Agent Server
curl.exe -sS http://127.0.0.1:8932/health   # 市场服务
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
- 「分析热销商品 `xxxx` 的差评，总结主要槽点」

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
│   ├── graphs/video_pipeline/ # 短视频生成图
│   ├── market/                # 市场服务（蝉妈妈、抖音详情、差评库、静态页面）
│   ├── middlewares/           # 人工确认、对话摘要等中间件
│   ├── tools/                 # shop.py / market.py / media.py 及统一注册
│   └── utils/                 # 模型创建、追踪包装、工具缓存
├── frontend/                  # Vue 3 + Vite + Naive UI 对话界面
├── deploy/
│   ├── langfuse/              # Langfuse + Nacos 等 Docker Compose 与 .env.example
│   ├── nacos/                 # Nacos AgentSpec 幂等自举脚本
│   ├── chanmama_login.py      # 蝉妈妈登录态保存脚本
│   └── douyin_mall_reviews.py # 抖音商城差评 ADB 采集脚本
├── docs/                      # 阶段进展与设计记录
├── 电商Agent架构设计.md       # 整体架构设计说明
├── 项目开发规范与模板速查.md  # 开发规范与代码模板
├── langgraph.json             # LangGraph 图定义
├── pyproject.toml / uv.lock   # Python 依赖
└── .env.example               # 环境变量示例
```

## Roadmap

- [ ] 巨量千川接入：官方 MCP / 开放平台只读报表 + AI 投放诊断日报（写操作需人工确认与预算/ROI 硬网关）
- [ ] 飞鸽按商品的问答知识 / 欢迎语配置
- [ ] 竞品对比诊断
- [ ] 飞鸽知识库通用属性 / 文档的列表、修改与删除工具
- [ ] 更多抖店运营场景：评价管理、优惠券创建、达人合作等
- [ ] 一键 Docker Compose 部署与云端部署脚本
- [ ] 自动化测试与 CI

## 注意事项与免责声明

- 本项目通过 Playwright 操作你已授权的真实店铺后台与客服系统，**请仅用于自有或已获授权的店铺**，并遵守抖音电商 / 抖店 / 飞鸽相关平台规则；高频或不当操作可能触发平台风控。
- **不要提交** `.env`、`.browser-profile`、本机会话文件（如 `~/.ecom_agent/chanmama-session.json`）、数据库连接串或任何密钥。
- 平台页面结构可能随时调整导致选择器失效；Worker 会在失败时返回截图诊断信息，可按日志排查或更新对应页面动作。
- 市场数据来自第三方平台，请合理使用并遵守数据来源方的使用条款；广告投放、价格、库存、退款等决策请以人工确认为准。

## 相关文档

- [电商Agent架构设计.md](电商Agent架构设计.md)
- [项目开发规范与模板速查.md](项目开发规范与模板速查.md)
- [docs/browser-worker-progress.md](docs/browser-worker-progress.md)

---

如果这个项目对你有帮助，欢迎点一个 ⭐ Star；有问题或想法也欢迎提 Issue / PR。
