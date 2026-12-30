# Aishop 电商 AI 中台

一套面向服饰电商的 AI 驱动业务中台演示项目：Java 业务中台负责店铺、商品、上架、订单、库存、退货、报表等核心业务与任务引擎；Python AI 层用 LangGraph 编排「运营 AI 员工 / 巡检 AI / 研发 AI 流水线」；Vue3 控制台提供完整的中文运营界面。

项目默认使用 **Mock 适配器**（平台、ERP、出图/视频模型均在本地模拟），无需外部账号即可启动和演示，后续可在 `aishop-adapter` 中替换为真实抖店/淘宝/ERP/大模型服务。

## 功能模块

Web 控制台包含以下页面：

- **总览看板**：经营指标、任务与待办概览
- **任务中心**：中台异步任务列表、状态与日志
- **转人工**：人工任务审批/处理
- **款式与定价**：款式、SKU、成本、定价规则
- **搭配与出图**：模特底图、搭配、出图任务
- **上架单与合价**：上架单生成、合价检查、推送仓库
- **种草与搜推素材**：种草内容与平台素材
- **订单审单**：订单列表、审单流转
- **库存与采购**：库存、采购单、库存变动
- **退货管理**：退货申请批次处理
- **经营报表**：日报/经营报表
- **AI 中控**：AI 班次、工作日志、巡检、研发工单与发布记录
- **演示控制台**：触发模拟事件（厂家扫描、ERP 推单、库存变动、退货、日报）、注入故障、重置数据

AI 层能力（`ai-service/app/graphs`）：

- **运营 AI 员工**：每天 08:00 / 14:00 / 20:00 三班，读取上一班日志与经营数据，生成当班计划、通过 Java API 执行动作并记录工作日志
- **巡检 AI**：白天每 2 小时扫描失败任务并归类；外部原因只通知运营，非外部原因且反复失败时自动创建研发修复单
- **研发 AI 流水线**：需求受理 → 主 AI 方案 → 执行 AI 编码/测试 → 人工审批 → 上线发布
- 默认 `AI_MOCK_MODE=true` 返回确定性结果；切换真实模型后按层级路由到不同 OpenAI 兼容模型

## 技术栈与架构

| 模块 | 技术 |
|---|---|
| `web` | Vue 3 + Vite + Vue Router + Element Plus + ECharts + Axios |
| `backend` | Java 21 + Spring Boot 3.3.5 + Spring Data JPA + H2 文件数据库（Maven 多模块） |
| `ai-service` | Python + FastAPI + LangGraph + SQLite |

服务端口与调用关系：

```
Vue3 Web (5188)
  ├── /api/ai  ──────────────► Python AI 层 (8010, FastAPI + LangGraph)
  │                               └── HTTP ─► Java 业务中台 (18080)
  └── /api, /mock ───────────► Java 业务中台 (18080, Spring Boot)
                                  └── H2 文件库 backend/data/aishop.mv.db
```

Java 后端模块：

- `aishop-common`：统一响应、分页、异常、JSON 转换
- `aishop-platform`：店铺、任务引擎、人工任务、事件、记忆、审计、统计
- `aishop-adapter`：平台/ERP/模型适配层，含 Mock 实现（`MockPlatformAdapter`、`MockErpAdapter`、`MockModelAdapter`）
- `aishop-product`：款式、SKU、定价、搭配、出图任务、上架单、内容素材及任务处理器
- `aishop-trade`：订单、审单、采购库存、退货、经营报表
- `aishop-app`：Spring Boot 启动入口、演示数据初始化、演示控制与调度

## 快速开始

### 环境要求

- Windows PowerShell
- JDK 21、Maven 3.9+
- Python 3.11+
- Node.js 18+

### 一键启动（推荐）

在项目根目录执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-all.ps1
```

会分别打开三个窗口启动：

- Web 控制台：http://localhost:5188
- Java 业务中台：http://127.0.0.1:18080
- Python AI 层：http://127.0.0.1:8010

首次启动会自动完成 Maven 打包、Python 虚拟环境与依赖安装、npm 依赖安装；后端首次建表与初始化演示数据约需 15~30 秒。

停止服务：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\stop-all.ps1
```

### 手动分步启动

