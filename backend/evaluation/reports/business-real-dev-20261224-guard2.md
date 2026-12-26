# 企业服务 Agent 评测
模式：openai；模型：deepseek-flash；分组：dev

自动检查仅衡量契约；事实正确性仍需人工复核。Mock 不代表真实模型能力。

```json
{
  "execution_ok_rate": 1.0,
  "action_correct_rate": 1.0,
  "tool_contract_correct_rate": 1.0,
  "citation_correct_rate": 1.0,
  "contract_pass_rate": 1.0,
  "cases": 12,
  "p50_ms": 2551,
  "p95_ms": 3476,
  "estimated_cost": null,
  "total_tokens": 36761,
  "usage_complete_cases": 12,
  "semantic_success_rate": null,
  "human_review_pending": 12
}
```

## 失败样本