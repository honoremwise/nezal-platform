"""Staff requests: the starter desks, request types with the company's own forms, approvals, and a request
raised from another Nezal application."""

from .conftest import client_for
from .test_files import PNG

HR_MANAGER = "grace@kasha.rw"
CEO = "patrick@kasha.rw"
STAFF = "olivier@kasha.rw"


def desk(c, name):
    return next(d for d in c.get("/api/desks").json() if d["name"] == name)


def rtype(d, name):
    return next(t for t in d["types"] if t["name"] == name)


def test_a_new_business_starts_with_three_desks(kasha):
    c = client_for(kasha)
    desks = {d["name"]: d for d in c.get("/api/desks").json()}
    assert set(desks) == {"IT support", "Finance and travel", "Customer care"}
    assert desks["Customer care"]["kind"] == "customers"
    finance = desks["Finance and travel"]
    assert [t["name"] for t in finance["types"]] == ["Mission money", "Transport booking", "Hotel booking", "Refund of expenses", "Payment request"]
    mission = rtype(finance, "Mission money")
    assert [(f["key"], f["kind"], f["required"]) for f in mission["fields"]][:5] == [
        ("destination", "text", True), ("purpose_of_the_mission", "textarea", True), ("dates", "daterange", True),
        ("days_of_allowance", "number", True), ("amount_requested", "money", True)]
    assert desks["IT support"]["targets"]["urgent"] == {"respond": 30, "resolve": 240}
    # Staff see only the staff desks, without their setup.
    staff = client_for(kasha, role="member", email=STAFF, name="Olivier Niyonzima")
    seen = staff.get("/api/desks").json()
    assert {d["name"] for d in seen} == {"IT support", "Finance and travel"} and "agents" not in seen[0]
    catalog = staff.get("/api/catalog").json()
    assert [t["name"] for t in next(d for d in catalog if d["name"] == "Finance and travel")["types"]][0] == "Mission money"


def test_the_company_designs_its_own_forms(kasha):
    c = client_for(kasha)
    finance = desk(c, "Finance and travel")
    made = c.post(f"/api/desks/{finance['id']}/types", json={
        "name": "Fuel card top-up", "priority": "high", "fields": [
            {"label": "Car plate", "kind": "text", "required": True},
            {"label": "Litres", "kind": "number", "required": True},
            {"label": "Station", "kind": "select", "options": ["Kigali", "Huye", "Musanze"]},
            {"label": "Urgent", "kind": "checkbox"}]})
    assert made.status_code == 201, made.text
    assert [f["key"] for f in made.json()["fields"]] == ["car_plate", "litres", "station", "urgent"]
    for bad, field in [({"label": "", "kind": "text"}, "fields.0.label"), ({"label": "X", "kind": "photo"}, "fields.0.kind"),
                       ({"label": "Pick", "kind": "select", "options": []}, "fields.0.options")]:
        r = c.post(f"/api/desks/{finance['id']}/types", json={"name": "Bad", "fields": [bad]})
        assert r.json()["detail"]["field"] == field, bad
    twice = c.post(f"/api/desks/{finance['id']}/types", json={"name": "Twice", "fields": [
        {"key": "a", "label": "A", "kind": "text"}, {"key": "a", "label": "B", "kind": "text"}]})
    assert twice.json()["detail"]["code"] == "duplicate_field"
    staff = client_for(kasha, role="member", email=STAFF)
    assert staff.post(f"/api/desks/{finance['id']}/types", json={"name": "Mine"}).json()["detail"]["code"] == "admins_only"


