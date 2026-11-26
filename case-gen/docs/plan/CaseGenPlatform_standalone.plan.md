---
name: CaseGenPlatform_standalone
overview: 从 TTA 拆出独立产品 CaseGenPlatform（用例生成器）：用上传需求文件替代 TAPD 输入，Cursor CLI + 精简 Skill 生成用例；可选上传已有用例 JSON/XMind 直写飞书；保留飞书应用与 CURSOR_API_KEY 配置占位（隐去 TTA 现网 Key）；SQLite 记任务；含 Dockerfile / Compose。
todos:
  - id: scaffold-repo
    content: 空仓脚手架：FastAPI 分层、config.example、SQLite、README、无鉴权
    status: completed
  - id: extract-cursor-cli
    content: 迁入 cursor_agent_cli / queue；生成 API 改为上传需求驱动（去 TAPD 迭代链接）
    status: completed
  - id: skill-slim
    content: 拷贝并精简 tapd-testcase-generation → requirement-testcase-generation（去 TAPD MCP/回传）
    status: completed
  - id: feishu-export
    content: 迁入飞书 Wiki/Bitable 写出；配置占位无真实 Key；生成成功后可选上传
    status: completed
  - id: upload-cases-import
    content: 上传已有用例 json/xmind → 解析 → 直写飞书（不经 Cursor）
    status: completed
  - id: frontend-spa
    content: 简易页面：需求上传生成、任务队列、用例文件导入飞书、结果链接
    status: completed
  - id: docker-docs
    content: Dockerfile + docker-compose + docs/DEPLOY.md
    status: completed
  - id: tests-smoke
    content: 单测 mock（不连飞书/Cursor）；SQLite 冒烟说明
    status: completed
isProject: true
---

# CaseGenPlatform：从 TTA 拆出的独立用例生成器

## 1. 已确认前提（2026-11-25）

| 项 | 结论 |
|----|------|
| 落点 | `D:\ChatgptWorkSpace\测试项目相关\用例生成器` 空仓；**TTA 本仓暂不删功能** |
| 产品名 | **CaseGenPlatform**（中文：**用例生成器**） |
| 生成输入 | 页面提供**上传需求文件**入口（替代 TAPD 迭代链接） |
| 「导入」澄清 | 原「用例导入」实为**需求导入**；范围 **C**：① 上传需求 → Cursor 生成；② 另可上传已有用例文件 → 直写飞书 |
| 飞书 | **仅保留**生成/导入后写入多维表格（`feishu_testcase_export`）；**不做**执行进度扫描 |
| Skill | 保留并**减法**：去掉 TAPD MCP 拉取与回传 TAPD；改为读本地上传需求 |
| 密钥 | `config.example.yaml` 预留占位；**不写入** TTA 现网 app_id/secret/webhook/token；运行时用环境变量 |
| 鉴权 | 不做登录 |
| 数据库 | **SQLite**（任务 / 上传记录） |
| 本阶段 | **仅定稿本计划**；确认「按此实现」后再编码 |

## 2. 产品定位

**一句话**：上传需求文档，调用 Cursor Agent CLI（精简 Skill）生成测试用例；成功后可选写入飞书多维表格；也可直接上传已有用例文件导入飞书。

```mermaid
flowchart LR
  UI[Web 页面]
  API[FastAPI]
  DB[(SQLite)]
  CLI[Cursor Agent CLI]
  FS[飞书 Wiki/Bitable]
  UploadReq[上传需求文件]
  UploadCase[上传用例 json/xmind]

  UploadReq --> API
  UploadCase --> API
  UI --> API
  API --> DB
  API -->|入队| CLI
  CLI -->|iterations/testcases.json| API
  API -->|可选写出| FS
  UploadCase -->|解析后| FS
```

## 3. 范围

### 3.1 In Scope

1. **需求上传 → 生成**  
   - 支持扩展名（首期）：`.md` `.txt` `.docx` `.xmind`（xmind 可先落盘由 Skill/后续解析；docx 可用现有/轻量解析或先原样交 Skill）  
   - 必填：提交人；可选：任务显示名  
   - 文件落到 `workspace_dir/uploads/{job_id}/`，prompt 指向该目录  
   - 异步队列（同 TTA `cursor_agent_queue`，单 workspace 串行建议 `max_concurrent=1`）  
   - 成功判定：工作区 `iterations/` 出现新产物（沿用 TTA 逻辑）

