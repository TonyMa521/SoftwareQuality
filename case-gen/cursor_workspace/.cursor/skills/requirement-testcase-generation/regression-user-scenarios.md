# 回归与用户常用场景

回归范围须**两层叠加**（若上传目录含历史用例文档则为三层），禁止只写「新功能冒烟」而遗漏主路径。

| 层 | 来源 | 标注 |
|----|------|------|
| **A. 历史用例（可选）** | `uploads/` 内参考用例 / 历史 MD | `is_regression: true` + `regression_source: "history_doc"` |
| **B. 用户常用操作** | 本文件场景库 + 评审 `user_scenario_hint` | `regression_source: "user_scenario"` + `user_scenario_tag` |
| **C. 风险守卫** | 评审高风险点（权限/批量/金额等） | `regression_source: "risk_guard"` |

## 推荐场景标签（按需选取）

- `列表-筛选/分页/排序`
- `导出-字段与空数据`
- `表单-必填与边界`
- `导入-模板与失败行`
- `审批-通过/驳回/撤回`
- `权限-无权限与只读`
- `多入口-菜单/按钮/链接一致性`

## 写法要求

1. 回归用例步骤须可独立执行（自带前置，不「承接上一条」）
2. 与新功能用例共用 `case_id` 序列，不另起编号体系
3. `testcases.md` 中可用「回归」小节汇总

## 与评审的衔接

- `regression_hint` → 检索 uploads 内历史材料与模块名
- `user_scenario_hint` → 选取上表 B 层标签