def test_mission_money_is_approved_in_order_then_worked(kasha, outbox):
    c = client_for(kasha)
    finance = desk(c, "Finance and travel")
    mission = rtype(finance, "Mission money")
    c.post(f"/api/desks/{finance['id']}/agents", json={"email": "finance@kasha.rw", "name": "Diane Finance", "role": "lead"})
    c.put(f"/api/types/{mission['id']}", json={**mission, "approvers": [
        {"email": HR_MANAGER, "name": "Grace Uwimana"}, {"email": CEO, "name": "Patrick Nkurunziza"}]})
    staff = client_for(kasha, role="member", email=STAFF, name="Olivier Niyonzima")
    good = {"destination": "Musanze", "purpose_of_the_mission": "Train the new branch", "dates": {"from": "2026-12-07", "to": "2026-12-09"},
            "days_of_allowance": 3, "amount_requested": 45000, "transport": "Bus", "hotel_needed": True,
            "paid_to_momo_or_bank_account": "MoMo 0788 000 000"}

    missing = staff.post("/api/tickets", json={"desk_id": finance["id"], "type_id": mission["id"],
                                               "answers": {**good, "destination": ""}})
    assert missing.json()["detail"] == {"code": "answer_required", "field": "answers.destination"}
    wrong = staff.post("/api/tickets", json={"desk_id": finance["id"], "type_id": mission["id"],
                                             "answers": {**good, "dates": {"from": "2026-12-09", "to": "2026-12-07"}}})
    assert wrong.json()["detail"] == {"code": "invalid_answer", "field": "answers.dates"}
    bad_choice = staff.post("/api/tickets", json={"desk_id": finance["id"], "type_id": mission["id"],
                                                  "answers": {**good, "transport": "Helicopter"}})
    assert bad_choice.json()["detail"]["field"] == "answers.transport"
    too_many = staff.post("/api/tickets", json={"desk_id": finance["id"], "type_id": mission["id"],
                                                "answers": {**good, "days_of_allowance": 5}})
    assert too_many.json()["detail"] == {"code": "more_days_than_dates", "field": "answers.days_of_allowance"}

    made = staff.post("/api/tickets", json={"desk_id": finance["id"], "type_id": mission["id"], "subject": "Mission to Musanze",
                                            "answers": good})
    assert made.status_code == 201, made.text
    t = made.json()
    assert t["status"] == "approval" and t["waiting_for"]["email"] == HR_MANAGER and t["clock"]["stopped"]
    amount = next(a for a in t["answers"] if a["key"] == "amount_requested")
    assert amount == {"key": "amount_requested", "label": "Daily allowance", "kind": "money", "value": 45000, "currency": "RWF"}
    total = next(a for a in t["answers"] if a["key"] == "total_amount")
    assert (total["label"], total["value"]) == ("Total amount", 135000)  # 3 days x 45,000, worked out by the server
    assert {m["To"] for m in outbox} == {STAFF, HR_MANAGER}  # the requester, and the first approver (not the desk yet)

    # Not by the desk, not by the CEO before the HR manager, not by the requester.
    agent = client_for(kasha, role="member", email="finance@kasha.rw")
    assert agent.post(f"/api/tickets/{t['id']}/messages", json={"body": "On it"}).json()["detail"]["code"] == "waiting_for_approval"
    ceo = client_for(kasha, role="member", email=CEO, name="Patrick Nkurunziza")
    assert ceo.post(f"/api/tickets/{t['id']}/decide", json={"approve": True}).json()["detail"]["code"] == "not_your_approval"
    hr = client_for(kasha, role="member", email=HR_MANAGER, name="Grace Uwimana")
    assert hr.get("/api/approvals").json()["waiting"][0]["id"] == t["id"]
    assert hr.post(f"/api/tickets/{t['id']}/decide", json={"approve": False}).json()["detail"]["code"] == "note_required"
    first = hr.post(f"/api/tickets/{t['id']}/decide", json={"approve": True}).json()
    assert first["status"] == "approval" and first["waiting_for"]["email"] == CEO
    assert hr.get("/api/approvals").json()["waiting"] == []
    outbox.clear()
    done = ceo.post(f"/api/tickets/{t['id']}/decide", json={"approve": True, "note": "Go ahead"}).json()
    assert done["status"] == "new" and not done["clock"]["stopped"]
    assert {m["To"] for m in outbox} == {STAFF, "finance@kasha.rw"}  # approved: requester told, desk told

    queue = agent.get("/api/tickets").json()
    assert [x["id"] for x in queue["tickets"]] == [t["id"]] and queue["counts"]["new"] == 1
    replied = agent.post(f"/api/tickets/{t['id']}/messages", json={"body": "Paid to your MoMo."}).json()
    assert replied["status"] == "open" and replied["clock"]["respond"]["done"]
    note = agent.post(f"/api/tickets/{t['id']}/messages", json={"body": "Check the hotel invoice later", "internal": True})
    assert note.status_code == 201
    mine = staff.get(f"/api/tickets/{t['id']}").json()
    assert all(m["kind"] != "note" for m in mine["messages"])  # internal notes stay with the desk
    assert staff.post(f"/api/tickets/{t['id']}/messages", json={"body": "x", "internal": True}).json()["detail"]["code"] == "agents_only"


