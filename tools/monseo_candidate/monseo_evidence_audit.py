"""MonSEO: auditoria offline de recibos (12), conciliacion (13) y metricas (14).
No red, no publicacion, no acceso a bases de datos. Python 3.11+.
"""
import argparse
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import unittest
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

FIELDS = {
    "12": "platform account task approval_hash idempotency_key remote_id receipt",
    "13": "platform account receipt remote_id status checked_at",
    "14": "platform account remote_id date metric value unit timezone",
}
PLATFORMS = {"facebook", "instagram", "youtube", "tiktok", "press", "other"}
STATES = {"published", "scheduled", "processing", "failed", "removed", "not_found"}
LIMIT = 10_000
OPAQUE = re.compile(r"[A-Za-z0-9_.:@-]{1,200}\Z")
SHA = re.compile(r"[a-f0-9]{64}\Z")

def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)

def digest(obj):
    return hashlib.sha256(canonical(obj).encode("ascii")).hexdigest()

def need(condition, message):
    if not condition:
        raise ValueError(message)

def opaque(value):
    return isinstance(value, str) and OPAQUE.fullmatch(value) is not None

def timestamp(value):
    parsed = dt.datetime.fromisoformat(value)
    need(parsed.tzinfo is not None, "checked_at requiere zona horaria")
    return parsed.astimezone(dt.timezone.utc)

def validate(bundle):
    need(isinstance(bundle, dict) and set(bundle) == {"authorization_reference", "platform", "account", "rows"}, "Campos de paquete invalidos")
    need(opaque(bundle["authorization_reference"]), "Referencia de autorizacion invalida")
    need(bundle["platform"] in PLATFORMS and opaque(bundle["account"]), "Destino invalido")
    rows = bundle["rows"]
    need(isinstance(rows, dict) and set(rows) == set(FIELDS), "Se requieren las tres listas 12, 13, 14 (pueden estar vacias)")
    for code, fields in FIELDS.items():
        batch = rows[code]
        need(isinstance(batch, list) and len(batch) <= LIMIT, "Limite de filas excedido")
        for row in batch:
            need(isinstance(row, dict) and set(row) == set(fields.split()), f"Campos invalidos en {code}")
            need(row["platform"] == bundle["platform"] and row["account"] == bundle["account"], "Mezcla de cuentas o plataformas")
            for key, value in row.items():
                if key == "value":
                    need(type(value) in (int, float) and abs(value) <= 1e15 and math.isfinite(value), "Valor invalido")
                elif key == "checked_at":
                    timestamp(value)
                elif key == "date":
                    need(isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value), "Fecha ISO invalida")
                    dt.date.fromisoformat(value)
                elif key == "timezone":
                    need(isinstance(value, str) and len(value) <= 100, "Zona horaria invalida")
                    # Windows sin tzdata reconoce UTC; otras zonas requieren tzdata existente.
                    try:
                        ZoneInfo(value)
                    except ZoneInfoNotFoundError:
                        need(value == "UTC", "Zona horaria desconocida o tzdata no instalado")
                elif key == "approval_hash":
                    need(isinstance(value, str) and SHA.fullmatch(value), "Huella SHA-256 invalida")
                else:
                    need(opaque(value), f"Identificador invalido: {key}")
            if code == "13":
                need(row["status"] in STATES, "Estado remoto no reconocido")
    return rows

def audit(bundle):
    rows = validate(bundle)
    findings = []
    def issue(code, row):
        findings.append({"code": code, "row_sha256": digest(row)})
    receipts, remote, keys, tasks = {}, {}, {}, {}
    for row in rows["12"]:
        for field, index in (("receipt", receipts), ("remote_id", remote), ("idempotency_key", keys), ("task", tasks)):
            k = row[field]
            if k in index:
                issue("duplicate_" + field, row)
            else:
                index[k] = row
    observations = {}
    for row in rows["13"]:
        r = receipts.get(row["receipt"])
        if not r or r["remote_id"] != row["remote_id"]:
            issue("unmatched_status", row)
            continue
        when = timestamp(row["checked_at"])
        versions = observations.setdefault(row["receipt"], {})
        if when in versions:
            issue("duplicate_or_conflicting_status", row)
        else:
            versions[when] = row
    latest = {}
    for receipt, row in receipts.items():
        versions = observations.get(receipt)
        if not versions:
            issue("missing_status", row)
        else:
            latest[receipt] = versions[max(versions)]["status"]
            if latest[receipt] != "published":
                issue("not_confirmed_published", row)
    seen_metrics, units, metered = set(), {}, set()
    for row in rows["14"]:
        r = remote.get(row["remote_id"])
        if not r:
            issue("orphan_metric", row)
        elif latest.get(r["receipt"]) != "published":
            issue("metric_without_published_status", row)
        else:
            metered.add(row["remote_id"])
        key = (row["remote_id"], row["date"], row["metric"])
        if key in seen_metrics:
            issue("duplicate_or_conflicting_metric", row)
        seen_metrics.add(key)
        spec = (row["unit"], row["timezone"])
        if row["metric"] in units and units[row["metric"]] != spec:
            issue("incompatible_metric_definition", row)
        units[row["metric"]] = spec
    for remote_id, r in remote.items():
        if latest.get(r["receipt"]) == "published" and remote_id not in metered:
            issue("missing_metrics", r)
    if not receipts:
        issue("no_receipts", [])
    return {
        "schema": "monseo-offline-audit/1",
        "input_sha256": digest(bundle),
        "rows": {k: len(v) for k, v in rows.items()},
        "claimed_published": sum(v == "published" for v in latest.values()),
        "findings": findings,
        "internally_consistent": not findings,
        "external_execution_verified": False,
        "authorization_verified": False,
        "coverage_verified": False,
        "points_awarded": 0,
    }

