# NeedForge

[English README](README.md)

![release](https://img.shields.io/badge/release-v1.0.0-1f6feb)
![license](https://img.shields.io/badge/license-MIT-2ea44f)
![templates](https://img.shields.io/badge/templates-2_gated-8250df)
![tests](https://img.shields.io/badge/tests-112_passing-2da44e)
![scope](https://img.shields.io/badge/scope-M001%20%2B%20M002_complete-0a7ea4)

> 先构建证据，再构建代码。
>
> `keyword -> evidence pack -> validated needs -> PRD -> approved feature map -> runnable scaffold`

NeedForge 是一个证据驱动的产品工坊，面向独立开发者。它不是把一句模糊想法直接吐成一整套代码，而是把一个关键词逐步收敛成一条可审查的链路：证据、判断、范围、模板、脚手架，以及最终验证。

`v1.0.0` 收口了 `M001 + M002` 的完整范围。这意味着核心主链、持久化执行模型、模板感知生成能力，以及双模板 release gate 都已经落地。`M003` 已经开始，但属于 1.0 之后的平台强化工作，不是当前 1.0 的缺失功能。

## 快速导航

- [发布快照](#发布快照)
- [NeedForge 到底做什么](#needforge-到底做什么)
- [本地试跑一个真实案例](#本地试跑一个真实案例)
- [验证与发布证据](#验证与发布证据)
- [重点 API](#重点-api)
- [文档地图](#文档地图)

## 核心流程

```mermaid
flowchart LR
    A[关键词 + 约束] --> B[证据采集]
    B --> C[痛点聚类]
    C --> D[机会选择]
    D --> E[PRD + Feature Map]
    E --> F[模板选择]
    F --> G[可运行脚手架]
    G --> H[Runtime Smoke + Release Gates]
```

## 发布快照

| 项目 | 当前状态 |
|------|----------|
| 版本 | `v1.0.0` |
| 核心范围 | `M001 + M002` 已闭环 |
| 控制平面 | React + Vite + FastAPI + SQLite |
| 稳定执行模型 | Durable queue / attempt / recovery |
| 自动化模式 | `manual`、`semi-auto`、`auto` |
| 受 gate 保护的模板 | `react-fastapi-sqlite`、`nextjs-supabase` |
| 当前 post-1.0 工作 | `M003 / P01` 审阅协作基线 |

## NeedForge 到底做什么

1. 从关键词和可选约束开始
2. 采集或回放证据源，归一化 complaint records
3. 聚类 pain points 并打分 opportunities
4. 把选中的机会方向转成可追溯的 PRD 和 feature map
5. 基于受约束模板生成可运行脚手架
6. 用 smoke、release gate、审计日志去验证结果

重点不是“最后给你一句答案”，而是“每一步都能回看、过滤、重放、审查”。

## 一眼看懂

| 问题 | 答案 |
|------|------|
| 这个项目给谁用？ | 独立开发者、小团队，以及想先验证需求再动手的人 |
| 它生成什么？ | 基于受约束模板生成可运行的 Web 脚手架 |
| 它靠什么避免胡编？ | evidence traceability、版本化 schema、smoke gate 和 release gate |
| 1.0 稳定在哪里？ | durable execution、template-aware generation、双模板 release-gate |
| 有意不做什么？ | 任意栈自由生成、原生 App 工厂、无限自治式自动生成 |

## 它和一般生成器的区别

- 它不会跳过中间层，直接从 prompt 飞到代码
- 它在产品定义阶段保留 evidence traceability
- 它用受约束模板，而不是任意技术栈自由生成
- 它把 release gate 思维放在控制平面里，而不只是生成物里
- 它把 retry、attempt、automation decision、review log 当成一等状态来管理

## 1.0 包含什么

### 产品主链基线

- 证据驱动的 `keyword -> PRD -> scaffold` 流水线
- 标准化 artifact store 和版本化 schema
- fixture/live smoke 双路径证据采集
- opportunity 选择与 scope confirm 流程
- 确定性 scaffold generation 与 runtime validation

### 平台能力基线

- durable queue / attempt / worker lease 模型
- recovery、cancel、retry 与历史查询 API
- `manual / semi-auto / auto` 自动化模式与 guardrails
- template registry、scaffold contract、smoke gate、release gate
- 模板切换后的安全回退语义
- 结构化 review log，可挂到 run / phase / artifact

## 1.0 中稳定可用的模板

| Template ID | 状态 | 在 1.0 中的角色 |
|-------------|------|----------------|
| `react-fastapi-sqlite` | active | 默认的 GA 风格模板，适合确定性工具类 Web 应用 |
| `nextjs-supabase` | preview 但已进入 release-gate 基线 | 第二模板，具备真实 preview runtime-smoke baseline |

## 快速开始

### 前置要求

- Python `3.12+`
- Node.js `20+`

### 环境变量

- 如果要跑依赖 LLM 的 `P03-P06` 主链，需要设置 `OPENAI_API_KEY`
- 如果只是体验控制平面、跑 fixture 样例、或者执行大多数单元测试，没有 live API key 也能运行

### 启动后端

```bash
cd backend
pip install -e .
uvicorn app.main:app --reload
```

后端地址：
`http://localhost:8000`

健康检查：

```bash
curl http://localhost:8000/health
```

### 启动前端

```bash
cd frontend
npm install
npm run dev
```

前端地址：
`http://localhost:5173`

## 本地试跑一个真实案例

最稳的本地样例是：默认模板 + fixture 证据采集。

关键词：

```text
habit tracker
```

约束 JSON：

```json
{
  "audience": "solo builders",
  "exclusions": ["native-mobile"],
  "p02_execution": {
    "mode": "fixture",
    "sources": ["reddit", "hn-algolia"],
    "limit_per_source": 3
  }
}
```

控制平面中建议这样选：

- 模板：`react-fastapi-sqlite`
- 执行模式：`auto`

预期结果：

- `Run Automation` 能把这条 run 推进到 `P06`
- `Runtime Smoke` 会变成可执行
- 生成出来的脚手架可以通过脚本化 runtime smoke

## 验证与发布证据

### 运行测试

```bash
cd backend
pip install -e ".[dev]"
pytest ../tests/
```

### 1.0 验收矩阵

```bash
cd /mnt/c/Users/Administrator/Desktop/NeedForge
PYTHONPATH=/tmp/needforge-pydeps:backend python3 -m unittest discover -s tests -p 'test_*.py'
PYTHONPATH=/tmp/needforge-pydeps:backend python3 scripts/m002_p05_release_gate_report.py
PYTHONPATH=/tmp/needforge-pydeps:backend python3 scripts/p07_runtime_smoke_batch.py --regression-set nextjs-supabase-preview
cd /mnt/c/Users/Administrator/Desktop/NeedForge/frontend
npm run build
```

当前 `v1.0.0` 的验收目标：

- `passed_templates == 2`
- `planned_templates == 0`

## 关键输出物

每一条 run 都应产出可审查的 artifacts，例如：

| 阶段 | 主要产物 |
|------|----------|
| 证据层 | `complaint-records`、`source-collection-report` |
| 分析层 | `pain-points`、`opportunity-report`、`selected-opportunity` |
| 范围层 | `prd`、`feature-map` |
| 生成层 | `output/app/`、`app-manifest.json`、`validation-report` |
| 验证层 | `runtime-smoke-report`、release-gate 摘要、automation audit artifacts |

## 仓库导览

<details>
<summary>顶层结构</summary>

```text
.
├── backend/              # FastAPI 控制平面后端
├── frontend/             # React 控制平面前端
├── schemas/              # 版本化 contract 与 artifact schema
├── scripts/              # CLI 工作流与回归入口
├── tests/                # 单元与集成回归
├── fixtures/             # fixture 样例输入
├── PROJECT.md            # 产品定义
├── ROADMAP.md            # 里程碑与 phases
├── STATE.md              # 当前状态看板
├── DECISIONS.md          # 架构决策记录
├── OPERATIONS.md         # 运维命令与操作手册
└── TROUBLESHOOTING.md    # 失败排查说明
```

</details>

## 重点 API

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/health` | 健康检查 |
| `POST` | `/api/runs` | 创建 run |
| `GET` | `/api/runs` | 带筛选和 ops summary 的 run 列表 |
| `GET` | `/api/runs/{run_id}` | 完整 run 详情，包括 ops 和 review logs |
| `POST` | `/api/runs/{run_id}/template` | 更新模板选择 |
| `POST` | `/api/runs/{run_id}/automation-drive` | 触发 automation coordinator |
| `POST` | `/api/runs/{run_id}/runtime-smoke` | 执行脚本化 runtime smoke |
| `GET` | `/api/runs/{run_id}/reviews` | 查看结构化 review log |
| `POST` | `/api/runs/{run_id}/reviews` | 新增 review log 条目 |
| `GET` | `/api/release-gates` | 查看模板 release-gate 摘要 |
| `GET` | `/api/smoke-gates` | 查看模板 smoke-gate 计划 |

## 公开发布说明

公开发布包有意移除了内部规划、工作流和运维手册类文档。对外仓库仅保留可运行源码、测试、fixtures、发布说明，以及面向外部读者的核心 README。

## 1.0 不包含什么

`v1.0.0` 并不意味着：

- 任意技术栈自由生成
- 原生移动端工程工厂
- 全自动、无人工闸门的产品生成
- 超出当前 review-log 基线的完整团队协作流
- 无限自治、自我修复的黑盒循环

## License

项目采用 [MIT License](LICENSE) 发布。