def test_a_declined_request_stops_there(kasha):
    c = client_for(kasha)
    finance = desk(c, "Finance and travel")
    hotel = rtype(finance, "Hotel booking")
    c.put(f"/api/types/{hotel['id']}", json={**hotel, "approvers": [{"email": HR_MANAGER, "name": "Grace"}]})
    staff = client_for(kasha, role="member", email=STAFF)
    t = staff.post("/api/tickets", json={"desk_id": finance["id"], "type_id": hotel["id"], "answers": {
        "city": "Huye", "check_in_and_check_out": {"from": "2026-12-01", "to": "2026-12-03"}}}).json()
    assert t["subject"] == "Hotel booking"  # the type's name when no subject is given
    hr = client_for(kasha, role="member", email=HR_MANAGER)
    declined = hr.post(f"/api/tickets/{t['id']}/decide",
                       json={"approve": False, "note": "<p>Stay with the team in the <strong>guest house</strong></p>"}).json()
    assert declined["status"] == "declined"
    assert any(a["note"] == "<p>Stay with the team in the <strong>guest house</strong></p>" for a in declined["approvals"])
    assert staff.post(f"/api/tickets/{t['id']}/messages", json={"body": "Why?"}).json()["detail"]["code"] == "ticket_declined"


def test_nobody_approves_their_own_request(kasha):
    c = client_for(kasha)
    finance = desk(c, "Finance and travel")
    refund = rtype(finance, "Refund of expenses")
    c.put(f"/api/types/{refund['id']}", json={**refund, "approvers": [{"email": HR_MANAGER, "name": "Grace"}]})
    hr = client_for(kasha, role="member", email=HR_MANAGER)
    answers = {"what_was_paid": "Taxi to the airport", "amount": 15000, "date_paid": "2026-11-20"}
    no_receipt = hr.post("/api/tickets", json={"desk_id": finance["id"], "type_id": refund["id"], "answers": answers})
    assert no_receipt.json()["detail"] == {"code": "answer_required", "field": "answers.receipt"}
    receipt = hr.post("/api/files", content=PNG, headers={"X-File-Name": "receipt.png", "Content-Type": "image/png"}).json()
    t = hr.post("/api/tickets", json={"desk_id": finance["id"], "type_id": refund["id"], "answers": {
        **answers, "receipt": [{"id": receipt["id"], "claim": receipt["claim"]}]}}).json()
    # Her own step is skipped; with no other approver the desk gets it straight away.
    assert (t["status"], t["approvals"]) == ("new", [])
    assert hr.post(f"/api/tickets/{t['id']}/decide", json={"approve": True}).json()["detail"]["code"] == "not_waiting_for_approval"


def test_get_help_from_hr_or_pos(kasha):
    staff = client_for(kasha, role="member", email=STAFF)
    it = desk(client_for(kasha), "IT support")
    t = staff.post("/api/tickets", json={"desk_id": it["id"], "subject": "Payslip page is empty", "body": "Nothing shows.",
                                         "context": {"app": "hr", "page": "/my-pay", "secret": "dropped"}}).json()
    assert t["source"] == "hr" and t["context"] == {"app": "hr", "page": "/my-pay"}
    assert staff.post("/api/tickets", json={"desk_id": it["id"], "subject": "x"}).json()["detail"]["code"] == "body_required"
    assert [x["id"] for x in staff.get("/api/my/tickets").json()] == [t["id"]]
    care = desk(client_for(kasha), "Customer care")
    assert staff.post("/api/tickets", json={"desk_id": care["id"], "subject": "x", "body": "y"}).json()["detail"]["code"] == "agents_only"


