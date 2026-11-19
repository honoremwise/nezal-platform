"""Personal data export, retention and erasing former staff, and who looked at what."""

from datetime import date

from app.routes.api import today
from app.routes.privacy import run_retention

from .conftest import client_for
from .test_hr import hire


def leaver(c):
    e = hire(c, "Paul", "Habimana", email="paul@kasha.rw", national_id="1198880012345999", bank_name="BK", bank_account="000777", hire_date="2019-01-01",
             phone="0788123456")
    c.post(f"/api/employees/{e['id']}/contracts", json={"kind": "permanent", "start_date": "2019-01-01", "gross_salary": 400_000})
    return e


def test_my_data_and_hr_export(kasha):
    c = client_for(kasha)
    e = hire(c, email="eric@kasha.rw", national_id="1199080012345123")
    c.post(f"/api/employees/{e['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": 500_000})

    me = client_for(kasha, role="member", email="eric@kasha.rw").get("/api/me/personal-data.json")
    assert me.status_code == 200 and "attachment" in me.headers["content-disposition"]
    data = me.json()
    assert data["person"]["national_id"] == "1199080012345123" and data["contracts"][0]["gross_salary"] == 500_000
    assert "who_looked" in data and "change_history" in data
    assert client_for(kasha, role="member", email="nobody@kasha.rw").get("/api/me/personal-data.json").status_code == 404

    hr = c.get(f"/api/employees/{e['id']}/personal-data.json")
    assert hr.status_code == 200 and hr.json()["person"]["code"] == e["code"]
    log = c.get(f"/api/access-log?employee_id={e['id']}").json()
    assert [a["what"] for a in log] == ["export"]


def test_access_log_for_documents_contracts_and_pay(kasha):
    c = client_for(kasha)
    e = hire(c, email="eric@kasha.rw")
    c.get(f"/api/employees/{e['id']}/contracts")
    c.get(f"/api/employees/{e['id']}/pay-history")
    mine = client_for(kasha, role="member", email="eric@kasha.rw").get("/api/me/personal-data.json").json()
    looked = {a["what"] for a in mine["who_looked"]}
    assert {"contracts", "pay_history"} <= looked


def test_erase_now(kasha):
    c = client_for(kasha)
    e = leaver(c)
    assert c.post(f"/api/employees/{e['id']}/erase", json={"confirm": e["code"]}).json()["detail"]["code"] == "still_employed"
    assert c.post(f"/api/employees/{e['id']}/left", json={"left_on": "2020-03-31", "reason": "Moved to Kenya"}).status_code == 200
    assert c.post(f"/api/employees/{e['id']}/erase", json={"confirm": "EMP-9999"}).json()["detail"]["code"] == "confirm_code"
    hr_only = client_for(kasha, role="member", email="hr@kasha.rw")
    assert hr_only.post(f"/api/employees/{e['id']}/erase", json={"confirm": e["code"]}).status_code == 403

    done = c.post(f"/api/employees/{e['id']}/erase", json={"confirm": e["code"]})
    assert done.status_code == 200 and done.json()["name"] == f"Former employee {e['code']}"
    back = c.get(f"/api/employees/{e['id']}").json()
    assert back["anonymised_at"] and back["phone"] is None and back["left_reason"] is None
    assert c.post(f"/api/employees/{e['id']}/erase", json={"confirm": e["code"]}).json()["detail"]["code"] == "already_erased"
    assert c.patch(f"/api/employees/{e['id']}", json={"first_name": "Paul", "last_name": "H", "hire_date": "2019-01-01"}) \
        .json()["detail"]["code"] == "already_erased"
    history = [h for h in c.get(f"/api/change-log?employee_id={e['id']}").json() if h["entity"] == "employee"]
    text = str([(h["label"], h["changes"]) for h in history])
    assert "Paul" not in text and "1198880012345999" not in text and "Habimana" not in text and "Kenya" not in text
    assert any(h["action"] == "erased" for h in history)
    payslips = c.get("/api/employees", params={"status": "left"}).json()
    assert all("Paul" not in p["full_name"] for p in payslips)


def test_retention_job(kasha):
    c = client_for(kasha)
    e = leaver(c)
    assert c.post(f"/api/employees/{e['id']}/left", json={"left_on": "2020-03-31"}).status_code == 200
    keep = hire(c, "Grace", "Ineza", email="grace@kasha.rw")
    c.post(f"/api/employees/{keep['id']}/left", json={"left_on": date.today().isoformat()})

    assert c.get("/api/settings/privacy").json() == {"retention_years": None, "due": 0}
    assert run_retention(today()) == {}
    s = c.put("/api/settings/privacy", json={"retention_years": 5}).json()
    assert s == {"retention_years": 5, "due": 1}
    assert c.put("/api/settings/privacy", json={"retention_years": 0}).status_code == 422
    assert run_retention(today()) == {str(kasha.id): 1}
    assert run_retention(today()) == {}
    assert c.get(f"/api/employees/{e['id']}").json()["first_name"] == "Former employee"
    assert c.get(f"/api/employees/{keep['id']}").json()["first_name"] == "Grace"
