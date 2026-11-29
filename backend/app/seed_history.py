"""ILLUSTRATIVE trading history for development and demos — NOT real customers or transactions.

Builds a realistic history on top of the demo setup (python -m app.seed_demo) by driving the real API in-process,
one business date at a time, as the demo users: customers, pledged items with photos, approvals, disbursements,
custody intake, repayments, renewals, redemptions and releases, petty-cash expenses and daily cash sessions.
Every amount, ledger entry, receipt and audit record is produced by the application itself.

Run inside the backend container (development only):
    docker compose exec -e APP_ENV=test backend python -m app.seed_history --days 70
APP_ENV=test is required only so the API honours the per-request business date of the back-dated history.
"""
import argparse
import io
import random
import struct
import sys
import uuid
import zlib
from datetime import date, timedelta
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import select

from app.core.config import get_settings
from app.core.context import Actor
from app.core.db import SessionLocal
from app.core.deps import CSRF_COOKIE, SESSION_COOKIE
from app.models.auth import User
from app.services import auth as auth_svc

LATIN = ["Sok", "Chan", "Keo", "Lim", "Heng", "Meas", "Pich", "Sun", "Chea", "Ly", "Ouk", "Prak", "Seng", "Tep", "Nuon",
         "Khim", "Mao", "Srey", "Vann", "Yim"]
KHMER = {"Sok": "សុខ", "Chan": "ច័ន្ទ", "Keo": "កែវ", "Lim": "លឹម", "Heng": "ហេង", "Meas": "មាស", "Pich": "ពេជ្រ",
         "Sun": "ស៊ុន", "Chea": "ជា", "Ly": "លី", "Ouk": "អ៊ុក", "Prak": "ប្រាក់", "Seng": "សេង", "Tep": "ទេព",
         "Nuon": "នួន", "Khim": "ឃឹម", "Mao": "ម៉ៅ", "Srey": "ស្រី", "Vann": "វ៉ាន់", "Yim": "យឹម"}
GIVEN = [("Dara", "តារា"), ("Vibol", "វិបុល"), ("Sophea", "សុភា"), ("Bopha", "បុប្ផា"), ("Rithy", "រិទ្ធី"),
         ("Sokha", "សុខា"), ("Channa", "ចន្ទណា"), ("Kanha", "កញ្ញា"), ("Visal", "វិសាល"), ("Mony", "មុន្នី"),
         ("Pisey", "ពិសី"), ("Nary", "ណារី"), ("Samnang", "សំណាង"), ("Sreymom", "ស្រីមុំ"), ("Vuthy", "វុទ្ធី"),
         ("Leakhena", "លក្ខិណា"), ("Ratana", "រតនា"), ("Sovann", "សុវណ្ណ"), ("Thida", "ធីតា"), ("Piseth", "ពិសិដ្ឋ")]
ADDRESSES = ["Phsar Thmei, Daun Penh, Phnom Penh", "Tuol Tumpung, Chamkar Mon, Phnom Penh", "Boeung Keng Kang, Phnom Penh",
             "Teuk Thla, Sen Sok, Phnom Penh", "Stueng Meanchey, Mean Chey, Phnom Penh", "Toul Kork, Phnom Penh",
             "Chbar Ampov, Phnom Penh", "Ta Khmau, Kandal"]
PHONES = [("Apple", "iPhone 13"), ("Apple", "iPhone 14 Pro"), ("Samsung", "Galaxy S23"), ("Samsung", "Galaxy A54"),
          ("Oppo", "Reno 10"), ("Vivo", "V27")]
WATCHES = [("Seiko", "Presage", "Automatic"), ("Casio", "Edifice", "Quartz"), ("Citizen", "Eco-Drive", "Quartz"),
           ("Tissot", "PRX", "Automatic")]
