# 生成后质检

用例落盘后执行（用户书面跳过除外）。**不**涉及外部系统回传。

## 流程

1. **覆盖对照**：对照需求要点 / 评审问题，输出 `testcase-coverage.md`（已覆盖 / 缺口）
2. **用例评审**：抽检步骤可执行性、预期可观察性，输出 `testcase-review.md`
3. **缺口填充**：对缺口追加 case，续编 `case_id`，更新 `testcases.json` / `testcases.md`
4. **自检**：`meta.total_cases` 与实际一致；无空标题用例

## 跳过

若跳过，在 `meta.post_generation.skipped` 写明原因。
