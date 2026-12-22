import json
import unittest
from secrets import token_urlsafe

from cloud_contracts import Devices, Jobs, PERMISSIONS
from cloud_gateway import Gateway

ORIGIN = "https://captia.example.invalid"
SUBMIT = "/v1/jobs/submit"
LEASE = "/v1/jobs/lease"
COMPLETE = "/v1/jobs/complete"


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.devices = Devices()
        self.jobs = Jobs(clock=lambda: self.now)
        self.gateway = Gateway(self.devices, self.jobs, enabled=True, origin=ORIGIN,
                               clock=lambda: self.now)
        self.headers = self.register("engine")
        self.payload = {"capability": "noop", "idempotency_key": "test"}

    def register(self, name, permissions=PERMISSIONS, capabilities={"noop"}):
        secret = token_urlsafe(32)
        self.devices.register(name, secret, permissions, capabilities)
        return [("X-Captia-Device", name), ("Authorization", "Bearer " + secret),
                ("Origin", ORIGIN), ("Content-Type", "application/json")]

    def request(self, target, payload=None, headers=None, method="POST"):
        status, response_headers, response = self.gateway.request(
            method, target, self.headers if headers is None else headers,
            json.dumps({} if payload is None else payload).encode())
        self.assertEqual(response_headers["Cache-Control"], "no-store")
        self.assertNotIn("Access-Control-Allow-Origin", response_headers)
        return status, response

    def test_disabled_and_anonymous(self):
        disabled = Gateway(self.devices, self.jobs)
        self.assertEqual(disabled.request("POST", LEASE, self.headers)[0], 404)
        for target in (SUBMIT, LEASE, COMPLETE):
            self.assertEqual(self.request(target, headers=[])[0], 401)
        for target in ("/bootstrap", "/api/state", "/api/wab/start", "/media/item"):
            self.assertEqual(self.request(target, headers=[])[0], 404)

    def test_raw_target_allowlist(self):
        for target in ("/v1/jobs/../jobs/lease", "/v1/jobs/%2e%2e/jobs/lease",
                       "/v1/jobs/%252e%252e/jobs/lease", "/v1//jobs/lease",
                       "/v1/jobs/lease?x=1", "/v1/jobs/lease/", "/v1/jobs\\lease",
                       "https://captia.example.invalid/v1/jobs/lease"):
            self.assertEqual(self.request(target)[0], 404)
        self.assertEqual(self.request(LEASE, method="GET")[0], 404)

    def test_origin_credentials_and_permissions(self):
        self.assertEqual(self.request(LEASE, headers=self.headers[:2])[0], 403)
        foreign = [(key, "https://wrong.invalid" if key == "Origin" else value)
                   for key, value in self.headers]
        self.assertEqual(self.request(LEASE, headers=foreign)[0], 403)
        self.assertEqual(self.request(LEASE, headers=self.headers + [("Cookie", "x=y")])[0], 400)
        self.assertEqual(self.request(LEASE, headers=self.headers + [self.headers[1]])[0], 400)
        submitter = self.register("submitter", {"submit"}, set())
        self.assertEqual(self.request(LEASE, headers=submitter)[0], 403)
        self.assertEqual(self.request(SUBMIT, self.payload, submitter)[0], 403)
        status, previous = self.request(SUBMIT, self.payload)
        self.assertEqual(status, 200)
        self.devices.revoke("engine")
        self.assertEqual(self.request(LEASE)[0], 401)
        replacement = self.register("engine")
        self.assertEqual(self.request(LEASE, headers=replacement), (200, {}))
        status, current = self.request(SUBMIT, self.payload, replacement)
        self.assertEqual(status, 200)
        self.assertNotEqual(previous["job_id"], current["job_id"])

    def test_body_denies_paths_and_unexpected_fields(self):
        for data in ({**self.payload, "path": "../private"}, {**self.payload, "capability": "../"},
                     {**self.payload, "capability": "shell"}):
            self.assertIn(self.request(SUBMIT, data)[0], (400, 403))
        for raw, status in ((b'{"capability":"noop","capability":"noop"}', 400),
                            (b'\xff', 400), (b' ' * 2049, 413)):
            self.assertEqual(self.gateway.request("POST", SUBMIT, self.headers, raw)[0], status)

    def test_job_idempotency_lease_expiry_and_isolation(self):
        first = self.request(SUBMIT, self.payload)
        self.assertEqual(first[0], 200)
        self.assertEqual(first, self.request(SUBMIT, self.payload))
        other = self.register("other")
        self.assertEqual(self.request(LEASE, headers=other), (200, {}))
        status, lease = self.request(LEASE)
        self.assertEqual(status, 200)
        self.assertEqual(lease["job_id"], first[1]["job_id"])
        self.assertEqual(self.request(LEASE), (200, {}))
        completion = {key: lease[key] for key in ("job_id", "lease")}
        self.assertEqual(self.request(COMPLETE, completion, other)[0], 404)
        self.now += 60
        self.assertEqual(self.request(COMPLETE, completion)[0], 409)
        _, renewed = self.request(LEASE)
        self.assertEqual(self.request(COMPLETE, completion)[0], 409)
        completion["lease"] = renewed["lease"]
        complete = (200, {"job_id": lease["job_id"], "status": "completed"})
        self.assertEqual(self.request(COMPLETE, completion), complete)
        self.assertEqual(self.request(COMPLETE, completion), complete)
        self.assertEqual(self.request(LEASE), (200, {}))

    def test_limits_and_redaction(self):
        for _ in range(30):
            self.assertEqual(self.request(LEASE)[0], 200)
        self.assertEqual(self.request(LEASE)[0], 429)
        for _ in range(209):
            self.assertEqual(self.request(LEASE, headers=[])[0], 401)
        self.assertEqual(self.request(LEASE, headers=[])[0], 429)
        self.now += 60
        self.assertEqual(self.request(SUBMIT, self.payload)[0], 200)
        _, lease = self.request(LEASE)
        self.request("/private-marker?credential=value")
        audit = json.dumps(list(self.gateway.audit))
        self.assertFalse(self.headers[1][1].split()[1] in audit)
        self.assertFalse(lease["lease"] in audit)
        self.assertNotIn("private-marker", audit)
        self.assertNotIn("idempotency_key", audit)


if __name__ == "__main__":
    unittest.main()
