"""Training certificates: PDF for the person and HR, and a public check with the code."""

from fastapi.testclient import TestClient

from app.main import app
from app.routes.certificates import code_for

from .conftest import client_for
from .test_hr import hire


def test_certificate_and_public_check(kasha, simba):
    c = client_for(kasha)
    hire(c, email="eric@kasha.rw")
    course = c.post("/api/courses", json={"name": "Fire safety", "audience": "everyone", "valid_months": 24}).json()
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    row = me.get("/api/me/training").json()[0]
    done = me.post(f"/api/me/training/{row['id']}/done").json()
    cert = done["certificate_id"]
    assert cert and c.get(f"/api/courses/{course['id']}").json()["enrollments"][0]["certificate_id"] == cert
    pdf = me.get(f"/api/trainings/{cert}/certificate.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and pdf.headers["content-type"] == "application/pdf"
    assert client_for(kasha, role="member", email="other@kasha.rw").get(f"/api/trainings/{cert}/certificate.pdf").status_code == 404

    public = TestClient(app, base_url=f"http://hr.{kasha.slug}.localhost")
    ok = public.get(f"/api/public/certificates/{cert}/{code_for(cert)}").json()
    assert (ok["employee"], ok["course"], ok["valid"]) == ("Eric Mugisha", "Fire safety", True)
    assert public.get(f"/api/public/certificates/{cert}/WRONGCODE000").status_code == 404
    elsewhere = TestClient(app, base_url=f"http://hr.{simba.slug}.localhost")
    assert elsewhere.get(f"/api/public/certificates/{cert}/{code_for(cert)}").status_code == 404
