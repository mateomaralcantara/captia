"""Disabled-by-default CAPTIA remote request boundary. Opens no sockets."""
from collections import deque
import json
from threading import Lock
from time import monotonic, time
from urllib.parse import urlsplit

from cloud_contracts import Denied, ID, SECRET

ROUTES = {
    "/v1/jobs/submit": ("submit", {"capability", "idempotency_key"}),
    "/v1/jobs/lease": ("lease", set()),
    "/v1/jobs/complete": ("complete", {"job_id", "lease"}),
}


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


class Gateway:
    def __init__(self, devices, jobs, *, enabled=False, origin=None, clock=monotonic):
        if enabled:
            parsed = urlsplit(origin or "")
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                    or origin != f"https://{parsed.netloc}" or any(c.isspace() for c in origin)):
                raise ValueError("an exact HTTPS origin is required")
        self.devices, self.jobs = devices, jobs
        self.enabled, self.origin, self.clock = enabled, origin, clock
        self.lock = Lock()
        self.window = None
        self.global_count = 0
        self.device_counts = {}
        self.audit = deque(maxlen=1024)

    def request(self, method, target, headers, body=b""):
        """Receive the raw target and original header pairs before normalization."""
        action, actor = "unknown", None
        with self.lock:
            try:
                if not self.enabled:
                    raise Denied(404, "disabled")
                window = int(self.clock() // 60)
                if window != self.window:
                    self.window, self.global_count = window, 0
                    self.device_counts.clear()
                if self.global_count >= 240:
                    raise Denied(429, "rate_limited")
                self.global_count += 1
                if method != "POST" or target not in ROUTES:
                    raise Denied(404, "route_denied")
                action, fields = ROUTES[target]
                pairs = [(key.lower(), value) for key, value in headers]
                headers = dict(pairs)
                if len(headers) != len(pairs) or "cookie" in headers:
                    raise Denied(400, "headers_denied")
                with self.devices.lock:
                    device = self.devices.authenticate(headers.get("x-captia-device", ""),
                                                       headers.get("authorization", ""))
                    actor = device.id
                    count = self.device_counts.get(actor, 0)
                    if count >= 30:
                        raise Denied(429, "rate_limited")
                    self.device_counts[actor] = count + 1
                    if headers.get("origin") != self.origin or action not in device.permissions:
                        raise Denied(403, "forbidden")
                    result = self.dispatch(action, fields, device, headers, body)
                status, code = 200, "ok"
            except Denied as exc:
                status, code = exc.status, exc.code
                result = {"error": code}
            self.audit.append({"action": action, "device": actor, "status": status,
                               "outcome": code, "time": time()})
            return status, {"Cache-Control": "no-store", "Content-Type": "application/json"}, result

    def dispatch(self, action, fields, device, headers, body):
        if len(body) > 2048:
            raise Denied(413, "body_too_large")
        if headers.get("content-type") != "application/json":
            raise Denied(415, "json_required")
        try:
            data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
            if not isinstance(data, dict) or data.keys() != fields:
                raise ValueError("invalid fields")
            for name, value in data.items():
                pattern = SECRET if name == "lease" else ID
                if not isinstance(value, str) or not pattern.fullmatch(value):
                    raise ValueError("invalid value")
        except (ValueError, RecursionError):
            raise Denied(400, "invalid_body") from None
        if action == "submit":
            return self.jobs.submit(device, **data)
        if action == "lease":
            return self.jobs.lease(device)
        return self.jobs.complete(device, **data)
