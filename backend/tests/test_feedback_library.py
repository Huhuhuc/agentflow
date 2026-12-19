from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi import HTTPException
from app.auth import create_token
from app.feedback_library import extract, search
from app.models import Tenant, User
from test_agent import client, store

ROOT = "/api/v1/agent/libraries"


@pytest.fixture(autouse=True)
def isolate_library_database(monkeypatch):
    # The in-memory fixture shares one SQLite connection. An unrelated sweep
    # must not commit/rollback the fixture's open transactions.
    async def idle(factory, stop):
        await stop.wait()
    monkeypatch.setattr("app.business_recovery.watchdog", idle)


def test_revisions_and_agent(client, store):
    c, headers = client
    db, _, user, feedback = store
    key = c.post(ROOT, headers=headers, json={"name": "测试"}).json()["id"]
    url = ROOT + "/" + key

    def upload(text, version="2.4"):
        return c.post(url + "/documents", headers=headers, data={"version": version},
                      files={"file": ("notes.md", text.encode())})

    def run():
        r = c.post("/api/v1/agent/runs", headers=headers,
                   json={"feedback_id": feedback.id, "knowledge_base_id": key})
        assert r.status_code == 202
        return c.get("/api/v1/agent/runs/" + r.json()["id"], headers=headers).json()

    assert upload("火球伤害 3.0", "3.0").status_code == 201
    assert run()["status"] == "needs_information"
    assert upload("火球伤害 111").status_code == 201
    assert upload("火球伤害 111").status_code == 409
    old = run()
    assert old["status"] == "awaiting_confirmation"
    assert not old["result"]["demo_data"]
    assert old["result"]["evidence"][0]["text"] == "火球伤害 111"
    assert upload("火球伤害 222").status_code == 201
    assert run()["result"]["evidence"][0]["text"] == "火球伤害 222"
    docs = c.get(ROOT, headers=headers).json()[0]["documents"]
    assert len(docs) == 2
    doc = next(d for d in docs if d["version"] == "2.4")
    assert c.delete(url + "/documents/" + doc["id"], headers=headers).is_success
    assert run()["status"] == "needs_information"
    assert c.delete(url, headers=headers).is_success
    assert search(db, user.tenant_id, old["snapshot"]["knowledge"], "2.4", "火球")[0]["text"] == "火球伤害 111"


def test_isolation(client, store):
    c, headers = client
    db, _, user, _ = store
    t = Tenant(name="other")
    db.add(t)
    db.flush()
    other = User(tenant_id=t.id, email="other@ex.org", name="other", password_hash="unused")
    db.add(other)
    db.commit()
    key = c.post(ROOT, headers=headers, json={"name": "private"}).json()["id"]
    h = {"Authorization": f"Bearer {create_token(other)}"}
    assert c.get(ROOT, headers=h).json() == []
    assert c.post(ROOT + "/" + key + "/search", headers=h, json={"version":"2.4","query":"火球"}).status_code == 404
    assert c.delete(ROOT + "/" + key, headers=h).status_code == 404
    user.role = "viewer"
    db.commit()
    assert c.delete(ROOT + "/" + key, headers=headers).status_code == 403


def test_extract():
    f = BytesIO()
    with ZipFile(f, "w") as z:
        z.writestr("word/document.xml", '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:t>闪退</w:t></w:p>')
    assert extract(f.getvalue(), ".docx")[0]["text"] == "闪退"
    assert extract(b"a"*450, ".txt")[1]["location"].endswith("361–450")
    for data, ext in [(b"", ".md"), (b"bad", ".pdf"), (b"x", ".exe"), (b"bad", ".docx")]:
        with pytest.raises(HTTPException):
            extract(data, ext)

def test_pdf_page_location():
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, DecodedStreamObject, NameObject

    writer = PdfWriter()
    writer.add_blank_page(width=400, height=400)
    page = writer.add_blank_page(width=400, height=400)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 20 250 Td (fireball damage) Tj ET")
    page[NameObject("/Contents")] = content
    buf = BytesIO()
    writer.write(buf)
    hit = extract(buf.getvalue(), ".pdf")[0]
    assert "fireball damage" in hit["text"]
    assert hit["location"].startswith("第 2 页")


def test_library_search_cases(client):
    c, headers = client
    key = c.post(ROOT, headers=headers, json={"name": "release"}).json()["id"]
    url = ROOT + "/" + key
    for title, text in [("combat", "火球技能伤害提高"), ("crash", "切换角色时闪退"),
                        ("queue", "匹配排队时间调整"), ("other", "火球特效调整")]:
        assert c.post(url + "/documents", headers=headers, data={"version": "2.4"},
                      files={"file": (title + ".txt", text.encode())}).is_success
    for query, expected in [("火球技能伤害", "combat"), ("切换角色闪退", "crash"),
                            ("排队时间", "queue"), ("金币充值", None)]:
        response = c.post(url + "/search", headers=headers, json={"version":"2.4", "query":query})
        assert response.is_success
        hits = response.json()
        if expected:
            assert hits[0]["title"] == expected + ".txt"
        else:
            assert hits == []
