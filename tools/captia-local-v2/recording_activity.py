"""Short-lived evidence from recorder tabs, including pause and finalization."""

import re
import threading
import time


class RecordingActivity:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.sessions = {}

    def _prune(self, now):
        self.sessions = {key: entry for key, entry in self.sessions.items() if entry[2] > now}

    def update(self, event):
        if not isinstance(event, dict):
            raise ValueError("Actividad de grabación inválida")
        session, sequence, active = event.get("session"), event.get("sequence"), event.get("active")
        if (not isinstance(session, str) or not re.fullmatch(r"[0-9a-f-]{36}", session)
                or type(sequence) is not int or not 0 < sequence <= 2**31 or type(active) is not bool):
            raise ValueError("Actividad de grabación inválida")
        with self.lock:
            now = self.clock()
            self._prune(now)
            previous = self.sessions.get(session)
            if previous and previous[0] >= sequence:
                return {"accepted": False}
            if not previous and len(self.sessions) >= 128:
                raise ValueError("Límite de sesiones de grabación")
            self.sessions[session] = (sequence, active, now + (90 if active else 180))
            return {"accepted": True}

    def count(self):
        with self.lock:
            self._prune(self.clock())
            return sum(entry[1] for entry in self.sessions.values())