def read_bundle(path):
    def unique(pairs):
        obj = dict(pairs)
        need(len(obj) == len(pairs), "Clave JSON repetida")
        return obj
    def invalid(_):
        raise ValueError("Numero JSON invalido")
    with path.open("rb") as f:
        raw = f.read(16 * 1024 * 1024 + 1)
    need(len(raw) <= 16 * 1024 * 1024, "Archivo supera 16 MiB")
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=invalid)

def fixture():
    base = {"platform": "facebook", "account":"demo"}
    return {"authorization_reference":"DEMO-NO-REAL", **base, "rows":{
        "12":[dict(base, task="t1", approval_hash="a"*64, idempotency_key="i1", remote_id="p1", receipt="r1")],
        "13":[dict(base, receipt="r1", remote_id="p1", status="published", checked_at="2026-12-16T10:00:00Z")],
        "14":[dict(base, remote_id="p1", date="2026-12-16", metric="views", value=0, unit="count", timezone="UTC")],
    }}

class Tests(unittest.TestCase):
    def test_good(self):
        out = audit(fixture())
        self.assertTrue(out["internally_consistent"])
        self.assertEqual(out["claimed_published"], 1)
        self.assertFalse(out["external_execution_verified"])
        self.assertEqual(out["points_awarded"], 0)
    def test_cross_channel(self):
        b=fixture(); b["rows"]["13"][0]["account"]="other"
        with self.assertRaises(ValueError): audit(b)
    def test_duplicate(self):
        b=fixture(); b["rows"]["12"] *= 2
        self.assertEqual(len(audit(b)["findings"]),4)
    def test_wrong_remote(self):
        b=fixture(); b["rows"]["13"][0]["remote_id"]="other"
        self.assertIn("unmatched_status",[x["code"] for x in audit(b)["findings"]])
    def test_removed(self):
        b=fixture(); b["rows"]["13"].append(dict(b["rows"]["13"][0], status="removed", checked_at="2026-12-17T10:00:00+00:00"))
        self.assertEqual(audit(b)["claimed_published"],0)
    def test_missing_metrics(self):
        b=fixture(); b["rows"]["14"]=[]
        self.assertEqual(audit(b)["findings"][0]["code"],"missing_metrics")
    def test_same_date_conflict(self):
        b=fixture(); b["rows"]["14"].append(dict(b["rows"]["14"][0], value=9))
        self.assertFalse(audit(b)["internally_consistent"])
    def test_invalid_hash(self):
        b=fixture(); b["rows"]["12"][0]["approval_hash"]="not-a-hash"
        with self.assertRaises(ValueError): audit(b)
    def test_extra_keys(self):
        b=fixture(); b["rows"]["12"][0]["access_token"]="fake"
        with self.assertRaises(ValueError): audit(b)
    def test_naive_time(self):
        b=fixture(); b["rows"]["13"][0]["checked_at"]="2026-12-16T10:00:00"
        with self.assertRaises(ValueError): audit(b)
    def test_same_instant(self):
        b=fixture(); b["rows"]["13"].append(dict(b["rows"]["13"][0], checked_at="2026-12-16T06:00:00-04:00"))
        self.assertFalse(audit(b)["internally_consistent"])
    def test_empty(self):
        b=fixture(); b["rows"]={k:[] for k in FIELDS}
        self.assertFalse(audit(b)["internally_consistent"])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument("--self-test", action="store_true")
    g.add_argument("--example", action="store_true", help="Emite datos ficticios, nunca evidencia real")
    g.add_argument("--audit", type=Path)
    a=p.parse_args()
    if a.self_test:
        return 0 if unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful() else 1
    if a.example:
        print(json.dumps(fixture(), indent=2))
        return 0
    try:
        out=audit(read_bundle(a.audit))
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as e:
        print("Entrada rechazada: "+type(e).__name__, file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2))
    return 0 if out["internally_consistent"] else 1

if __name__ == "__main__":
    sys.exit(main())