def test_days_come_from_the_dates_and_nobody_approves_their_own_request(kasha):
    c = client_for(kasha)
    finance = desk(c, "Finance and travel")
    mission = rtype(finance, "Mission money")
    days = next(f for f in mission["fields"] if f["key"] == "days_of_allowance")
    assert days["days_of"] == "dates"
    c.put(f"/api/types/{mission['id']}", json={**mission, "approvers": [
        {"email": HR_MANAGER, "name": "Grace Uwimana"}, {"email": CEO, "name": "Patrick Nkurunziza"}]})
    hr = client_for(kasha, role="member", email=HR_MANAGER, name="Grace Uwimana")
    made = hr.post("/api/tickets", json={"desk_id": finance["id"], "type_id": mission["id"], "subject": "Mission to Huye", "answers": {
        "destination": "Huye", "purpose_of_the_mission": "Audit", "dates": {"from": "2026-12-02", "to": "2026-12-12"},
        "amount_requested": 20000, "total_amount": 1, "transport": "Bus", "paid_to_momo_or_bank_account": "0788000000"}})
    assert made.status_code == 201, made.text
    t = made.json()
    got = {a["key"]: a["value"] for a in t["answers"]}
    assert (got["days_of_allowance"], got["total_amount"]) == (11, 220_000)  # 2 to 12 December; the typed total is ignored
    # The HR manager asked: her own step is skipped, the CEO decides.
    assert t["status"] == "approval" and t["waiting_for"]["email"] == CEO and [a["email"] for a in t["approvals"]] == [CEO]


def test_a_workflow_of_four_approvers_in_order_with_a_condition(kasha):
    """A request type's own approval workflow: up to 10 people in the order the company wants; a step can apply only
    when an answer meets a condition (here the CEO, only above 500,000)."""
    c = client_for(kasha)
    finance = desk(c, "Finance and travel")
    mission = rtype(finance, "Mission money")
    steps = [{"email": "head@kasha.rw", "name": "Head of department"}, {"email": HR_MANAGER, "name": "HR manager"},
             {"email": "finance@kasha.rw", "name": "Finance"},
             {"email": CEO, "name": "CEO", "when": {"field": "amount_requested", "op": "gt", "value": "500000"}}]
    saved = c.put(f"/api/types/{mission['id']}", json={**mission, "approvers": steps})
    assert saved.status_code == 200 and [a["name"] for a in saved.json()["approvers"]] == ["Head of department", "HR manager", "Finance", "CEO"]
    assert saved.json()["approvers"][3]["when"] == {"field": "amount_requested", "op": "gt", "value": "500000"}
    bad = c.put(f"/api/types/{mission['id']}", json={**mission, "approvers": [{**steps[0], "when": {"field": "nope", "op": "gt", "value": "1"}}]})
    assert bad.json()["detail"]["code"] == "invalid_condition"
    eleven = [{"email": f"p{i}@kasha.rw", "name": f"P{i}"} for i in range(11)]
    assert c.put(f"/api/types/{mission['id']}", json={**mission, "approvers": eleven}).status_code == 422
    c.put(f"/api/types/{mission['id']}", json={**mission, "approvers": steps})

    staff = client_for(kasha, role="member", email=STAFF, name="Olivier Niyonzima")
    answers = {"destination": "Musanze", "purpose_of_the_mission": "Train", "dates": {"from": "2026-12-07", "to": "2026-12-09"},
               "days_of_allowance": 3, "amount_requested": 45000, "transport": "Bus", "hotel_needed": True,
               "paid_to_momo_or_bank_account": "MoMo 0788 000 000"}
    small = staff.post("/api/tickets", json={"desk_id": finance["id"], "type_id": mission["id"], "subject": "Small", "answers": answers}).json()
    assert [a["name"] for a in small["approvals"]] == ["Head of department", "HR manager", "Finance"]
    big = staff.post("/api/tickets", json={"desk_id": finance["id"], "type_id": mission["id"], "subject": "Big",
                                           "answers": {**answers, "amount_requested": 600000}}).json()
    assert [a["name"] for a in big["approvals"]] == ["Head of department", "HR manager", "Finance", "CEO"]
    # Each one in turn: the 2nd cannot approve before the 1st.
    head, hr = client_for(kasha, role="member", email="head@kasha.rw"), client_for(kasha, role="member", email=HR_MANAGER)
    assert hr.post(f"/api/tickets/{big['id']}/decide", json={"approve": True}).json()["detail"]["code"] == "not_your_approval"
    after = head.post(f"/api/tickets/{big['id']}/decide", json={"approve": True}).json()
    assert after["waiting_for"]["email"] == HR_MANAGER and after["status"] == "approval"
