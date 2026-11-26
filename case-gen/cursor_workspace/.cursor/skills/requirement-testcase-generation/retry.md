# JSON 输出重试

生成 `testcases.json` 时须通过：① JSON 语法合法；② 结构满足必填字段。任一失败按本节重试。

## 1. JSON 语法失败

追加提示：

```
【重要】上次输出不是合法 JSON：<错误信息>。
请只输出一个 JSON 对象，不要用 Markdown。
```

## 2. 结构 / 业务规则失败

追加提示：

```
【重要】Schema/结构校验失败：
<逐条错误>

请输出修正后的完整 JSON。
修正要点：
- case_id 从 TC001 全局连续、不重复
- 每条 case 必填：case_id、title（或用例名称）、steps、expectation、priority
- meta.total_cases 与实际一致
- is_regression=true 时写清 regression_source
- 多需求时用 by_requirement_id，key 为短编号
```

最多 **3 轮**；仍失败则在 `README.md` 记录 `validation_failed` 与错误摘要。