2. **Cursor CLI + 精简 Skill**  
   - 迁入 `infrastructure/cursor/cursor_agent_cli.py`、`cursor_agent_queue.py`（去掉评审专用命令可保留或裁剪）  
   - 内置 `cursor_workspace/.cursor/skills/requirement-testcase-generation/`（由 `tapd-testcase-generation` 减法而来）  
   - 环境变量：`CURSOR_API_KEY`（必填才能生成）

3. **飞书写出（可选）**  
   - 迁入 `feishu_wiki` / `feishu_bitable` + `feishu_testcase_export_service`  
   - 生成成功后尽力上传；失败不推翻本地成功  
   - 配置：`feishu.app_id` + `FEISHU_APP_SECRET`；export 的 space/node token 占位

4. **已有用例文件 → 飞书**  
   - `POST /case-import/upload`：上传 `.json`（`testcases.json` 结构）或 `.xmind`（解析为用例列表）  
   - 不经 Cursor，直接走飞书导出映射

5. **任务与记录（SQLite）**  
   - `cg_job`：生成任务状态、提交人、日志路径、飞书 URL、错误信息  
   - `cg_upload`：上传文件元数据（需求/用例）

6. **前端**  
   - 单页或轻量 SPA：需求上传 + 生成、任务列表（排队/执行/成功/失败）、用例文件导入飞书、下载/打开结果链接  
   - 无登录条；无 TTA 门户依赖

7. **Docker**  
   - 多阶段：前端 build + Python 运行时；挂载 `workspace`/`output`/`data` 卷  
   - 说明：镜像内需可执行 `agent`（文档写明挂载宿主机 agent 或使用已含 CLI 的基础镜像策略）

### 3.2 Out of Scope

- TAPD OpenAPI / TAPD MCP / 迭代订阅列表入口  
- 飞书用例执行进度扫描、定时同步  
- Casdoor / 任意登录  
- 需求评审、代码审查、缺陷分析等其它 Cursor 岛  
- 从 TTA 在线迁数  

## 4. 从 TTA 迁入 / 改造映射

| TTA 路径 | 新产品 |
|----------|--------|
| `domain/services/cursor_testcase_gen_service.py` | 去 `get_iteration_link` / `workspace_id`；改为 upload_job + 本地 prompt |
| `app/controller/cursor_testcase_gen_controller.py` | `POST /case-gen/generate`（multipart）+ 任务查询 |
| `infrastructure/cursor/*` | 原样迁入并改 `build_prompt`（需求目录路径） |
| `domain/services/feishu_testcase_export_service.py` | 去掉「所属迭代」对 TAPD 的硬依赖文案；列映射保留 |
| `infrastructure/feishu/feishu_*_openapi.py` | 迁入写出所需子集 |
| `cursor_workspace/.../tapd-testcase-generation` | 改名为 `requirement-testcase-generation`，删 MCP/回传脚本 |
| `app/static/tcase_import.*` / `testcase_*` TAPD 导入 | **不迁**；用新上传页替代 |
| `feishu_testcase_progress_*` | **不迁** |

