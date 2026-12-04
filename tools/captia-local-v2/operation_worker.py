"""Worker loop for recoverable jobs. Handlers commit artifacts before checkpointing."""

from threading import Event, Thread

from operation_queue import LostLease


def run_worker(queue, engine, version, handler, drain, *, concurrency=1, ttl=60):
    """Set the drain event to finish the current job and exit without claiming another."""
    while not drain.is_set():
        job = queue.claim(engine, version, concurrency, ttl)
        if job is None:
            drain.wait(1)
            continue

        finished = Event()
        lease_lost = Event()
        identity = job["id"], job["lease"]

        def renew():
            while not finished.wait(ttl / 3):
                try:
                    queue.heartbeat(*identity, ttl)
                except Exception:
                    lease_lost.set()
                    return

        heartbeat = Thread(target=renew, daemon=True)
        heartbeat.start()
        try:
            receipt = handler(job, lease_lost)
            if not lease_lost.is_set():
                queue.complete(*identity, receipt)
        except LostLease:
            lease_lost.set()
        except Exception:
            try:
                queue.fail(*identity, "handler_failed")
            except LostLease:
                pass
        finally:
            finished.set()
            heartbeat.join()
