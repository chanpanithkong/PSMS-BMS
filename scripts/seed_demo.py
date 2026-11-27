"""Create clearly labelled demo records through the local development API."""
import json
import secrets
from pathlib import Path
from urllib.request import build_opener, HTTPCookieProcessor, Request
from urllib.error import HTTPError
from http.cookiejar import CookieJar

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000/api/v1/"
PREFIX = "DEMO | "


def config(path):
    return dict(line.split("=", 1) for line in path.read_text().splitlines()
                if "=" in line and not line.startswith("#"))


class Client:
    def __init__(self, username, password):
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))
        self.call("auth/login", {"username": username, "password": password})

    def call(self, path, data=None):
        headers = {"X-PSMS-Request": "1", "Content-Type": "application/json"}
        if data is not None:
            headers["Idempotency-Key"] = secrets.token_hex(16)
        request = Request(BASE + path, data=json.dumps(data).encode() if data is not None else None, headers=headers)
        try:
            with self.opener.open(request, timeout=60) as response:
                return json.load(response)
        except HTTPError as error:
            raise RuntimeError(f"{path}: HTTP {error.code} {error.read().decode(errors='replace')}") from None

    def ensure(self, path, predicate, data):
        result = next((entry for entry in self.call(path) if predicate(entry)), None)
        return result if result is not None else self.call(path, data)


def seed():
    owner = Client("admin", config(ROOT / ".env")["ADMIN_PASSWORD"])
    credential_file = ROOT / ".user_credentials.demo"
    if not credential_file.exists():
        if any(u["username"] == "demo_manager" for u in owner.call("users")):
            raise RuntimeError("demo_manager exists without its local credentials file")
        credential_file.write_text("USERNAME=demo_manager\nPASSWORD=" + secrets.token_urlsafe(24) + "\nROLE=MANAGER\n")
    credentials = config(credential_file)
    owner.ensure("users", lambda u: u["username"] == "demo_manager",
                 {"username":"demo_manager","password":credentials["PASSWORD"],"role":"MANAGER"})
    manager = Client("demo_manager", credentials["PASSWORD"])
    products = {}
    for currency in ("USD", "KHR"):
        name = PREFIX + currency + " practice loan"
        product = owner.ensure("loan-products", lambda p:p["name"] == name,
            {"name":name,"currency":currency,"annual_rate":"0","max_ltv":"0.8","term_days":30,"fee":"0"})
        if product["status"] == "DRAFT":
            manager.call(f"loan-products/{product['id']}/approve",{})
        policy = owner.ensure("lifecycle-policies",lambda p:p["product_id"]==product["id"],
            {"product_id":product["id"],"grace_days":7,"renewal_enabled":True,"max_renewals":2,
             "forfeiture_enabled":False,"minimum_notice_days":7})
        if policy["status"]=="DRAFT":
            manager.call(f"lifecycle-policies/{policy['id']}/approve",{})
        products[currency] = product
    cases = [
        ("Sokha", "Gold bracelet", "Jewellery", "USD", "600", "300", "ACTIVE", "75"),
        ("Dara", "Laptop", "Electronics", "USD", "500", "250", "ACTIVE", "50"),
        ("Sreyneang", "Silver necklace", "Jewellery", "KHR", "1000000", "500000", "ACTIVE", "100000"),
        ("Vannak", "Smartphone", "Electronics", "USD", "400", "200", "REDEEMED", "200"),
        ("Maly", "Wristwatch", "Watch", "USD", "250", "100", "APPROVED", None),
        ("Bopha", "Camera", "Electronics", "USD", "300", "150", "DRAFT", None),
        ("Rith", "Gold ring", "Jewellery", "KHR", "800000", "400000", "ACTIVE", None),
        ("Chenda", "Tablet", "Electronics", "USD", "200", "100", "DRAFT", None),
    ]
    for i,(name,item_name,category,currency,value,principal,target,payment_amount) in enumerate(cases,1):
        phone=f"DEMO-{i:04d}"
        customer=owner.ensure("customers",lambda c:c["phone"]==phone,
                              {"name":PREFIX+name,"phone":phone})
        item=owner.ensure("items",lambda r:r["customer_id"]==customer["id"] and r["name"]==PREFIX+item_name,
            {"customer_id":customer["id"],"name":PREFIX+item_name,"category":category,
             "description":"Fictional development collateral","assessed_value":value})
        contract=owner.ensure("contracts",lambda c:c["item_id"]==item["id"],
            {"customer_id":customer["id"],"item_id":item["id"],"product_id":products[currency]["id"],"principal":principal})
        path=f"contracts/{contract['id']}"
        if contract["status"]=="DRAFT" and target!="DRAFT":
            contract=manager.call(path+"/submit",{})
        if contract["status"]=="APPROVED" and target in ("ACTIVE","REDEEMED"):
            contract=owner.call(path+"/activate",{"method":"BANK","reference":f"DEMO-DISB-{i}"})
        if contract["status"]=="ACTIVE":
            current_item=next(r for r in owner.call("items") if r["id"]==item["id"])
            if current_item["status"]=="INTAKE_PENDING":
                owner.call(f"items/{item['id']}/intake",{"location":"DEMO-SAFE-A" if category=="Jewellery" else "DEMO-SHELF-B"})
            if payment_amount and not any(p["contract_id"]==contract["id"] and p["reference"]==f"DEMO-PAY-{i}" for p in owner.call("payments")):
                owner.call(path+"/payments",{"amount":payment_amount,"method":"BANK","reference":f"DEMO-PAY-{i}"})
        current=next(c for c in owner.call("contracts") if c["id"]==contract["id"])
        if target=="REDEEMED" and current["status"]=="REDEMPTION_PAID":
            owner.call(path+"/release",{"recipient_name":PREFIX+name,"ticket_number":f"PS-{contract['id']:06d}"})
        print(f"Demo case {i}: contract #{contract['id']} ({target})")
    customers=owner.call("customers")
    items=owner.call("items")
    contracts=owner.call("contracts")
    ids={c["id"] for c in customers if c["name"].startswith(PREFIX)}
    print(f"Verified {len(ids)} demo customers; {sum(i['customer_id'] in ids for i in items)} demo items; {sum(c['customer_id'] in ids for c in contracts)} demo contracts.")
    owner.call("auth/logout",{})
    manager.call("auth/logout",{})


if __name__ == "__main__":
    seed()
