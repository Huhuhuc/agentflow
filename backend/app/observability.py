"""Request-scoped structured logging for the optional multi-instance demo."""
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from uuid import uuid4


_REQUEST_ID = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")


def configured_instance_id():
    candidate = os.getenv("INSTANCE_ID", "local")
    return candidate if _REQUEST_ID.fullmatch(candidate) else "local"


class RequestObservability:
    def __init__(self, app, instance_id=None):
        self.app = app
        candidate = instance_id or configured_instance_id()
        self.instance_id = candidate if _REQUEST_ID.fullmatch(candidate) else "local"

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        request_id = ""
        for name, value in scope.get("headers", []):
            if name.lower() == b"x-request-id":
                try:
                    candidate = value.decode("ascii")
                except UnicodeDecodeError:
                    candidate = ""
                if _REQUEST_ID.fullmatch(candidate):
                    request_id = candidate
                break
        if not request_id:
            request_id = str(uuid4())
        status = 500
        completed = False
        failure = None

        def write_log():
            entry = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "request_id": request_id,
                "instance_id": self.instance_id,
                "method": scope.get("method", ""),
                "path": scope.get("path", ""),
                "status": status,
                "duration_ms": round((time.perf_counter() - started) * 1000, 3),
            }
            if failure:
                entry["error"] = failure
            print(json.dumps(entry, separators=(",", ":"), ensure_ascii=False), file=sys.stdout, flush=True)

        async def send_observed(message):
            nonlocal status, completed
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = [(name, value) for name, value in message.get("headers", [])
                           if name.lower() not in {b"x-request-id", b"x-instance-id"}]
                headers.extend([
                    (b"x-request-id", request_id.encode("ascii")),
                    (b"x-instance-id", self.instance_id.encode("utf-8")),
                ])
                message = {**message, "headers": headers}
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False) and not completed:
                completed = True
                write_log()

        try:
            await self.app(scope, receive, send_observed)
        except BaseException as exc:
            failure = type(exc).__name__
            if not completed:
                write_log()
            raise


def install(app):
    """Install once and register an instance endpoint without editing the main app."""
    if getattr(app.state, "request_observability_installed", False):
        return app
    from fastapi.responses import JSONResponse

    async def instance_health():
        return JSONResponse({"instance_id": configured_instance_id(), "status": "ok"})

    app.add_api_route("/health/instance", instance_health, methods=["GET"], include_in_schema=False)
    app.add_middleware(RequestObservability)
    app.state.request_observability_installed = True
    return app
