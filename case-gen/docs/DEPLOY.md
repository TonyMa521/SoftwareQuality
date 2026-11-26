# CaseGenPlatform 部署文档

**无登录鉴权，请仅部署在内网。**

## 1. 组件

| 组件 | 说明 |
|------|------|
| Web/API | FastAPI + 静态页（`/`） |
| Cursor Agent CLI | 宿主机或容器内 `agent` 可执行文件 |
| DB | SQLite（`data/casegen.db`） |
| 飞书（可选） | Wiki 复制模板 + Bitable 写行 |

默认端口：`8010`。健康检查：`GET /health`。

## 2. 本地试用

### 环境

- Python 3.11+（建议 3.12）
- Cursor Agent CLI（`agent` / `agent.cmd`）
- 环境变量 `CURSOR_API_KEY`（生成必填）

### 安装

```bash
cd 用例生成器
python -m venv .venv
.venv\Scripts\activate   # Windows
pip install -r requirements.txt
copy config.example.yaml config.yaml
```

编辑 `config.yaml`：

- `cursor_testcase_gen.agent_bin`：本机 agent 路径
- 飞书写出：设 `feishu_testcase_export.enabled=true` 并填 space/node/template；Secret 用 `FEISHU_APP_SECRET`

```powershell
$env:CURSOR_API_KEY="..."
python run_dev.py
```

浏览器：<http://127.0.0.1:8010/>

### 冒烟

1. 打开首页，上传 `.md` 需求，填写提交人 → 开始生成  
2. 任务列表状态：queued → running → success/failed  
3. 查看日志链接；成功时 `cursor_workspace/iterations/` 应有产物  
4. （可选）上传 `testcases.json` 走「用例导入飞书」

## 3. Docker Compose

```bash
# .env 中设置 CURSOR_API_KEY 等
docker compose up -d --build
```

- 应用：<http://127.0.0.1:8010/>  
- 卷：`casegen_data` / `casegen_workspace` / `casegen_output`  
- **Agent 二进制**：容器内默认 `/usr/local/bin/agent`，需挂载宿主机 CLI 或使用已含 agent 的基础镜像（见 compose 注释）

## 4. 飞书权限清单

- 知识库：创建节点、复制节点、列子节点  
- 多维表格：读表/字段、批量写记录、删记录  

## 5. Skill / workspace

内置 `cursor_workspace/.cursor/skills/requirement-testcase-generation/`。  
上传文件落在 `workspace/uploads/{job_id}/`，产物在 `workspace/iterations/`。

## 6. FAQ

**Q: 入队后立刻失败？**  
A: 检查 `CURSOR_API_KEY`、`agent_bin` 是否可执行。

**Q: success 但无飞书链接？**  
A: 飞书未启用或上传失败（看任务 `error_message` / 服务日志）；本地产物仍保留。

**Q: 模型 permission_denied？**  
A: 在 `cursor_testcase_gen.model` 填写团队允许的模型名。

**Q: 能否公网？**  
A: 无鉴权，**不建议**。
