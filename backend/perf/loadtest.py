"""PSMS load test (NFR-PERF-001…006, TST-301…306) — run against a NON-PRODUCTION server loaded with demo data.

    python perf/loadtest.py --base-url http://127.0.0.1:8200 --creds creds.txt --users 20 --seconds 120

`creds.txt` holds "username password" lines for the demo users (python -m app.seed_demo prints them). The server
should run with API_RATE_PER_MINUTE=0, otherwise the per-session rate limit (NFR-SEC-009) throttles the virtual
users. Each virtual user signs in as one of the demo roles and repeats a mixed workload:

    NFR-PERF-001  single-record reads and form saves      p95 ≤ 500 ms, errors < 0.5 %
    NFR-PERF-002  customer / contract search                p95 ≤ 1.0 s
    NFR-PERF-003  payment postings (quote → partial payment) p95 ≤ 1.5 s
    NFR-PERF-004  standard report ≤ 1,000 rows              ≤ 5 s
    NFR-PERF-005  dashboard                                 p95 ≤ 2 s
NFR-PERF-006 (daily evaluation of 20,000 contracts) is measured separately with --batch: the evaluation is timed on
the contracts present and the per-contract time is extrapolated to 20,000.
"""
import argparse
import json
import random
import statistics
import sys
import threading
import time
import uuid
from collections import defaultdict
from pathlib import Path

import httpx

TARGETS = {"read/save": ("NFR-PERF-001", 0.5), "search": ("NFR-PERF-002", 1.0), "posting": ("NFR-PERF-003", 1.5),
           "report": ("NFR-PERF-004", 5.0), "dashboard": ("NFR-PERF-005", 2.0)}
ROLES = ["demo.cashier", "demo.officer", "demo.manager", "demo.owner", "demo.custodian", "demo.accountant"]


class User:
    def __init__(self, base: str, username: str, password: str):
        self.c = httpx.Client(base_url=base + "/api/v1", timeout=30)
        r = self.c.post("/auth/login", json={"username": username, "password": password})
        r.raise_for_status()
        self.csrf = self.c.cookies.get("psms_csrf")
        self.me = self.c.get("/auth/me").json()
        self.perms = set(self.me["permissions"])

    def call(self, method, url, **kw):
        h = kw.pop("headers", {})
        if method != "GET":
            h["X-CSRF-Token"] = self.csrf
            h.setdefault("Idempotency-Key", str(uuid.uuid4()))
        return self.c.request(method, url, headers=h, **kw)


def percentile(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8200")
    ap.add_argument("--creds", required=True)
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--seconds", type=int, default=120)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    creds = dict(l.split()[:2] for l in Path(a.creds).read_text().splitlines() if l.strip().startswith("demo."))

    # shared ids from the demo data
    seed = User(a.base_url, "demo.owner", creds["demo.owner"])
    contracts = [c for c in seed.call("GET", "/contracts", params={"status": "ACTIVE", "page_size": 100}).json()["items"]]
    customers = seed.call("GET", "/customers", params={"page_size": 100}).json()["items"]
    items = seed.call("GET", "/items", params={"page_size": 100}).json()["items"]
    if not contracts or not customers:
        sys.exit("No demo data: run app.seed_demo and app.seed_history first")
    names = [c["full_name_en"].split()[0][:4] for c in customers if c.get("full_name_en")]
    phones = [c["primary_phone"][-5:] for c in customers if c.get("primary_phone")]
    tickets = [c["ticket_number"] for c in contracts if c.get("ticket_number")]

    samples, errors, lock = defaultdict(list), defaultdict(int), threading.Lock()
    stop = time.monotonic() + a.seconds

    def rec(kind, t0, resp, ok=(200, 201)):
        dt = time.monotonic() - t0
        with lock:
            samples[kind].append(dt)
            if resp.status_code not in ok:
                errors[kind] += 1
                errors[f"{kind}:{resp.status_code}"] += 1

    def worker(i):
        role = ROLES[i % len(ROLES)]
        u = User(a.base_url, role, creds[role])
        rnd = random.Random(i)
        session = None
        if "payment.record" in u.perms:
            s = u.call("GET", "/cashier-sessions/current")
            session = s.json().get("id") if s.status_code == 200 and s.json() else None
        while time.monotonic() < stop:
            op = rnd.random()
            t0 = time.monotonic()
            if op < 0.45:
                kind = "read/save"
                pick = rnd.random()
                if pick < 0.4:
                    r = u.call("GET", f"/contracts/{rnd.choice(contracts)['id']}")
                elif pick < 0.7:
                    r = u.call("GET", f"/customers/{rnd.choice(customers)['id']}")
                elif pick < 0.85 and items:
                    r = u.call("GET", f"/items/{rnd.choice(items)['id']}")
                else:
                    r = u.call("PUT", "/auth/me/language", json={"language": rnd.choice(["en", "km"])})  # a form save
                rec(kind, t0, r)
            elif op < 0.70:
                q = rnd.choice([rnd.choice(names), rnd.choice(phones) if phones else "012", rnd.choice(tickets) if tickets else "PT-"])
                r = u.call("GET", "/search", params={"q": q}) if rnd.random() < 0.5 else u.call("GET", "/customers", params={"q": q})
                rec("search", t0, r)
            elif op < 0.85:
                r = u.call("GET", "/dashboard")
                rec("dashboard", t0, r)
            elif op < 0.95 and session:
                c = rnd.choice(contracts)
                q = u.call("GET", f"/contracts/{c['id']}/quote")
                if q.status_code == 200:
                    r = u.call("POST", f"/contracts/{c['id']}/payments",
                               json={"amount": "1.00", "currency": c["currency"], "method": "CASH", "cashier_session_id": session})
                    rec("posting", t0, r, ok=(201, 422, 409))      # 422/409 = business refusal, still a timed posting
                else:
                    rec("posting", t0, q)
            else:
                r = u.call("POST", "/reports/RPT-01/runs", json={"filters": {}, "page_size": 1000})
                rec("report", t0, r, ok=(200, 403))
            time.sleep(rnd.uniform(0.05, 0.3))             # think time

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(a.users)]
    t_start = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.monotonic() - t_start
    out = {"users": a.users, "seconds": round(elapsed, 1), "results": {}}
    total = sum(len(v) for v in samples.values())
    for kind, (nfr, target) in TARGETS.items():
        xs = samples.get(kind, [])
        p95 = percentile(xs, 95)
        out["results"][kind] = {"nfr": nfr, "requests": len(xs), "errors": errors.get(kind, 0),
                                "error_rate": round(errors.get(kind, 0) / len(xs) * 100, 2) if xs else None,
                                "median_ms": round(statistics.median(xs) * 1000) if xs else None,
                                "p95_ms": round(p95 * 1000) if p95 is not None else None,
                                "max_ms": round(max(xs) * 1000) if xs else None, "target_ms": int(target * 1000),
                                "met": (p95 is not None and p95 <= target)}
    out["throughput_rps"] = round(total / elapsed, 1)
    out["error_detail"] = {k: v for k, v in errors.items() if ":" in k}
    print(json.dumps(out, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