EXPENSES = [("UTILITIES", "Electricity bill (EDC)", "EDC"), ("UTILITIES", "Water bill", "PPWSA"),
            ("SUPPLIES", "Receipt paper and toner", "Lucky Stationery"), ("SUPPLIES", "Seal bags and labels", "Phsar Orussey"),
            ("TRANSPORT", "Tuk-tuk to bank", "Tuk-tuk"), ("MAINTENANCE", "Air-conditioner service", "Cool Tech"),
            ("REFRESHMENTS", "Drinking water", "Vital")]
CATEGORIES = [{"code": "UTILITIES", "name": "Electricity and water"}, {"code": "SUPPLIES", "name": "Office supplies"},
              {"code": "TRANSPORT", "name": "Transport"}, {"code": "MAINTENANCE", "name": "Repairs and maintenance"},
              {"code": "REFRESHMENTS", "name": "Staff refreshments"}]


def png(rgb: tuple[int, int, int], size: int = 96) -> bytes:
    """A small solid-colour PNG used as the item intake photograph."""
    row = b"\x00" + bytes(rgb) * size
    raw = zlib.compress(row * size)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)  # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


class _Resp:
    def __init__(self, status: int, text: str):
        self.status_code, self.text = status, text

    def json(self):
        import json
        return json.loads(self.text) if self.text else None


