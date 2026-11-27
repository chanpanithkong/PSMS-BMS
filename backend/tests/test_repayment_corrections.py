"""Run against an explicitly selected disposable database after alembic upgrade head."""
import os
import secrets
import unittest
from decimal import Decimal
from uuid import uuid4


@unittest.skipUnless(os.environ.get("PSMS_INTEGRATION") == "1", "requires disposable PostgreSQL")
class RepaymentCorrectionTests(unittest.TestCase):
    def test_non_cash_reversal_and_refund(self):
        from fastapi.testclient import TestClient
        from main import app
        from sqlalchemy.engine import make_url
        self.assertTrue(make_url(os.environ["DATABASE_URL"]).database.endswith("_test"))
        name = "manager-" + uuid4().hex
        password = secrets.token_urlsafe(20)
        with TestClient(app, base_url="https://testserver") as owner, TestClient(app, base_url="https://testserver") as manager:
            def post(client, path, data, status=200):
                response = client.post("/api/v1/" + path, json=data, headers={"X-PSMS-Request":"1","Idempotency-Key":uuid4().hex})
                self.assertEqual(response.status_code,status,response.text)
                return response.json()

            post(owner,"auth/login",{"username":"admin","password":os.environ["ADMIN_PASSWORD"]})
            post(owner,"users",{"username":name,"password":password,"role":"MANAGER"},201)
            post(manager,"auth/login",{"username":name,"password":password})
            customer = post(owner,"customers",{"name":"Test customer","phone":uuid4().hex},201)
            item = post(owner,"items",{"customer_id":customer["id"],"category":"Watch","name":"Test watch","assessed_value":"200"},201)
            product = post(owner,"loan-products",{"name":"Test product","currency":"USD","annual_rate":"0","term_days":30,"max_ltv":"1","fee":"0"},201)
            post(manager,f"loan-products/{product['id']}/approve",{})
            contract = post(owner,"contracts",{"item_id":item["id"],"customer_id":customer["id"],"product_id":product["id"],"principal":"100"},201)
            path = f"contracts/{contract['id']}"
            post(manager,path+"/submit",{})
            post(owner,path+"/activate",{"method":"BANK","reference":"issued"})
            payment = post(owner,path+"/payments",{"method":"BANK","reference":"received","amount":"100"},201)
            receipt = f"payments/{payment['id']}"
            request = post(owner,receipt+"/reversal-requests",{"reason":"Incorrect receipt"})
            decision = f"approval-requests/{request['id']}/approve"
            post(owner,decision,{},409)
            post(manager,decision,{})
            post(manager,decision,{},409)
            quote = owner.get("/api/v1/"+path+"/quote").json()
            self.assertEqual(Decimal(quote["payoff"]),Decimal(100))
            request = post(owner,receipt+"/refund-requests",{"reason":"Return receipt funds"})
            action = f"approval-requests/{request['id']}"
            post(manager,action+"/approve",{})
            post(owner,action+"/refund",{"method":"BANK","reference":"returned"})
            post(owner,action+"/refund",{"method":"BANK","reference":"returned"},409)
            entry = next(row for row in owner.get("/api/v1/payments").json() if row["id"] == payment["id"])
            self.assertEqual(entry["status"],"REVERSED")
            self.assertEqual(Decimal(entry["refund_due"]),0)
            register = owner.get("/api/v1/documents", params={"contract_id":contract["id"]}).json()
            self.assertEqual({row["kind"] for row in register}, {"CONTRACT","TICKET","RECEIPT"})
            from hashlib import sha256
            from io import BytesIO
            from pypdf import PdfReader
            for row in register:
                pdf = owner.get(f"/api/v1/documents/{row['id']}/pdf")
                self.assertEqual(pdf.status_code, 200)
                self.assertEqual(sha256(pdf.content).hexdigest(), row["sha256"])
                self.assertIn(row["number"], PdfReader(BytesIO(pdf.content)).pages[0].extract_text())
            new_password = secrets.token_urlsafe(24)
            changed = manager.post("/api/v1/auth/password/change",
                json={"current_password":password,"new_password":new_password},headers={"X-PSMS-Request":"1"})
            self.assertEqual(changed.status_code, 204)
            self.assertEqual(manager.get("/api/v1/auth/me").status_code, 401)
            post(manager,"auth/login",{"username":name,"password":password},401)
            post(manager,"auth/login",{"username":name,"password":new_password})
            staff = next(row for row in owner.get("/api/v1/users").json() if row["username"] == name)
            post(owner,f"users/{staff['id']}/deactivate",{"reason":"End of test access"})
            self.assertEqual(manager.get("/api/v1/auth/me").status_code,401)
