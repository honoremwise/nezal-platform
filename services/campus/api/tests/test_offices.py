from .conftest import client_for

FINANCE = ("finance@example.rw", "Jean Finance")
ADMISSIONS = ("admissions@example.rw", "Chantal Admissions")


def test_registrar_names_offices_and_each_sees_only_its_own(kut, inema):
    registrar = client_for(kut)
    assert registrar.get("/api/me").json()["offices"] == ["admissions", "finance"]
    added = registrar.post("/api/offices", json={"email": "Finance@Example.rw", "name": FINANCE[1], "office": "finance"})
    assert added.status_code == 201, added.text
    assert added.json()["email"] == FINANCE[0]
    assert registrar.post("/api/offices", json={"email": FINANCE[0], "name": "x", "office": "finance"}).status_code == 409
    registrar.post("/api/offices", json={"email": ADMISSIONS[0], "name": ADMISSIONS[1], "office": "admissions"})
    assert [r["office"] for r in registrar.get("/api/offices").json()] == ["admissions", "finance"]

    finance = client_for(kut, role="member", email=FINANCE[0], name=FINANCE[1])
    assert finance.get("/api/me").json()["offices"] == ["finance"]
    assert finance.get("/api/fees/settings").status_code == 200
    assert finance.get("/api/students").status_code == 200  # to find a student to record a payment for
    assert finance.get("/api/reports/payments").status_code != 403  # allowed (404 here: no academic year yet)
    assert finance.get("/api/admissions/intakes").status_code == 403
    assert finance.get("/api/reports/applications").status_code == 403
    assert finance.get("/api/offices").status_code == 403  # only the registrar's office names people

    admissions = client_for(kut, role="member", email=ADMISSIONS[0], name=ADMISSIONS[1])
    assert admissions.get("/api/admissions/intakes").status_code == 200
    assert admissions.get("/api/fees/settings").status_code == 403

    lecturer = client_for(kut, role="member", email="lecturer@example.rw", name="Didier")
    assert lecturer.get("/api/me").json()["offices"] == []
    assert lecturer.get("/api/fees/settings").status_code == 403
    assert lecturer.get("/api/students").status_code == 403

    # Another university does not see these, and the same email there is nobody's officer.
    other = client_for(inema, role="member", email=FINANCE[0], name=FINANCE[1])
    assert other.get("/api/fees/settings").status_code == 403
    assert client_for(inema).get("/api/offices").json() == []

    role_id = registrar.get("/api/offices").json()[1]["id"]
    assert registrar.delete(f"/api/offices/{role_id}").status_code == 204
    assert finance.get("/api/fees/settings").status_code == 403
