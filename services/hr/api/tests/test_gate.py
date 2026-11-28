"""Clocking in at the gate: a changing QR code, the phone's location, and the attendance it makes."""

import time
from unittest import mock

from app.routes import gate

from .conftest import client_for
from .test_hiring import public
from .test_hr import hire

OFFICE = {"latitude": -1.9441, "longitude": 30.0619}  # Kigali
NEAR = {"latitude": -1.9446, "longitude": 30.0622, "accuracy": 20}  # about 65 m away
FAR = {"latitude": -1.9541, "longitude": 30.0619, "accuracy": 20}  # about 1.1 km away


def test_clock_in_and_out_at_the_gate(kasha, simba):
    c = client_for(kasha)
    hire(c, email="eric@kasha.rw")
    site = c.post("/api/sites", json={"name": "Kigali office", **OFFICE, "radius_m": 100}).json()
    assert site["gate_url"].startswith("/gate/")
    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    assert staff.post("/api/sites", json={"name": "X", **OFFICE}).status_code == 403
    assert c.post("/api/sites", json={"name": "X", **OFFICE, "radius_m": 5}).status_code == 422

    # The gate screen: no sign-in, the private link only, on the company's own address.
    token = site["gate_url"].split("/")[-1]
    screen = public().get(f"/api/public/gate/{token}").json()
    assert screen["site"] == "Kigali office" and screen["company"] == "Kasha Rwanda"
    assert public("simba").get(f"/api/public/gate/{token}").status_code == 404
    assert public().get("/api/public/gate/not-the-right-link-at-all-xx").status_code == 404
    qr = public().get(f"/api/public/gate/{token}/qr.svg")
    assert qr.status_code == 200 and qr.headers["content-type"].startswith("image/svg") and b"<svg" in qr.content
    code = screen["code"]

    # Refused: too far, no location, unsure location, a forged or an old code.
    assert staff.post("/api/clock", json={"code": code, **FAR}).json()["detail"]["code"] == "too_far_from_site"
    assert staff.post("/api/clock", json={"code": code}).json()["detail"]["code"] == "location_needed"
    assert staff.post("/api/clock", json={"code": code, **NEAR, "accuracy": 900}).json()["detail"]["code"] == "location_unsure"
    forged = code[:-4] + ("0000" if not code.endswith("0000") else "1111")
    assert staff.post("/api/clock", json={"code": forged, **NEAR}).json()["detail"]["code"] == "gate_code_old"
    with mock.patch.object(gate.clock, "time", return_value=time.time() + 120):
        assert staff.post("/api/clock", json={"code": code, **NEAR}).json()["detail"]["code"] == "gate_code_old"

    # The working day starts at midnight with no grace in this test: any arrival is late.
    assert c.get("/api/attendance-rules").json() == {"work_starts": "08:00", "late_after_minutes": 15}
    assert staff.put("/api/attendance-rules", json={"work_starts": "00:00", "late_after_minutes": 0}).status_code == 403
    c.put("/api/attendance-rules", json={"work_starts": "00:00", "late_after_minutes": 0})
    # Accepted: the arrival, then (later) the leaving time.
    first = staff.post("/api/clock", json={"code": code, **NEAR})
    assert first.status_code == 200, first.text
    assert first.json()["direction"] == "in" and first.json()["site"] == "Kigali office"
    assert first.json()["status"] == "late" or first.json()["time"] == "00:00"
    assert staff.post("/api/clock", json={"code": code, **NEAR}).json()["repeated"] is True  # same scan twice
    with mock.patch.object(gate, "AGAIN_AFTER", gate.timedelta(seconds=0)):
        out = staff.post("/api/clock", json={"code": public().get(f"/api/public/gate/{token}").json()["code"], **NEAR}).json()
    assert out["direction"] == "out" and out["check_in"] == first.json()["time"]
    sheet = c.get("/api/attendance").json()
    row = next(r for r in sheet["rows"] if r["name"].startswith("Eric"))
    assert row["status"] == first.json()["status"] and row["check_in"] == first.json()["time"]
    scans = c.get(f"/api/sites/{site['id']}/scans").json()
    assert [s["accepted"] for s in scans].count(False) == 5 and [s["accepted"] for s in scans].count(True) == 2

    # A new link: the old screen stops working.
    c.post(f"/api/sites/{site['id']}/new-link")
    assert public().get(f"/api/public/gate/{token}").status_code == 404
    # Someone who is not an employee cannot clock in.
    assert client_for(kasha, role="member", email="visitor@kasha.rw").post(
        "/api/clock", json={"code": code, **NEAR}).json()["detail"]["code"] == "not_an_employee"


def test_distance():
    assert 60 < gate.distance_m(OFFICE["latitude"], OFFICE["longitude"], NEAR["latitude"], NEAR["longitude"]) < 70
    assert 1_000 < gate.distance_m(OFFICE["latitude"], OFFICE["longitude"], FAR["latitude"], FAR["longitude"]) < 1_200


def test_late_rule():
    from datetime import time

    class B:
        work_starts, late_after_minutes = time(8, 0), 15

    assert gate.arrival_status(B, time(8, 15)) == "present"
    assert gate.arrival_status(B, time(8, 16)) == "late"
    assert gate.arrival_status(B, time(7, 30)) == "present"
