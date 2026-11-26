---
name: requirement-testcase-generation
scope: project
description: >-
  读取本地 uploads/{job_id}/ 需求文件，完成需求评审后生成测试点与用例
  （testcases.json + testcases.md），写入 iterations/{任务标题}/。
  多需求时遵循 batch-anti-interference；生成前读 generation-lessons；
  回归叠加 regression-user-scenarios。不依赖任何外部项目管理系统。
---

# 本地需求 → 测试用例

## 何时使用

- 平台 prompt 指向 `uploads/{job_id}/` 需求目录
- 用户要求根据本地需求文档生成或更新测试用例

## 执行流程（强制）

1. 读取 `workspace/.cursor/generation-context.json`（submitter / title / upload_dir）
2. 读取 `upload_dir` 下全部需求文件（`.md` `.txt`；`.docx`/`.xmind` 尽量抽取文本）
3. **需求评审**：按 [requirement-review.md](requirement-review.md) 输出 `requirement-review.md`
4. **经验库**：阅读 [generation-lessons.md](generation-lessons.md)
5. **多需求（≥2）**：按 [batch-anti-interference.md](batch-anti-interference.md) 两阶段生成
6. **回归**：按 [regression-user-scenarios.md](regression-user-scenarios.md) 叠加用户常用场景
7. 落盘到 `iterations/{任务标题}/`：
   - `testcases.json`（真源）
   - `testcases.md`
   - `README.md`
8. 可选质检：[testcase-post-generation.md](testcase-post-generation.md)；解析失败见 [retry.md](retry.md)
9. **结束**：飞书由平台服务上传，Skill 不调飞书 OpenAPI

## 产物约定

- `case_id`：全局唯一，`TC001` 起连续
- 字段尽量可映射飞书模板：用例名称、前置条件、执行步骤、预期结果、优先级、模块、是否回归等
- 结构可用 `by_requirement_id` → `testpoints` → `cases`，或扁平 `cases` 列表（兼容旧键 `by_story_id`）
- 需求编号用可读短 ID（数字末 7 位或文档内编号），写入「需求ID」相关字段

## 禁止

- 从外部系统拉取需求或回传附件/评论（唯一输入是本地 `uploads/`）
- 只在对话输出而不落盘（平台任务要求落盘时）
