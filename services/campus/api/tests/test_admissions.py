from datetime import date, timedelta

from .conftest import client_for, public_client, kigali_today

PDF = b"%PDF-1.4\n% a certificate\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20


def setup(c, places=2):
    school = c.post("/api/schools", json={"code": "SCI", "name": "Computing"}).json()
    dept = c.post("/api/departments", json={"code": "CS", "name": "Computer Science", "school_id": school["id"]}).json()
    progs = []
    for code, name in (("BIT", "BSc Information Technology"), ("DIT", "Diploma in IT")):
        p = c.post("/api/programmes", json={"code": code, "name": name, "department_id": dept["id"], "level": "bachelor",
                                            "duration_years": 3})
        assert p.status_code == 201, p.text
        progs.append(p.json())
    today = kigali_today()
    intake = c.post("/api/admissions/intakes", json={
        "name": "September 2027", "opens_on": (today - timedelta(days=5)).isoformat(),
        "closes_on": (today + timedelta(days=30)).isoformat(), "classes_start_on": (today + timedelta(days=60)).isoformat(),
        "is_published": True, "letter_note": "Report on the first Monday.",
        "requirements": [{"name": "School results", "required": True}, {"name": "Photo", "required": False}],
        "programmes": [{"programme_id": progs[0]["id"], "places": places}, {"programme_id": progs[1]["id"]}]})
    assert intake.status_code == 201, intake.text
    return progs, intake.json()


def upload(v, data=PDF, name="results.pdf"):
    r = v.post("/api/public/files", content=data, headers={"X-File-Name": name, "Content-Type": "application/octet-stream"})
    assert r.status_code == 201, r.text
    return r.json()


def form(intake, programme, doc, **extra):
    return {"intake_id": intake["id"], "first_name": "Belyse", "last_name": "Uwera", "date_of_birth": "2007-03-14",
            "nationality": "Rwandan", "email": "belyse@example.rw", "phone": "+250788000111",
            "first_choice_id": programme["id"], "documents": [{"id": doc["id"], "claim": doc["claim"], "requirement": "school-results"}],
            **extra}