```powershell
# 1) Java 业务中台（18080）
cd backend
mvn -DskipTests package
java -Dfile.encoding=UTF-8 -jar aishop-app/target/aishop-app-1.0.0.jar

# 2) Python AI 层（8010，另开窗口）
cd ai-service
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010

# 3) Web 控制台（5188，另开窗口）
cd web
npm install
npm run dev
```

也可以分别运行 `scripts/start-backend.ps1`、`scripts/start-ai.ps1`、`scripts/start-web.ps1`。

## 配置说明

AI 层通过环境变量配置（见 `ai-service/app/config.py`）：

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `JAVA_API_BASE` | `http://127.0.0.1:18080` | Java 业务中台地址 |
| `AI_MOCK_MODE` | `true` | Mock 模式；设为 `false` 时调用真实大模型 |
| `OPENAI_API_KEY` | 空 | 真实模型模式必填 |
| `OPENAI_BASE_URL` | 空 | OpenAI 兼容接口地址（可选） |
| `AI_MODEL_PLAN` | `gpt-4o` | 主 AI / 规划层模型 |
| `AI_MODEL_CODE` | `gpt-4o-mini` | 研发编码/测试模型 |
| `AI_MODEL_OPS` | `gpt-4o-mini` | 运营 AI 员工模型 |
| `AI_MODEL_TEXT` | `gpt-4o-mini` | 文本/摘要模型 |
| `AI_DAILY_BUDGET` | `50` | 每日模型预算（美元） |
| `AI_AUTO_SCHEDULE` | `true` | 是否开启自动排班/巡检调度 |
| `AI_DB_PATH` | `ai-service/data/ai.db` | AI 层 SQLite 文件路径 |

切换真实模型时，需要先安装可选依赖 `langchain-openai`。

Java 后端配置位于 `backend/aishop-app/src/main/resources/application.yml`：端口 `18080`，H2 文件库地址 `jdbc:h2:file:./data/aishop`，H2 控制台 `/h2-console`（用户名 `sa`，密码为空）。

## 数据与重置

- Java 后端数据保存在 `backend/data/aishop.mv.db`，启动时自动建表并通过 `DemoDataSeeder` 初始化演示数据；
- AI 层数据保存在 `ai-service/data/ai.db`，启动时自动建表；
- 以上数据文件与 `node_modules`、`target`、`dist`、`.venv` 已在 `.gitignore` 中排除，克隆后首次启动会自动生成；
- 页面进入「演示控制台」或调用 `POST /api/demo/reset-data` 可重置演示数据；`POST /api/demo/reset-faults` 重置注入故障。

## 目录结构

```
aishop/
├── ai-service/                 # Python FastAPI + LangGraph
│   ├── app/
│   │   ├── main.py             # AI HTTP 接口、自动调度
│   │   ├── config.py           # 环境变量配置
│   │   ├── db.py / llm.py / java_client.py
│   │   └── graphs/             # 运营员工、巡检、研发流水线
│   └── requirements.txt
├── backend/                    # Java Spring Boot 多模块
│   ├── aishop-common/
│   ├── aishop-platform/
│   ├── aishop-adapter/
│   ├── aishop-product/
│   ├── aishop-trade/
│   ├── aishop-app/
│   └── pom.xml
├── web/                        # Vue3 + Vite 控制台
│   ├── src/views/              # 各业务页面
│   ├── src/components/Layout.vue
│   └── vite.config.js          # 5188 端口与接口代理
├── scripts/                    # Windows 启停脚本
└── README.md
```

## 说明与后续方向

- 当前平台（抖店/淘宝/拼多多等）、ERP、出图/视频模型均为 **Mock 适配器**，用于演示完整业务闭环；接入真实系统时在 `backend/aishop-adapter` 中实现对应 `PlatformAdapter` / `ErpAdapter` / `ModelAdapter` 即可，业务层与任务引擎无需改动。
- 当前演示版未包含登录鉴权，部署到公网前需补充账号体系与权限控制。
- 历史版本：本仓库 `main` 已被当前项目覆盖；覆盖前旧项目代码保存在同一仓库的标签 `backup/pre-aishop-20261230`，可通过 `git fetch --tags` 后 `git checkout -b old-version backup/pre-aishop-20261230` 取回。
