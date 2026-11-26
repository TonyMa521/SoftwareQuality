# 多需求批量抗干扰

同一批次含 **2 条及以上需求** 时强制两阶段，避免用例互相串味。

## 阶段一：大纲

先落盘 `testpoints-outline.json`：

```json
{
  "requirements": [
    {
      "requirement_id": "<短ID或编号>",
      "requirement_name": "<需求名称>",
      "testpoints": ["模块A", "模块B"]
    }
  ]
}
```

## 阶段二：完整用例

再生成 `testcases.json` / `testcases.md`：

1. **严禁借用**：需求 B 的步骤不得默认复用需求 A 的数据或入口，除非需求明文共用
2. **独立前置**：每条 case 写全角色、数据、入口
3. **编号全局连续**：整批一个 `case_id` 序列
4. **分桶清晰**：`by_requirement_id` 下各需求互不混放

## 文末自检声明（写入 README 或 md 末）

| 项 | 结果 |
|----|------|
| 无跨需求步骤借用 | 通过/未通过 |
| 前置均独立 | 通过/未通过 |
| case_id 全局连续 | 通过/未通过 |
| generation-lessons 已应用 | 通过/未通过 |

任一项未通过须修正后再进入 [testcase-post-generation.md](testcase-post-generation.md)。
