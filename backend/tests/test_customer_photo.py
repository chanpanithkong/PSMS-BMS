"""Customer photograph (FR-CUS-010): only when policy permits, images only, kept as a sensitive document."""
import io

from tests.shop import customer, policy

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _upload(user, cid, data, doc_type="PHOTO", name="photo.png"):
    return user.c.post(f"/api/v1/customers/{cid}/documents", files={"file": (name, io.BytesIO(data), "image/png")},
                       data={"doc_type": doc_type, "is_sensitive": "false"}, headers=user._headers("POST", None, None))


def test_photo_requires_policy_and_is_a_sensitive_image(users):
    for k, v in (("customer.accepted_id_types", ["NATIONAL_ID"]), ("customer.id_verification_required", True)):
        policy(users, k, v)
    cid = customer(users)["id"]
    off = _upload(users["officer"], cid, PNG)
    assert off.status_code == 422 and off.json()["rule_id"] == "FR-CUS-010", off.text
    assert users["officer"].get("/settings/public/runtime").json()["customer_photo_permitted"] is False
    assert _upload(users["officer"], cid, b"%PDF-1.4 x", doc_type="ID_COPY", name="id.pdf").status_code == 201   # other documents unaffected
    policy(users, "customer.photo_permitted", True)
    assert _upload(users["officer"], cid, b"%PDF-1.4 x", name="p.pdf").status_code == 415     # photos are images only
    ok = _upload(users["officer"], cid, PNG)
    assert ok.status_code == 201 and ok.json()["doc_type"] == "PHOTO", ok.text
    docs = users["officer"].get(f"/customers/{cid}").json()["documents"]
    assert docs[0]["doc_type"] == "PHOTO" and docs[0]["is_sensitive"] is True               # newest first, forced sensitive
