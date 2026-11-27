"""Synthetic local Compose smoke check; this is not a production load test."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DISCLAIMER = "Local synthetic concurrency against docker compose; NOT a production load test, NOT online traffic."
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "reports" / "scale-smoke-2026-11-27.json"


def percentile(values, q):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def fetch(base_url, path, timeout):
    start = time.perf_counter()
    try:
        request = Request(base_url.rstrip("/") + path)
        with urlopen(request, timeout=timeout) as response:
            body = response.read()
            return {"path": path, "status": response.status,
                    "request_id": response.headers.get("X-Request-ID"),
                    "instance_id": response.headers.get("X-Instance-Id"),
                    "duration_ms": (time.perf_counter() - start) * 1000,
                    "body": body.decode("utf-8", errors="replace"), "error": None}
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        return {"path": path, "status": getattr(exc, "code", None), "request_id": None,
                "instance_id": None, "duration_ms": (time.perf_counter() - start) * 1000,
                "body": "", "error": type(exc).__name__}


def run(base_url="http://localhost:8081", count=60, workers=8, timeout=5):
    if count < 2 or workers < 1 or timeout <= 0:
        raise ValueError("count must be >= 2, workers >= 1, timeout > 0")
    requests = [("/health/instance", index) for index in range(count)]
    requests += [("/health/ready", index) for index in range(count)]
    results = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch, base_url, path, timeout) for path, _ in requests]
        for future in as_completed(futures):
            results.append(future.result())
    instances = {}
    for item in results:
        if item["instance_id"]:
            instances[item["instance_id"]] = instances.get(item["instance_id"], 0) + 1
        if item["path"] == "/health/instance" and item["status"] == 200:
            try:
                if json.loads(item["body"]).get("instance_id") != item["instance_id"]:
                    item["error"] = "instance_body_header_mismatch"
            except (ValueError, AttributeError):
                item["error"] = "invalid_instance_health_body"
    instance_rows = [item for item in results if item["path"] == "/health/instance"]
    ready_rows = [item for item in results if item["path"] == "/health/ready"]
    instance_endpoint_distribution = {}
    for item in instance_rows:
        if item["instance_id"]:
            instance_endpoint_distribution[item["instance_id"]] = instance_endpoint_distribution.get(item["instance_id"], 0) + 1
    ids = [item["request_id"] for item in results if item["request_id"]]
    errors = [item for item in results if item["error"] or item["status"] != 200]
    durations = [item["duration_ms"] for item in instance_rows if item["status"] == 200]
    report = {
        "disclaimer": DISCLAIMER,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "target": base_url,
        "synthetic_requests": count,
        "concurrency": workers,
        "request_count": len(results),
        "instance_distribution": instances,
        "health_instance_distribution": instance_endpoint_distribution,
        "request_id_count": len(ids),
        "unique_request_id_count": len(set(ids)),
        "health_ready": {"requests": len(ready_rows), "successful": sum(r["status"] == 200 for r in ready_rows),
                         "success_rate": sum(r["status"] == 200 for r in ready_rows) / len(ready_rows)},
        "error_count": len(errors),
        "error_rate": len(errors) / len(results),
        "health_instance_duration_ms": {"samples": len(durations), "p50": percentile(durations, .50),
                                         "p95": percentile(durations, .95)},
        "limitations": ["Local synthetic concurrency only; not a production load test or performance baseline."],
        "errors": [{k: item[k] for k in ("path", "status", "instance_id", "error")} for item in errors],
    }
    report["passed"] = (len(instance_endpoint_distribution) >= 2 and len(ids) == len(results)
                        and len(set(ids)) == len(ids) and report["health_ready"]["success_rate"] == 1
                        and not errors)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8081")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=5)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    if args.output.exists() or args.output.with_suffix(".md").exists():
        parser.error("Output exists; provide a new --output path")
    report = run(args.url, args.count, args.workers, args.timeout)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md = args.output.with_suffix(".md")
    md.write_text("# Scale smoke\n\n" + DISCLAIMER + "\n\n```json\n" +
                  json.dumps(report, ensure_ascii=False, indent=2) + "\n```\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
