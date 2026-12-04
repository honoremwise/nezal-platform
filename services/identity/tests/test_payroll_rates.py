"""Payroll rates kept by super admins, read by Nezal HR; the local demo seeder."""

from sqlalchemy import select

from app import demo
from app.models import AuditLog, Membership, Organization, PayrollRateSet, SalaryScale, User

from .conftest import admin_signed_in, csrf_of, enter_code, make_user, sign_in


def rate_form(client, **overrides):
    data = {"csrf": csrf_of(client, "/admin/payroll-rates"), "starts_on": "2027-01-01", "note": "Order 086/01",
            "limit_0": "60000", "rate_0": "0", "limit_1": "100,000", "rate_1": "10", "limit_2": "200000", "rate_2": "20",
            "limit_3": "", "rate_3": "30", "pension_ee": "7", "pension_er": "7", "maternity_ee": "0.3",
            "maternity_er": "0,3", "hazards": "2", "cbhi": "0.5"}
    data.update(overrides)
    return data


def test_super_admin_sets_payroll_rates_and_hr_reads_them(client, db):
    admin_signed_in(client, db)
    saved = client.post("/admin/payroll-rates", data=rate_form(client), follow_redirects=False)
    assert saved.status_code == 303
    r = db.scalar(select(PayrollRateSet))
    assert r.paye_bands == [[60000, "0"], [100000, "0.1"], [200000, "0.2"], [None, "0.3"]]
    assert (r.pension_ee, r.maternity_er, r.cbhi, r.updated_by) == ("0.07", "0.003", "0.005", "Nezal Boss")
    assert db.scalar(select(AuditLog).where(AuditLog.action == "payroll_rates.save")).target == "2027-01-01"

    bad = [({"starts_on": "2027-01-15"}, "first day of a month"), ({"pension_ee": "120"}, "Pension, employee"),
           ({"limit_3": "500000"}, "last PAYE band"), ({"limit_1": "50000"}, "must go up"),
           ({"starts_on": "2027-01-01"}, "already start")]
    for change, message in bad:
        page = client.post("/admin/payroll-rates", data=rate_form(client, **change))
        assert page.status_code == 400 and message in page.text, change

    edited = client.post("/admin/payroll-rates", data=rate_form(client, rate_id=str(r.id), pension_ee="8"), follow_redirects=False)
    assert edited.status_code == 303
    db.expire_all()
    assert db.get(PayrollRateSet, r.id).pension_ee == "0.08"

    public = client.get("/api/payroll-rates").json()
    assert public["country"] == "RW" and public["sets"][0]["starts_on"] == "2027-01-01"
    assert public["sets"][0]["paye_bands"][-1] == [None, "0.3"]

    keep = client.post(f"/admin/payroll-rates/{r.id}/delete", data={"csrf": csrf_of(client, "/admin/payroll-rates")},
                       follow_redirects=False)
    assert keep.headers["location"].endswith("keep_one")


def test_only_super_admins_edit_payroll_rates(client, db):
    make_user(db)
    sign_in(client)
    enter_code(client)
    assert client.get("/admin/payroll-rates").status_code == 404


def test_demo_seed_is_repeatable(db):
    password, rows = demo.seed(db, "demo-password-123")
    again, _ = demo.seed(db, "demo-password-456")
    assert again == "demo-password-456"
    assert db.scalar(select(User).where(User.email == demo.SUPER_ADMIN[0])).is_platform_admin
    orgs = {o.slug: o for o in db.scalars(select(Organization))}
    assert len(orgs) == 10 and orgs["inzozi-restaurant"].id == demo.org_id("inzozi-restaurant")
    assert orgs["kigali-university"].business_type == "university"
    assert sorted(orgs["kigali-university"].current_applications()) == ["campus", "hr", "servicedesk"]
    assert sorted(orgs["simba-market"].current_applications()) == ["hr", "pos"]
    assert orgs["umuco-consulting"].current_applications() == ["hr"]
    assert "finance" in orgs["nezal"].current_applications() and orgs["kasha-pharmacy"].tin  # Nezal's own books; profiles shared
    assert [s.name for s in db.scalars(select(SalaryScale))] == [demo.DEMO_SCALE]  # once, however often it runs

    def member(role, slug):
        user = db.scalar(select(User).where(User.email == demo.email(role, slug)))
        return db.scalar(select(Membership).where(Membership.user_id == user.id))

    shop = member("shop-manager", "kasha-pharmacy")
    assert shop.allows("pos") and shop.allows("hr") and shop.app_role("pos") == "manager" and shop.app_role("hr") == "staff"
    registrar = member("registrar", "kigali-university")
    assert registrar.allows("campus") and registrar.app_role("campus") == "manager"
    lecturer = member("lecturer", "kigali-university")
    assert lecturer.allows("campus") and lecturer.app_role("campus") == "staff"
    student = member("student", "kigali-university")
    assert student.role == "student" and student.allows("campus") and not student.allows("hr")
    assert student.app_role("campus") == "student"
    assert all(m.role != "student" for m in orgs["kigali-university"].staff)
    hr = member("hr-manager", "simba-market")
    assert hr.allows("hr") and not hr.allows("pos") and hr.app_role("hr") == "manager"
    worker = member("employee", "simba-market")
    assert worker.allows("hr") and worker.app_role("hr") == "staff"
    admin = member("sysadmin", "inzozi-restaurant")
    assert admin.role == "admin" and admin.allows("pos") and admin.allows("hr")
    assert len(rows) == 1 + sum(len(p) for *_, p in demo.DEMO)


