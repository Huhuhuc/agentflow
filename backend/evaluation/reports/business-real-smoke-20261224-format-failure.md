# 企业服务 Agent 评测
模式：openai；模型：deepseek-flash；分组：dev

自动检查仅衡量契约；事实正确性仍需人工复核。Mock 不代表真实模型能力。

```json
{
  "execution_ok_rate": 0.0,
  "action_correct_rate": 0.0,
  "tool_contract_correct_rate": 1.0,
  "citation_correct_rate": 0.0,
  "contract_pass_rate": 0.0,
  "cases": 1,
  "p50_ms": 3074,
  "p95_ms": 3074,
  "estimated_cost": null,
  "total_tokens": null,
  "usage_complete_cases": 0,
  "semantic_success_rate": null,
  "human_review_pending": 1
}
```

## 失败样本
- dev-01 / 第1轮：A101 退款条件是什么？；预期 answer，实际 None；错误：Expecting value: line 1 column 1 (char 0)