class _HttpClient:
    """Minimal stdlib HTTP client (the production image ships without httpx) talking to a running API."""

    def __init__(self, base: str):
        if not base.startswith(("http://", "https://")):
            raise SystemExit("--base-url must start with http:// or https://")
        self.base, self.cookies = base.rstrip("/"), {}

    def _send(self, method, url, params=None, json_body=None, files=None, data=None, headers=None):
        import json
        import urllib.error
        import urllib.parse
        import urllib.request
        h = dict(headers or {})
        h["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        body = None
        if files:
            boundary = uuid.uuid4().hex
            parts = []
            crlf = bytes([13, 10])
            for k, v in (data or {}).items():
                parts.append(b'--' + boundary.encode() + crlf + f'Content-Disposition: form-data; name="{k}"'.encode()
                             + crlf + crlf + str(v).encode() + crlf)
            for k, (fname, fh, ctype) in files.items():
                parts.append(b'--' + boundary.encode() + crlf
                             + f'Content-Disposition: form-data; name="{k}"; filename="{fname}"'.encode() + crlf
                             + f'Content-Type: {ctype}'.encode() + crlf + crlf + fh.read() + crlf)
            body = b''.join(parts) + b'--' + boundary.encode() + b'--' + crlf
            h["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        elif json_body is not None:
            body, h["Content-Type"] = json.dumps(json_body).encode(), "application/json"
        q = ("?" + urllib.parse.urlencode(params)) if params else ""
        req = urllib.request.Request(self.base + url + q, data=body, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:  # nosec B310 - dev tool; --base-url checked to be http(s)
                return _Resp(r.status, r.read().decode())
        except urllib.error.HTTPError as e:
            return _Resp(e.code, e.read().decode())

    def get(self, url, params=None, headers=None):
        return self._send("GET", url, params=params, headers=headers)

    def post(self, url, json=None, files=None, data=None, headers=None):
        return self._send("POST", url, json_body=json, files=files, data=data, headers=headers)

    def put(self, url, json=None, headers=None):
        return self._send("PUT", url, json_body=json, headers=headers)


class _Cookies(dict):
    def set(self, k, v):
        self[k] = v


class Staff:
    """An API client signed in as a demo user (a short-lived session created directly, no password)."""

    def __init__(self, app, username: str, base_url: str | None = None):
        if base_url:
            self.c = _HttpClient(base_url)
            self.c.cookies = _Cookies()
        else:
            from fastapi.testclient import TestClient
            self.c = TestClient(app)
        with SessionLocal() as db:
            u = db.execute(select(User).where(User.username == username)).scalar_one()
            anon = Actor(user_id=u.id, username=u.username, branch_id=u.branch_id, roles=[], ip="127.0.0.1")
            token, csrf = auth_svc.open_session(db, u, anon, "127.0.0.1", "seed-history", method="SEED_SCRIPT")
            db.commit()
        self.c.cookies.set(SESSION_COOKIE, token)
        self.c.cookies.set(CSRF_COOKIE, csrf)
        self.csrf, self.day = csrf, None

    def _h(self, idem=True):
        h = {"X-CSRF-Token": self.csrf}
        if self.day:
            h["X-Test-Business-Date"] = self.day.isoformat()
        if idem:
            h["Idempotency-Key"] = str(uuid.uuid4())
        return h

    def get(self, url, **params):
        return self.c.get("/api/v1" + url, params=params or None, headers=self._h(False))

    def post(self, url, body=None, idem=True):
        return self.c.post("/api/v1" + url, json=body or {}, headers=self._h(idem))

    def put(self, url, body):
        return self.c.put("/api/v1" + url, json=body, headers=self._h(False))

    def upload(self, url, data: bytes, fields: dict):
        return self.c.post("/api/v1" + url, files={"file": ("photo.png", io.BytesIO(data), "image/png")}, data=fields,
                           headers=self._h(False))

    def close(self):
        self.c.post("/api/v1/auth/logout", headers=self._h(False))


def money(v) -> str:
    return str(Decimal(v).quantize(Decimal("0.01")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=70)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--leave-today-open", action="store_true", default=True)
    ap.add_argument("--base-url", help="talk to a running API started with APP_ENV=test (e.g. http://127.0.0.1:8001)")
    args = ap.parse_args()
    if get_settings().is_production:
        sys.exit("Refusing to generate illustrative history when APP_ENV=production")
    if not args.base_url and get_settings().app_env != "test":
        sys.exit("Run with APP_ENV=test so the API honours the back-dated business date (see module docstring)")
    rnd = random.Random(args.seed)  # nosec B311 - reproducible illustrative data, not security
    import os
    os.environ.setdefault("API_RATE_PER_MINUTE", "0")     # the generator posts far faster than a person
    get_settings.cache_clear()
    app = None
    if not args.base_url:
        from app.main import app
    from app.services import settings as settings_svc
    staff = {k: Staff(app, f"demo.{k}", args.base_url) for k in ("owner", "owner2", "manager", "officer", "cashier", "custodian")}
    officer, cashier, custodian, manager, owner = (staff[k] for k in ("officer", "cashier", "custodian", "manager", "owner"))
    stats = {k: 0 for k in ("customers", "items", "contracts", "approvals", "payments", "renewals", "redemptions",
                            "releases", "expenses", "sessions", "skipped")}
    errors: list[str] = []

    def ok(r, what):
        if r.status_code >= 300:
            errors.append(f"{what}: {r.status_code} {r.text[:160]}")
            stats["skipped"] += 1
            return None
        return r.json()

    def approve(req_id, who=manager):
        d = who.post(f"/approval-requests/{req_id}/decision", {"decision": "APPROVE", "note": "Checked against the file"}, idem=False)
        if d.status_code == 200:
            stats["approvals"] += 1
        return d.status_code == 200

    # expense policy (FR-CSH-006) so the petty-cash screens have data
    with SessionLocal() as db:
        need = {k: settings_svc.get(db, k) is None for k in ("expense.categories", "expense.approval_threshold")}
    for key, value in (("expense.categories", CATEGORIES), ("expense.approval_threshold", {"USD": "50.00", "KHR": "200000"})):
        if need[key]:
            r = manager.put(f"/settings/{key}", {"value": value, "reason": "Illustrative demo policy"})
            if r.status_code in (200, 201) and r.json().get("approval_request_id"):
                approve(r.json()["approval_request_id"], who=owner)

    cats = {c["code"]: c["id"] for c in manager.get("/item-categories").json()}
    locs = {l["code"]: l["id"] for l in manager.get("/storage-locations").json()}
    lp = manager.get("/loan-products").json()
    product = next(p for p in (lp["items"] if isinstance(lp, dict) else lp) if p["status"] == "ACTIVE" and p["currency"] == "USD")
    drawer = next(d for d in manager.get("/cash-drawers").json() if d["currency"] == "USD" and d["is_active"])
    customers: list[dict] = []
    active: list[dict] = []          # {id, start, customer, item, ticket, plan}
    today = date.fromisoformat(cashier.get("/settings/public/runtime").json()["business_date"])
    start = today - timedelta(days=args.days)

    def new_customer():
        fam = rnd.choice(LATIN)
        given, given_km = rnd.choice(GIVEN)
        body = {"full_name_en": f"{fam} {given}", "full_name_km": f"{KHMER[fam]} {given_km}",
                "gender": rnd.choice(["MALE", "FEMALE"]), "address": rnd.choice(ADDRESSES), "preferred_language": "km",
                "contacts": [{"type": "MOBILE", "value": f"0{rnd.choice([12, 15, 16, 17, 69, 70, 77, 78, 85, 92, 96, 97])}"
                                                         f"{rnd.randint(100000, 999999)}", "is_primary": True}],
                "identifications": [{"id_type": "NATIONAL_ID", "id_number": f"{rnd.randint(100000000, 999999999)}",
                                     "verified": True, "verification_method": "Original sighted"}]}
        c = ok(officer.post("/customers", body, idem=False), "customer")
        if c:
            stats["customers"] += 1
            customers.append(c)
        return c

    def new_item(cust):
        kind = rnd.choices(["GOLD", "JEWEL", "ELEC", "WATCH"], weights=[5, 2, 3, 1])[0]
        if kind == "GOLD":
            g = rnd.choice([3.75, 7.5, 11.25, 15.0, 18.75, 37.5])           # 1 chi = 3.75 g
            karat = rnd.choice([18, 22, 24])
            market = Decimal(g) * Decimal("75") * Decimal(karat) / 24
            body = {"description": f"Gold {rnd.choice(['chain', 'bracelet', 'ring', 'necklace', 'bangle'])} {karat}k, {g} g",
                    "attributes": {"karat": karat, "weight_g": g}, "valuation_basis": f"{g} g × {karat}k reference price, hallmark checked"}
            rgb = (212, 175, 55)
        elif kind == "JEWEL":
            market = Decimal(rnd.randint(250, 1200))
            body = {"description": rnd.choice(["Diamond ring, white gold", "Jade pendant with gold frame", "Pearl necklace, 18k clasp"]),
                    "attributes": {"material": "Gold 18k", "stones": "Natural, certificate not provided"},
                    "valuation_basis": "Comparable retail sale, stones discounted"}
            rgb = (186, 85, 211)
        elif kind == "ELEC":
            brand, model = rnd.choice(PHONES)
            market = Decimal(rnd.randint(180, 900))
            body = {"description": f"{brand} {model}, {rnd.choice(['128', '256'])} GB", "brand": brand, "model": model,
                    "serial_number": f"35{rnd.randint(10**12, 10**13 - 1)}", "attributes": {"imei": True},
                    "accessories": "Charger", "valuation_basis": "Second-hand market price, screen and battery checked"}
            rgb = (70, 90, 120)
        else:
            brand, model, mv = rnd.choice(WATCHES)
            market = Decimal(rnd.randint(150, 700))
            body = {"description": f"{brand} {model} watch", "brand": brand, "model": model,
                    "serial_number": f"W{rnd.randint(100000, 999999)}", "attributes": {"movement": mv},
                    "valuation_basis": "Model resale price, running checked"}
            rgb = (120, 120, 130)
        market = market.quantize(Decimal("1"), ROUND_DOWN)
        assessed = (market * Decimal(rnd.choice(["0.80", "0.85", "0.90"]))).quantize(Decimal("1"), ROUND_DOWN)
        body.update({"customer_id": cust["id"], "category_id": cats[kind], "condition_grade": rnd.choice(["EXCELLENT", "GOOD", "GOOD", "FAIR"]),
                     "currency": "USD", "market_value": money(market), "assessed_value": money(assessed)})
        it = ok(officer.post("/items", body, idem=False), "item")
        if not it:
            return None, None
        officer.upload(f"/items/{it['id']}/photos", png(rgb), {"stage": "INTAKE"})
        stats["items"] += 1
        return it, (kind, assessed)

    def open_session(d):
        cashier.day = d
        r = cashier.post("/cashier-sessions", {"drawer_id": drawer["id"], "opening_amount": "3000.00",
                                                "opening_source": "VAULT_TRANSFER"}, idem=False)
        s = ok(r, f"open session {d}")
        if s:
            stats["sessions"] += 1
            if s.get("business_date") and s["business_date"] != d.isoformat():
                sys.exit(f"The API ignored the back-dated business date ({s['business_date']} != {d}); start it with APP_ENV=test")
        return s

    def pawn(d, sess):
        cust = rnd.choice(customers) if customers and rnd.random() < 0.3 else new_customer()
        if not cust:
            return
        it, meta = new_item(cust)
        if not it:
            return
        kind, assessed = meta
        principal = (assessed * Decimal(rnd.choice(["0.60", "0.70", "0.75", "0.78"]))).quantize(Decimal("5"), ROUND_DOWN)
        principal = max(principal, Decimal("50"))
        c = ok(officer.post("/contracts", {"customer_id": cust["id"], "item_ids": [it["id"]], "loan_product_id": product["id"],
                                           "principal": money(principal)}, idem=False), "contract")
        if not c:
            return
        s = ok(officer.post(f"/contracts/{c['id']}/submit", {}, idem=False), "submit")
        if not s:
            return
        if s["status"] == "PENDING_APPROVAL" and not approve(s["approval_request_id"]):
            return
        a = ok(cashier.post(f"/contracts/{c['id']}/activate", {"method": "CASH", "cashier_session_id": sess["id"]}), "activate")
        if not a:
            return
        loc = locs.get({"ELEC": "SHELF-E1", "JEWEL": "SAFE-1", "WATCH": "SAFE-1"}.get(kind, "VAULT-A")) or next(iter(locs.values()))
        custodian.day = d
        custodian.post(f"/items/{it['id']}/intake", {"location_id": loc, "seal_number": f"S-{rnd.randint(10000, 99999)}"}, idem=False)
        stats["contracts"] += 1
        plan = rnd.choices(["redeem", "renew", "partial_then_redeem", "overdue", "renew_twice"], weights=[30, 25, 15, 15, 15])[0]
        active.append({"id": c["id"], "start": d, "customer": cust, "item": it, "plan": plan, "renewals": 0, "paid_partial": False})

    def repay(con, d, sess):
        q = cashier.get(f"/contracts/{con['id']}/quote", method="CASH").json()
        total = Decimal(q["total"])
        amount = min((total * Decimal(rnd.choice(["0.2", "0.3", "0.5"]))).quantize(Decimal("1"), ROUND_DOWN), total - 1)
        if amount < 5:
            return
        if ok(cashier.post(f"/contracts/{con['id']}/payments", {"amount": money(amount), "currency": "USD", "method": "CASH",
                                                               "cashier_session_id": sess["id"]}), "payment"):
            stats["payments"] += 1
            con["paid_partial"] = True

    def renew(con, d, sess):
        q = cashier.get(f"/contracts/{con['id']}/renewal-quote", method="CASH").json()
        if not q.get("eligibility", {}).get("eligible") or q["eligibility"].get("approval_required") or not q.get("amount"):
            return False
        if ok(cashier.post(f"/contracts/{con['id']}/renewals", {"amount": q["amount"], "method": "CASH",
                                                               "cashier_session_id": sess["id"]}), "renewal"):
            stats["renewals"] += 1
            con["renewals"] += 1
            con["start"] = d
            return True
        return False

    def redeem(con, d, sess):
        q = cashier.get(f"/contracts/{con['id']}/quote", method="CASH").json()
        amount = q.get("cash_payable") or q["total"]
        if not ok(cashier.post(f"/contracts/{con['id']}/redeem", {"amount": amount, "currency": "USD", "method": "CASH",
                                                                  "cashier_session_id": sess["id"]}), "redeem"):
            return False
        stats["redemptions"] += 1
        custodian.day = d
        detail = custodian.get(f"/contracts/{con['id']}").json()
        cust = con["customer"]
        rel = {"ticket_number": detail["ticket_number"], "recipient_name": cust["full_name_en"], "recipient_id_type": "NATIONAL_ID",
               "recipient_id_ref": "Original sighted at counter", "verification": {"identity_checked": True, "id_matches_record": True},
               "customer_acknowledged": True}
        if ok(custodian.post(f"/contracts/{con['id']}/release", rel), "release"):
            stats["releases"] += 1
        return True

    def expense(d, sess):
        cat, desc, payee = rnd.choice(EXPENSES)
        amount = Decimal(rnd.choice([3, 4.5, 6, 8, 12, 18, 25, 35, 42, 65, 80]))
        r = ok(cashier.post("/expenses", {"category_code": cat, "amount": money(amount), "currency": "USD",
                                          "receipt_reference": f"{payee[:3].upper()}-{rnd.randint(1000, 9999)}",
                                          "description": desc, "payee": payee, "cashier_session_id": sess["id"]}), "expense")
        if r:
            stats["expenses"] += 1
            if r["status"] == "PENDING_APPROVAL" and r.get("approval_request_id"):
                manager.day = d
                approve(r["approval_request_id"])

    def close_session(d, sess):
        s = cashier.get(f"/cashier-sessions/{sess['id']}").json()
        expected = Decimal(s["summary"]["expected"])
        counted = expected + (Decimal(rnd.choice(["-0.50", "0.25", "-0.25"])) if rnd.random() < 0.1 else 0)
        r = cashier.post(f"/cashier-sessions/{sess['id']}/close", {"counted_amount": money(counted),
                                                                   "explanation": "Coin miscount" if counted != expected else None})
        ok(r, f"close session {d}")

    d = start
    while d <= today:
        for st in staff.values():
            st.day = d
        sess = open_session(d)
        if sess:
            for con in list(active):
                age = (d - con["start"]).days
                plan = con["plan"]
                if plan == "partial_then_redeem" and age == 12 and not con["paid_partial"]:
                    repay(con, d, sess)
                elif age in (8, 15, 20) and rnd.random() < 0.12:
                    repay(con, d, sess)
                if plan in ("renew", "renew_twice") and 27 <= age <= 33 and rnd.random() < 0.5:
                    if renew(con, d, sess) and (plan == "renew" or con["renewals"] >= 2):
                        con["plan"] = rnd.choice(["redeem", "overdue"])
                    continue
                if plan in ("redeem", "partial_then_redeem") and rnd.random() < (0.06 if age < 25 else 0.35 if age <= 36 else 0):
                    if redeem(con, d, sess):
                        active.remove(con)
                    continue
                if plan == "overdue" and age > 45 and rnd.random() < 0.03:     # late payers who finally come back
                    if redeem(con, d, sess):
                        active.remove(con)
            for _ in range(rnd.choice([1, 1, 2, 2, 3]) if d.weekday() < 6 else rnd.choice([0, 1])):
                pawn(d, sess)
            if rnd.random() < 0.35:
                expense(d, sess)
            if not (d == today and args.leave_today_open):
                close_session(d, sess)
        d += timedelta(days=1)

    for st in staff.values():
        st.day = None
        st.close()
    from app.models.auth import Branch
    from app.services import collections
    with SessionLocal() as db:
        diffs = [x for b in db.execute(select(Branch.id)).scalars() for x in collections.integrity_check(db, b)["differences"]]
    print("history", start.isoformat(), "to", today.isoformat())
    for k, v in stats.items():
        print(f"  {k:12} {v}")
    print("  integrity   ", "OK" if not diffs else f"{len(diffs)} differences")
    for e in errors[:15]:
        print("  !", e)


if __name__ == "__main__":
    main()
