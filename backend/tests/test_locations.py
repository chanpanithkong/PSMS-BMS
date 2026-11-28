"""Storage location hierarchy (FR-ITM-008): the hierarchy stays a tree of active locations of one branch."""


def _loc(m, code, parent=None, type_="SHELF"):
    r = m.post("/storage-locations", {"code": code, "name": code, "type": type_, "parent_id": parent})
    assert r.status_code == 201, r.text
    return r.json()


def _put(m, loc, **changes):
    body = {k: loc[k] for k in ("code", "name", "type", "parent_id", "capacity", "is_active")} | changes
    return m.put(f"/storage-locations/{loc['id']}", body)


def test_hierarchy_cannot_loop(users):
    m = users["manager"]
    vault = _loc(m, "V1", type_="VAULT")
    safe = _loc(m, "V1-S1", vault["id"], "SAFE")
    shelf = _loc(m, "V1-S1-A", safe["id"])
    for parent in (vault["id"], safe["id"], shelf["id"]):           # itself or any of its descendants
        r = _put(m, vault, parent_id=parent)
        assert r.status_code == 422 and r.json()["errors"][0]["field"] == "parent_id", r.text
    assert _put(m, shelf, parent_id=vault["id"]).status_code == 200  # moving up the tree is fine
    tree = {l["code"]: l["parent_id"] for l in m.get("/storage-locations").json()}
    assert tree == {"V1": None, "V1-S1": vault["id"], "V1-S1-A": vault["id"]}


def test_parent_must_exist_and_be_active(users):
    m = users["manager"]
    vault = _loc(m, "V1", type_="VAULT")
    r = m.post("/storage-locations", {"code": "X", "name": "X", "type": "BIN", "parent_id": "00000000-0000-0000-0000-000000000001"})
    assert r.status_code == 422, r.text
    old = _loc(m, "OLD", type_="SAFE")
    assert _put(m, old, is_active=False).status_code == 200
    r = m.post("/storage-locations", {"code": "B1", "name": "B1", "type": "BIN", "parent_id": old["id"]})
    assert r.status_code == 422 and "inactive" in r.json()["detail"], r.text
    child = _loc(m, "V1-B", vault["id"], "BIN")
    r = _put(m, vault, is_active=False)                               # active sub-location blocks deactivation
    assert r.status_code == 409, r.text
    assert _put(m, child, code="OLD").status_code == 409              # codes stay unique on rename