### 4.1 API 草案

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/case-gen/generate` | multipart：file(s)、submitter、title? → 202 + job_id |
| GET | `/case-gen/jobs` | 任务列表 |
| GET | `/case-gen/jobs/{id}` | 任务详情 |
| GET | `/case-gen/jobs/{id}/log` | 下载/查看日志 |
| POST | `/case-import/upload` | multipart：用例文件 → 解析并写飞书 |
| GET | `/health` | 健康检查 |

### 4.2 Skill 减法清单

保留：用例分层/回归场景思路、产物格式 `testcases.json`/`testcases.md`、生成后自检要点。  

删除或改写：

- 依赖 TAPD MCP 拉 Story / 附件的步骤与 `scripts/fetch_iteration_stories.py`  
- `tapd-handoff` / `tapd-tcases-testplan-handoff` / `tapd-documents-upload` 等回传 TAPD 文档  
- `iteration-tasks-handoff` 中创建 TAPD 任务的部分  
- 规则 `tapd-testcase-generation.mdc` → 改为匹配 `uploads/**`、`iterations/**`

新工作流摘要：

```text
读取 uploads/{job_id}/ 下需求文件
  → 整理需求要点（本地文件，无 MCP）
  → 生成用例 → 写入 iterations/{title}/testcases.json|md
  → 结束（飞书由平台服务上传，Skill 不强制调飞书）
```

## 5. 配置设计（占位，无真实 Key）

```yaml
app:
  title: "CaseGenPlatform"
  subtitle: "用例生成器"

app_db:
  driver: sqlite
  sqlite_path: "data/casegen.db"

cursor_testcase_gen:
  enabled: true
  agent_bin: ""                 # 例：/usr/local/bin/agent 或 Windows agent.cmd
  workspace_dir: "cursor_workspace"
  output_dir: "data/cursor-output"
  prompt: "根据 uploads 目录中的需求文档生成测试用例"
  model: ""                     # 团队禁用 auto 时再填具体模型
  timeout_seconds: 1800
  idle_timeout_seconds: 600
  max_concurrent: 1
  max_reconnect_attempts: 3
  result_webhook_url: ""        # 可选企微；环境变量亦可覆盖

feishu:
  app_id: ""                    # 占位；Secret 只用环境变量 FEISHU_APP_SECRET
  base_url: "https://open.feishu.cn"
  http_timeout: 30

feishu_testcase_export:
  enabled: false
  space_id: ""
  cases_parent_node_token: ""
  template_node_token: ""
  template_table_name: ""
  month_node_obj_type: "docx"
  wiki_link_base: ""
```

环境变量：

- `CURSOR_API_KEY`（生成必填）  
- `FEISHU_APP_SECRET`（开启飞书写出时必填）  
- 可选：`CASEGEN_RESULT_WEBHOOK_URL`  

**禁止**把 TTA `config.yaml` 里的真实 webhook、app_id、space_id、node_token 拷进本仓示例。

## 6. SQLite 表（建议）

```text
cg_job
  id, title, submitter, status,  -- queued|running|success|failed
  upload_dir, log_path, artifact_dir,
  feishu_url, error_message,
  created_at, started_at, finished_at

cg_upload
  id, job_id nullable, kind,  -- requirement | case_import
  filename, stored_path, content_type, size,
  created_at
```

## 7. 前端信息架构

单页三块即可（不必重门户）：

1. **需求生成**：上传区 + 提交人 +「开始生成」；下方任务表（状态 / 日志 / 飞书链接）  
2. **用例导入飞书**：上传 json/xmind + 导入按钮 + 结果提示  
3. **配置提示**：页面脚注说明需配置 `CURSOR_API_KEY` / 飞书（不展示任何密钥）

技术：**推荐** 静态 HTML + 少量 JS（最快交付），或轻量 Vue；与 ApiAutoPlatform 可不强制同栈。**默认推荐静态页**以降低拆分成本。

## 8. 部署文档结构（编码阶段产出 `docs/DEPLOY.md`）

1. 概述与无鉴权安全提示  
2. 本地 SQLite 试用（venv、config.example、CURSOR_API_KEY、agent_bin）  
3. Docker Compose（卷挂载 workspace/output；密钥 env）  
4. 飞书应用权限清单（wiki 创建/复制、bitable 写）  
5. Skill/workspace 说明  
6. FAQ（无产物、飞书失败、agent 路径、模型 permission_denied）

附：`Dockerfile`、`docker-compose.yml`、`.env.example`、`config.example.yaml`。

## 9. 实施顺序（编码阶段）

1. 脚手架 + SQLite + health  
2. 迁 CLI/队列 + 上传生成 API  
3. Skill 减法与内置 workspace  
4. 飞书写出挂接  
5. 用例文件导入飞书  
6. 静态前端  
7. Docker + DEPLOY.md  
8. 单测（mock 飞书/CLI）  

## 10. 验收标准

- [ ] 无 TAPD 配置与调用  
- [ ] 上传需求文件可入队并跑 Cursor（有 Key/agent 的环境）；任务状态可查  
- [ ] Skill 不再要求 TAPD MCP  
- [ ] 飞书写出可关可开；示例配置无真实 Key  
- [ ] 上传 testcases.json（或 xmind）可不经 Cursor 写飞书（开启 export 时）  
- [ ] SQLite 文件落 `data/`  
- [ ] `Dockerfile` 可构建；`docs/DEPLOY.md` 可跟做  
- [ ] 单测不直连飞书 / 不真跑 agent  

## 11. 风险与注意

- **Agent 二进制**：容器内常需挂载宿主机 CLI 或专用基础镜像；DEPLOY 必须写清  
- **docx/xmind**：首期可「原样交 Skill」；结构化解析可二期加强  
- **模板列**：飞书模板列名仍按现映射；客户换模板需改配置/别名表  
- **无鉴权**：勿暴露公网  

## 12. 编码启动前

- [x] 用户确认 1–8  
- [x] 用户回复「按此实现」：已 `git init` 并按 todos 落地  

---

已按本计划实现首版。请将 `docs/plan/` 纳入后续首次 Git 提交（需你明确要求时再 commit）。
