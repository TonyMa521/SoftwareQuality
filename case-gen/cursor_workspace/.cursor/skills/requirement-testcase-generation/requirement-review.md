# 需求评审（生成用例前强制）

以**高级测试工程师 + 质量负责人**视角评审本地需求，输出 `requirement-review.md` 后再写用例。

## 1. 评审对象

- `uploads/` 中的需求正文、验收标准、字段/权限说明、原型描述
- 同目录参考材料（若有）

## 2. 关注点

| 维度 | 问什么 |
|------|--------|
| 完整性 | 主流程、异常、权限、数据边界是否写清 |
| 一致性 | 文案/字段/状态机是否自相矛盾 |
| 可测性 | 是否有可观察预期、可构造数据 |
| 风险 | 资金/权限/批量/导入导出/多端 |
| 回归 | 可能波及的老功能与用户常用路径 |

## 3. 输出模板

```markdown
# 需求评审意见

**任务**：{title}  
**提交人**：{submitter}  
**评审时间**：{datetime}

## 摘要
- …

## 问题与质疑
| ID | 严重度 | 描述 | 建议 |
|----|--------|------|------|
| R1 | 高/中/低 | … | … |

## 假设（assumptions）
- …（写入用例 precondition / README）

## 回归提示
- `regression_hint`：关键词或模块名
- `user_scenario_hint`：列表筛选 / 导出 / 审批 / 权限等

## 结论
- 可进入用例生成 / 需澄清后再生成
```

## 4. 与后续步骤

- `assumptions` → 用例前置条件与 README
- `regression_hint` / `user_scenario_hint` → [regression-user-scenarios.md](regression-user-scenarios.md)
- 用户书面「跳过评审」时，在 `meta.review.skipped` 记录原因
