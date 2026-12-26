# 企业服务 Agent 评测
模式：openai；模型：deepseek-flash；分组：dev

自动检查仅衡量契约；事实正确性仍需人工复核。Mock 不代表真实模型能力。

```json
{
  "execution_ok_rate": 0.9166666666666666,
  "action_correct_rate": 0.9166666666666666,
  "tool_contract_correct_rate": 1.0,
  "citation_correct_rate": 1.0,
  "contract_pass_rate": 0.9166666666666666,
  "cases": 12,
  "p50_ms": 2781,
  "p95_ms": 4186,
  "estimated_cost": null,
  "total_tokens": null,
  "usage_complete_cases": 11,
  "semantic_success_rate": null,
  "human_review_pending": 12
}
```

## 失败样本
- dev-11 / 第1轮：A103 尚未签收，退款条件适用吗？；预期 needs_information，实际 None；错误：No applicable policy for this order status; request more information