# Scale smoke

Local synthetic concurrency against docker compose; NOT a production load test, NOT online traffic.

```json
{
  "disclaimer": "Local synthetic concurrency against docker compose; NOT a production load test, NOT online traffic.",
  "created_at": "2026-11-27T05:06:11.729785+00:00",
  "target": "http://localhost:8081",
  "synthetic_requests": 60,
  "concurrency": 8,
  "request_count": 120,
  "instance_distribution": {
    "api-1": 65,
    "api-2": 55
  },
  "health_instance_distribution": {
    "api-1": 36,
    "api-2": 24
  },
  "request_id_count": 120,
  "unique_request_id_count": 120,
  "health_ready": {
    "requests": 60,
    "successful": 60,
    "success_rate": 1.0
  },
  "error_count": 0,
  "error_rate": 0.0,
  "health_instance_duration_ms": {
    "samples": 60,
    "p50": 4.6196999999210675,
    "p95": 197.84929999991618
  },
  "limitations": [
    "Local synthetic concurrency only; not a production load test or performance baseline."
  ],
  "errors": [],
  "passed": true
}
```
