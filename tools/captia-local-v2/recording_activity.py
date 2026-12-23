"""Recorder evidence retained until the tab confirms finalization."""

import json
import os
import re
import threading
import time


class RecordingActivity:
    def __init__(self, clock=time.monotonic, path=None):
        self.clock = clock
        self.lock = threading.Lock()
        self.path = path
        self.sessions = {}
        self.unreadable = False
        if path is not None:
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(saved, dict) or any(
                    not re.fullmatch(r"[0-9a-f-]{36}", session)
                    or type(sequence) is not int or not 0 < sequence <= 2**31
                    for session, sequence in saved.items()
                ):
                    raise ValueError("Registro de grabaciones inválido")
                self.sessions = {session: (sequence, True, 0) for session, sequence in saved.items()}
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                self.unreadable = True

    def _prune(self, now):
        self.sessions = {key: entry for key, entry in self.sessions.items() if entry[1] or entry[2] > now}

    def _save(self, sessions):
        if self.path is None:
            return
        if self.unreadable:
            raise ValueError("Registro de grabaciones ilegible; requiere revisión")
        pending = self.path.with_suffix(".pending")
        with pending.open("w", encoding="utf-8") as stream:
            json.dump({key: entry[0] for key, entry in sessions.items() if entry[1]}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(self.path)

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
            updated = {**self.sessions, session: (sequence, active, now + (90 if active else 180))}
            if active or (previous and previous[1]):
                self._save(updated)
            self.sessions = updated
            return {"accepted": True}

    def count(self):
        return self.status()["active"]

    def status(self):
        with self.lock:
            now = self.clock()
            self._prune(now)
            return {
                "active": sum(active and expires > now for _, active, expires in self.sessions.values()),
                "unconfirmed": sum(active and expires <= now for _, active, expires in self.sessions.values()),
                "unreadable": self.unreadable,
            }