def test_intakes_are_checked(kut):
    c = client_for(kut)
    progs, intake = setup(c)
    assert [r["key"] for r in intake["requirements"]] == ["school-results", "photo"]
    assert intake["is_open"] is True and intake["programmes"][0]["places"] == 2
    bad = c.post("/api/admissions/intakes", json={"name": "Bad", "opens_on": "2027-05-01", "closes_on": "2027-04-01"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "closes_before_opens"
    empty = c.post("/api/admissions/intakes", json={"name": "Empty", "opens_on": "2027-05-01", "closes_on": "2027-06-01",
                                                     "is_published": True})
    assert empty.json()["detail"]["code"] == "no_programmes"
    again = c.post("/api/admissions/intakes", json={"name": "September 2027", "opens_on": "2027-05-01", "closes_on": "2027-06-01"})
    assert again.status_code == 409
    staff = client_for(kut, role="member", email="lecturer@example.rw", name="Lecturer")
    assert staff.get("/api/admissions/intakes").status_code == 403


def test_apply_follow_decide_accept_enrol(kut, outbox):
    c = client_for(kut)
    progs, intake = setup(c)
    v = public_client(kut)
    listed = v.get("/api/public/admissions").json()
    assert listed["university"] == "Kigali University of Technology"
    assert [p["code"] for p in listed["intakes"][0]["programmes"]] == ["BIT", "DIT"]
    doc = upload(v)
    sent = v.post("/api/public/applications", json=form(intake, progs[0], doc, second_choice_id=progs[1]["id"], locale="fr"))
    assert sent.status_code == 201, sent.text
    number, token = sent.json()["number"], sent.json()["token"]
    assert number.startswith("APP-") and len(token) >= 40
    assert len(outbox) == 1 and outbox[0]["To"] == "belyse@example.rw" and "reçue" in outbox[0]["Subject"]
    assert f"/my-application/{token}" in outbox[0].get_content()
    mine = v.get(f"/api/public/applications/{token}").json()
    assert mine["status"] == "submitted" and mine["letter"] is None and mine["documents"][0]["requirement"] == "school-results"
    # The file is used now; the same claim cannot go with another application.
    other = v.post("/api/public/applications", json=form(intake, progs[0], doc, email="other@example.rw"))
    assert other.json()["detail"]["code"] == "file_unknown"
    assert v.post("/api/public/applications", json=form(intake, progs[0], upload(v))).json()["detail"]["code"] == "already_applied"
    assert v.post(f"/api/public/applications/{token}/respond", json={"answer": "accept"}).json()["detail"]["code"] == "no_offer"

    listed = c.get("/api/admissions/applications", params={"intake_id": intake["id"], "status": "open"}).json()
    assert listed["total"] == 1 and listed["by_status"] == {"submitted": 1}
    app_id = listed["items"][0]["id"]
    full = c.get(f"/api/admissions/applications/{app_id}").json()
    opened = c.get(f"/api/admissions/applications/{app_id}/files/{full['documents'][0]['id']}")
    assert opened.status_code == 200 and opened.content == PDF and "sandbox" in opened.headers["content-security-policy"]
    assert c.post(f"/api/admissions/applications/{app_id}/decision", json={"decision": "review"}).json()["status"] == "review"
    admitted = c.post(f"/api/admissions/applications/{app_id}/decision",
                      json={"decision": "admit", "programme_id": progs[1]["id"], "note": "Diploma first.", "staff_note": "BIT full"})
    assert admitted.status_code == 200, admitted.text
    assert admitted.json()["admitted_programme"]["code"] == "DIT" and admitted.json()["decided_by"] == "Aline Uwase"
    assert "offerte" in outbox[-1]["Subject"]
    mine = v.get(f"/api/public/applications/{token}").json()
    assert mine["status"] == "admitted" and mine["decision_note"] == "Diploma first." and "staff_note" not in mine
    assert mine["letter"]["programme"]["code"] == "DIT" and mine["letter"]["intake_note"] == "Report on the first Monday."
    assert c.post(f"/api/admissions/applications/{app_id}/enrol").json()["detail"]["code"] == "not_accepted"
    accepted = v.post(f"/api/public/applications/{token}/respond", json={"answer": "accept"})
    assert accepted.json()["status"] == "accepted"
    assert c.post(f"/api/admissions/applications/{app_id}/decision", json={"decision": "reject"}).json()["detail"]["code"] == "decision_closed"
    enrolled = c.post(f"/api/admissions/applications/{app_id}/enrol")
    assert enrolled.status_code == 200, enrolled.text
    student = enrolled.json()["student"]
    assert student["programme_code"] == "DIT" and student["study_year"] == 1 and student["intake"] == "September 2027"
    assert student["reg_number"].endswith("/00001") and student["email"] == "belyse@example.rw"
    assert student["reg_number"] in outbox[-1].get_content()
    assert v.get(f"/api/public/applications/{token}").json()["status"] == "enrolled"
    assert c.post(f"/api/admissions/applications/{app_id}/enrol").status_code == 409


def test_public_form_checks(kut):
    c = client_for(kut)
    progs, intake = setup(c)
    v = public_client(kut)
    assert v.post("/api/public/files", content=b"MZ\x90\x00", headers={"X-File-Name": "results.pdf"}).status_code == 415
    assert v.post("/api/public/files", content=PNG, headers={"X-File-Name": "photo.png"}).status_code == 201
    photo = upload(v, PNG, "photo.png")
    only_photo = form(intake, progs[0], photo)
    only_photo["documents"][0]["requirement"] = "photo"
    missing = v.post("/api/public/applications", json=only_photo)
    assert missing.status_code == 422 and missing.json()["detail"]["code"] == "document_missing"
    same = v.post("/api/public/applications", json=form(intake, progs[0], upload(v), second_choice_id=progs[0]["id"]))
    assert same.json()["detail"]["code"] == "same_choice"
    young = v.post("/api/public/applications", json=form(intake, progs[0], upload(v), date_of_birth=kigali_today().isoformat()))
    assert young.status_code == 422
    robot = v.post("/api/public/applications", json=form(intake, progs[0], upload(v), website="http://spam"))
    assert robot.status_code == 201 and robot.json()["token"] == ""
    assert c.get("/api/admissions/applications").json()["total"] == 0
    # A closed intake takes nobody.
    body = {"name": "September 2027", "opens_on": "2020-01-01", "closes_on": "2020-02-01", "is_published": True,
            "programmes": [{"programme_id": progs[0]["id"]}, {"programme_id": progs[1]["id"]}]}
    assert c.put(f"/api/admissions/intakes/{intake['id']}", json=body).status_code == 200
    assert v.get("/api/public/admissions").json()["intakes"] == []
    closed = v.post("/api/public/applications", json=form(intake, progs[0], upload(v)))
    assert closed.status_code == 409 and closed.json()["detail"]["code"] == "intake_closed"


def test_places_waitlist_and_withdraw(kut, outbox):
    c = client_for(kut)
    progs, intake = setup(c, places=1)
    v = public_client(kut)
    tokens = []
    for email in ("a@example.rw", "b@example.rw", "c@example.rw"):
        tokens.append(v.post("/api/public/applications", json=form(intake, progs[0], upload(v), email=email)).json()["token"])
    ids = [a["id"] for a in c.get("/api/admissions/applications").json()["items"]]
    assert c.post(f"/api/admissions/applications/{ids[0]}/decision", json={"decision": "admit"}).status_code == 200
    full = c.post(f"/api/admissions/applications/{ids[1]}/decision", json={"decision": "admit"})
    assert full.status_code == 409 and full.json()["detail"]["code"] == "no_places"
    assert c.post(f"/api/admissions/applications/{ids[1]}/decision", json={"decision": "waitlist"}).json()["status"] == "waitlisted"
    assert "waiting list" in outbox[-1]["Subject"]
    # The first declines: the place is free again for the waitlisted one.
    assert v.post(f"/api/public/applications/{tokens[0]}/respond", json={"answer": "decline"}).json()["status"] == "declined"
    assert c.post(f"/api/admissions/applications/{ids[1]}/decision", json={"decision": "admit"}).json()["status"] == "admitted"
    assert v.post(f"/api/public/applications/{tokens[2]}/respond", json={"answer": "withdraw"}).json()["status"] == "withdrawn"
    counts = c.get("/api/admissions/applications").json()["by_status"]
    assert counts == {"declined": 1, "admitted": 1, "withdrawn": 1}
    # After withdrawing, the same person may apply again.
    again = v.post("/api/public/applications", json=form(intake, progs[0], upload(v), email="c@example.rw"))
    assert again.status_code == 201


def test_universities_keep_their_applications(kut, inema):
    c = client_for(kut)
    progs, intake = setup(c)
    v = public_client(kut)
    token = v.post("/api/public/applications", json=form(intake, progs[0], upload(v))).json()["token"]
    other = client_for(inema, email="owner@inema.rw")
    assert other.get("/api/admissions/applications").json()["total"] == 0
    assert other.get("/api/admissions/intakes").json() == []
    app_id = c.get("/api/admissions/applications").json()["items"][0]["id"]
    assert other.get(f"/api/admissions/applications/{app_id}").status_code == 404
    # The link works only on its own university's address.
    assert public_client(inema).get(f"/api/public/applications/{token}").status_code == 404
    assert public_client(inema).get("/api/public/admissions").json()["intakes"] == []


def test_settings_and_no_emails(kut, outbox):
    c = client_for(kut)
    progs, intake = setup(c)
    saved = c.put("/api/admissions/settings", json={"emails_enabled": False, "admissions_email": "Admissions@KUT.ac.rw",
                                                    "signatory_name": "Dr. Vestine Uwimana", "signatory_title": "Registrar"})
    assert saved.json()["admissions_email"] == "admissions@kut.ac.rw"
    v = public_client(kut)
    token = v.post("/api/public/applications", json=form(intake, progs[0], upload(v))).json()["token"]
    assert outbox == []
    app_id = c.get("/api/admissions/applications").json()["items"][0]["id"]
    c.post(f"/api/admissions/applications/{app_id}/decision", json={"decision": "admit"})
    letter = v.get(f"/api/public/applications/{token}").json()["letter"]
    assert letter["signatory_name"] == "Dr. Vestine Uwimana" and letter["university"] == "Kigali University of Technology"


def test_demo_admissions():
    from sqlalchemy import func, select

    from app import demo
    from app.db import tenant_session
    from app.models import Application, Intake

    demo.seed(date(2026, 11, 29))
    with tenant_session(demo.org_id()) as db:
        intake = db.scalar(select(Intake))
        assert intake.name == "September 2027" and intake.is_published
        assert db.scalar(select(func.count()).select_from(Application)) == len(demo.APPLICANTS)
    demo.seed(date(2026, 11, 29))
    with tenant_session(demo.org_id()) as db:
        assert db.scalar(select(func.count()).select_from(Intake)) == 1


def test_application_fee_must_be_paid_or_waived_before_an_offer(kut):
    c = client_for(kut)
    progs, _ = setup(c)
    c.put("/api/fees/settings", json={"currency": "RWF", "clearance_percent": 0, "payment_instructions": "MTN MoMo code 12345"})
    today = kigali_today()
    paid_intake = c.post("/api/admissions/intakes", json={
        "name": "January 2028", "opens_on": (today - timedelta(days=1)).isoformat(), "closes_on": (today + timedelta(days=20)).isoformat(),
        "is_published": True, "application_fee": "10,000", "programmes": [{"programme_id": progs[0]["id"]}]})
    assert paid_intake.status_code == 201, paid_intake.text
    assert paid_intake.json()["application_fee"] == "10000.00"
    v = public_client(kut)
    sent = v.post("/api/public/applications", json={**form(paid_intake.json(), progs[0], upload(v)), "documents": []}).json()
    token = sent["token"]
    mine = v.get(f"/api/public/applications/{token}").json()
    assert mine["fee"] == {"amount": "10000.00", "currency": "RWF", "status": "unpaid", "reference": None, "paid_on": None,
                           "how_to_pay": "MTN MoMo code 12345"}
    app_id = c.get("/api/admissions/applications", params={"intake_id": paid_intake.json()["id"]}).json()["items"][0]["id"]
    admit = {"decision": "admit"}
    assert c.post(f"/api/admissions/applications/{app_id}/decision", json=admit).json()["detail"]["code"] == "application_fee_unpaid"
    future = v.post(f"/api/public/applications/{token}/fee", json={"reference": "MP998877", "paid_on": (today + timedelta(days=1)).isoformat()})
    assert future.json()["detail"]["code"] == "in_future"
    reported = v.post(f"/api/public/applications/{token}/fee", json={"reference": "MP998877", "paid_on": today.isoformat()}).json()
    assert reported["fee"]["status"] == "reported" and reported["fee"]["reference"] == "MP998877"
    assert c.post(f"/api/admissions/applications/{app_id}/decision", json=admit).json()["detail"]["code"] == "application_fee_unpaid"
    # The office checks the reference: wrong, back to unpaid; then right.
    back = c.post(f"/api/admissions/applications/{app_id}/fee", json={"status": "unpaid"}).json()
    assert back["fee_status"] == "unpaid" and back["fee_reference"] is None
    v.post(f"/api/public/applications/{token}/fee", json={"reference": "MP998878", "paid_on": today.isoformat()})
    confirmed = c.post(f"/api/admissions/applications/{app_id}/fee", json={"status": "paid"}).json()
    assert confirmed["fee_status"] == "paid" and confirmed["fee_handled_by"] == "Aline Uwase"
    assert v.post(f"/api/public/applications/{token}/fee", json={"reference": "X123", "paid_on": today.isoformat()}).json()["detail"]["code"] == "fee_settled"
    assert c.post(f"/api/admissions/applications/{app_id}/decision", json=admit).status_code == 200
