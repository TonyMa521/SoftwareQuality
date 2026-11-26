# CaseGenPlatform（用例生成器）

## 快速开始

见 [docs/DEPLOY.md](docs/DEPLOY.md)。

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy config.example.yaml config.yaml
# 编辑 config.yaml 的 agent_bin；设置环境变量 CURSOR_API_KEY
python run_dev.py
```

打开 <http://127.0.0.1:8010/>

## 主要 API

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/case-gen/generate` | 上传需求生成（multipart） |
| GET | `/case-gen/jobs` | 任务列表 |
| GET | `/case-gen/jobs/{id}` | 任务详情 |
| GET | `/case-gen/jobs/{id}/log` | 日志 |
| POST | `/case-import/upload` | 用例文件导入飞书 |
| GET | `/health` | 健康检查 |

## 文档

- 计划：[docs/plan/CaseGenPlatform_standalone.plan.md](docs/plan/CaseGenPlatform_standalone.plan.md)
- 部署：[docs/DEPLOY.md](docs/DEPLOY.md)
