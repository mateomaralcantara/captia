"""In-memory device and job contracts. No engine execution or persistent state."""
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
import re
from secrets import token_urlsafe
from threading import RLock
from time import monotonic
from uuid import uuid4

ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
SECRET = re.compile(r"[A-Za-z0-9_-]{43,128}")
CAPABILITIES = frozenset({"noop"})
PERMISSIONS = frozenset({"submit", "lease", "complete"})


class Denied(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status, self.code = status, code


@dataclass(frozen=True, eq=False)
class Device:
    id: str
    digest: bytes = field(repr=False)
    permissions: frozenset
    capabilities: frozenset


class Devices:
    def __init__(self):
        self.lock = RLock()
        self._devices = {}

    def register(self, ident, secret, permissions, capabilities):
        """Trusted local caller supplies a randomly generated credential."""
        permissions, capabilities = frozenset(permissions), frozenset(capabilities)
        if (not ID.fullmatch(ident) or not SECRET.fullmatch(secret)
                or not permissions <= PERMISSIONS or not capabilities <= CAPABILITIES):
            raise ValueError("invalid registration")
        digest = sha256(secret.encode("ascii")).digest()
        with self.lock:
            if (ident in self._devices or len(self._devices) >= 128
                    or any(compare_digest(digest, d.digest) for d in self._devices.values())):
                raise ValueError("registration unavailable")
            self._devices[ident] = Device(ident, digest, permissions, capabilities)

    def revoke(self, ident):
        with self.lock:
            self._devices.pop(ident, None)

    def authenticate(self, ident, authorization):
        scheme, _, secret = authorization.partition(" ")
        if scheme != "Bearer" or not ID.fullmatch(ident) or not SECRET.fullmatch(secret):
            raise Denied(401, "unauthenticated")
        with self.lock:
            device = self._devices.get(ident)
            expected = device.digest if device else bytes(32)
            if not compare_digest(sha256(secret.encode("ascii")).digest(), expected) or device is None:
                raise Denied(401, "unauthenticated")
            return device


@dataclass
class Job:
    id: str
    device: Device
    capability: str
    lease_digest: bytes = field(default=b"", repr=False)
    deadline: float = 0
    completed: bool = False


class Jobs:
    def __init__(self, clock=monotonic):
        self.lock = RLock()
        self.clock = clock
        self._jobs = {}
        self._requests = {}

    def submit(self, device, capability, idempotency_key):
        if capability not in device.capabilities:
            raise Denied(403, "capability_denied")
        with self.lock:
            scope = (device, idempotency_key)
            job = self._requests.get(scope)
            if job is not None:
                if job.capability != capability:
                    raise Denied(409, "idempotency_conflict")
                return {"job_id": job.id}
            if len(self._jobs) >= 1024:
                raise Denied(503, "registry_full")
            job = Job(uuid4().hex, device, capability)
            self._jobs[job.id] = self._requests[scope] = job
            return {"job_id": job.id}

    def lease(self, device):
        with self.lock:
            now = self.clock()
            for job in self._jobs.values():
                if (job.device is not device or job.capability not in device.capabilities
                        or job.completed or (job.lease_digest and job.deadline > now)):
                    continue
                lease = token_urlsafe(32)
                job.lease_digest = sha256(lease.encode("ascii")).digest()
                job.deadline = now + 60
                return {"job_id": job.id, "capability": job.capability,
                        "lease": lease, "expires_in": 60}
            return {}

    def complete(self, device, job_id, lease):
        with self.lock:
            job = self._jobs.get(job_id)
            if job is None or job.device is not device:
                raise Denied(404, "job_not_found")
            digest = sha256(lease.encode("ascii")).digest()
            if (not compare_digest(job.lease_digest, digest)
                    or (not job.completed and job.deadline <= self.clock())):
                raise Denied(409, "invalid_lease")
            job.completed = True
            return {"job_id": job.id, "status": "completed"}
