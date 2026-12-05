from pathlib import Path
from uuid import uuid4
import json
import sys

import yaml
import pytest

from evaluation import scale_smoke

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "deploy" / "compose.scale.yml"


def test_workflow_uploads_only_current_attempt_report():
    workflow = yaml.safe_load((ROOT / ".github/workflows/scale-smoke.yml").read_text(encoding="utf-8"))
    steps = workflow["jobs"]["scale-smoke"]["steps"]
    command = next(s["run"] for s in steps if s.get("name") == "Run local synthetic scale smoke")
    upload = next(s["with"] for s in steps if s.get("name") == "Upload smoke report")
    folder = '${{ runner.temp }}/scale-smoke-${{ github.run_id }}-${{ github.run_attempt }}'
    assert f'--output "{folder}/report.json"' in command
    assert upload["path"] == folder + "/report.*"


@pytest.mark.parametrize("passed", [True, False])
def test_smoke_cli_preserves_historical_reports_and_writes_failures(tmp_path, monkeypatch, passed):
    historical = tmp_path / "historical.json"
    historical.write_text('{"historical":true}', encoding="utf-8")
    output = tmp_path / "current-attempt" / "report.json"
    report = {"passed": passed, "error_count": 0 if passed else 1}
    monkeypatch.setattr(scale_smoke, "run", lambda *args: report)
    monkeypatch.setattr(sys, "argv", ["scale_smoke", "--output", str(output)])
    with pytest.raises(SystemExit) as result:
        scale_smoke.main()
    assert result.value.code == (0 if passed else 1)
    assert json.loads(output.read_text(encoding="utf-8")) == report
    assert output.with_suffix(".md").exists()
    assert historical.read_text(encoding="utf-8") == '{"historical":true}'
    monkeypatch.setattr(scale_smoke, "run", lambda *args: pytest.fail("must not run when output exists"))
    with pytest.raises(SystemExit) as duplicate:
        scale_smoke.main()
    assert duplicate.value.code == 2


def test_scale_compose_has_two_private_apis_and_split_workers():
    config = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    services = config["services"]
    apis = {name: services[name] for name in ("api-1", "api-2")}

    assert all(service.get("restart") == "unless-stopped" for service in services.values())
    assert apis["api-1"]["environment"]["INSTANCE_ID"] == "api-1"
    assert apis["api-2"]["environment"]["INSTANCE_ID"] == "api-2"
    assert apis["api-1"]["environment"]["CORS_ORIGINS"] == "http://localhost:8082"
    assert not any("ports" in api for api in apis.values())
    assert all(api["build"] == "../backend" for api in apis.values())
    assert apis["api-2"]["depends_on"]["api-1"]["condition"] == "service_healthy"
    assert "celery,business" in services["worker-business"]["command"]
    assert "evaluation" in services["worker-evaluation"]["command"]
    assert "--pool=solo" in services["worker-business"]["command"]
    assert "--pool=solo" in services["worker-evaluation"]["command"]
    assert "worker-business@worker-business" in services["worker-business"]["healthcheck"]["test"][1]
    assert "worker-evaluation@worker-evaluation" in services["worker-evaluation"]["healthcheck"]["test"][1]
    assert services["nginx"]["ports"] == ["8081:80"]
    assert services["web"]["ports"] == ["8082:80"]
    assert set(config["volumes"]) == {"scale_pg"}
    assert config["volumes"]["scale_pg"] is None


def test_nginx_load_balances_and_forwards_request_id():
    nginx = (ROOT / "deploy" / "nginx.conf").read_text(encoding="utf-8")
    assert "least_conn" in nginx
    assert "server api-1:8000" in nginx and "server api-2:8000" in nginx
    assert "proxy_set_header X-Request-ID $http_x_request_id" in nginx


def test_scale_smoke_passes_only_when_both_instances_are_observed(monkeypatch):
    def response(_base, path, _timeout):
        instance_id = "api-1" if response.calls % 2 == 0 else "api-2"
        response.calls += 1
        body = (f'{{"instance_id":"{instance_id}","status":"ok"}}'
                if path == "/health/instance" else '{"status":"ready"}')
        return {"path": path, "status": 200, "request_id": str(uuid4()),
                "instance_id": instance_id, "duration_ms": 3.0, "body": body, "error": None}
    response.calls = 0
    monkeypatch.setattr(scale_smoke, "fetch", response)
    assert scale_smoke.run(count=8, workers=4)["passed"] is True

    def one_instance(_base, path, _timeout):
        body = '{"instance_id":"api-1","status":"ok"}' if path == "/health/instance" else '{"status":"ready"}'
        return {"path": path, "status": 200, "request_id": str(uuid4()),
                "instance_id": "api-1", "duration_ms": 2.0, "body": body, "error": None}
    monkeypatch.setattr(scale_smoke, "fetch", one_instance)
    assert scale_smoke.run(count=8, workers=4)["passed"] is False