def us_form(client, **overrides):
    from app.routes.admin import percent
    from app.us_payroll import US_2026

    data = {"csrf": csrf_of(client, "/admin/payroll-rates-us"), "starts_on": "2026-01-01", "note": "Pub 15-T 2026",
            "ss_rate": "6.2", "ss_wage_base": "184,500", "medicare_rate": "1.45", "addl_medicare_rate": "0.9",
            "addl_medicare_threshold": "200000", "futa_rate": "0.6", "futa_wage_base": "7000",
            "line_1g_married": "12900", "line_1g_other": "8600"}
    for schedule, tables in US_2026["brackets"].items():
        for status, rows in tables.items():
            data[f"{schedule}_{status}"] = "\n".join(f"{over} {percent(rate)}" for over, rate in rows)
    data.update(overrides)
    return data


def test_super_admin_keeps_us_rules(client, db):
    from app.us_payroll import US_2026

    admin_signed_in(client, db)
    assert client.post("/admin/payroll-rates-us", data=us_form(client), follow_redirects=False).status_code == 303
    r = db.scalar(select(PayrollRateSet).where(PayrollRateSet.country == "US"))
    assert r.rules["ss_wage_base"] == 184500 and r.rules["line_1g"] == {"married": 12900, "other": 8600}
    assert r.rules["brackets"]["standard"]["single"][2] == [19900, "0.12"]
    assert r.rules["brackets"] == {s: {k: [[o, format((__import__("decimal").Decimal(x)).normalize(), "f")] for o, x in rows]
                                       for k, rows in t.items()} for s, t in US_2026["brackets"].items()}
    bad = client.post("/admin/payroll-rates-us", data=us_form(client, starts_on="2027-01-01", step2_head="100 10\n50 12"))
    assert bad.status_code == 400 and "starting at 0" in bad.text
    public = client.get("/api/payroll-rates", params={"country": "us"}).json()
    assert public["country"] == "US" and public["sets"][0]["rules"]["futa_wage_base"] == 7000
    assert client.get("/api/payroll-rates").json()["sets"] == []  # no Rwanda rates in this test database
    assert "United States" in client.get("/admin/payroll-rates-us").text


def scale_form(client, **overrides):
    data = {"csrf": csrf_of(client, "/admin/salary-scales"), "name": "Public service", "country": "RW",
            "levels": "1.I 100\n3.VI\t2096\n\n4.II, 2500", "is_active": "on", "note": ""}
    data.update(overrides)
    return data


def test_super_admin_keeps_salary_scales_and_hr_reads_them(client, db):
    admin_signed_in(client, db)
    saved = client.post("/admin/salary-scales", data=scale_form(client), follow_redirects=False)
    assert saved.status_code == 303
    scale = db.scalar(select(SalaryScale))
    assert scale.index_value is None and [(lv.level, lv.index) for lv in scale.levels] == [("1.I", 100), ("3.VI", 2096), ("4.II", 2500)]
    for change, message in [({"levels": "3.VI two"}, "Levels"), ({"levels": "1 10\n1 20"}, "Levels"),
                            ({"name": ""}, "name"), ({}, "already a scale")]:
        page = client.post("/admin/salary-scales", data=scale_form(client, **change))
        assert page.status_code == 400 and message in page.text, change
    edited = client.post("/admin/salary-scales", data=scale_form(client, scale_id=str(scale.id), index_value="750",
                                                                 levels="3.VI 2100\n5.I 3000"), follow_redirects=False)
    assert edited.status_code == 303  # an index value sent by an old form is ignored
    us = client.post("/admin/salary-scales", data=scale_form(client, name="GS", country="US", levels="GS-1 100"),
                     follow_redirects=False)
    assert us.status_code == 303
    public = client.get("/api/salary-scales?country=rw").json()
    assert public["scales"] == [{"id": str(scale.id), "country": "RW", "name": "Public service",
                                 "is_active": True, "levels": [{"level": "3.VI", "index": 2100}, {"level": "5.I", "index": 3000}]}]
    assert "index_value" not in client.get("/api/salary-scales?country=US").json()["scales"][0]
    page = client.get(f"/admin/salary-scales/{scale.id}").text
    assert "Public service" in page and "index value" not in page.lower()


def test_only_super_admins_edit_salary_scales(client, db):
    make_user(db)
    sign_in(client)
    enter_code(client)
    assert client.get("/admin/salary-scales").status_code == 404
