"""Ejecutar una misión en proceso propio, con almacenamiento temporal."""
import json
import time
import psutil
from test_monseo import TestEngine


def measure():
    fixture = TestEngine()
    fixture.setUp()
    try:
        process = psutil.Process()
        initial = process.memory_info().rss
        cpu = time.process_time_ns()
        start = time.perf_counter_ns()
        fixture.plan()
        samples = [initial,process.memory_info().rss]
        while fixture.e.once():
            samples.append(process.memory_info().rss)
        elapsed = time.perf_counter_ns()-start
        used = time.process_time_ns()-cpu
        tasks = fixture.tasks()
        if len(tasks)!=3 or any(t["status"]!="done" for t in tasks):
            raise RuntimeError("Misión incompleta")
        return dict(tools=[t["tool"] for t in tasks],cpu_ms=used/1e6,
                    wall_ms=elapsed/1e6,rss_bytes=samples,
                    peak_sample_bytes=max(samples),api_usd=0,energy_usd=None)
    finally:
        fixture.doCleanups()


if __name__=="__main__":
    print(json.dumps(measure()))
