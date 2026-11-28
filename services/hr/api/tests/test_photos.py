"""Profile pictures: anyone their own, HR anybody's; shrunk to a small JPEG without location details."""

import io

from PIL import Image

from .conftest import client_for
from .test_hr import hire


def picture(fmt="PNG", size=(900, 600)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (20, 120, 80)).save(out, fmt)
    return out.getvalue()


def test_own_and_hr_photos(kasha):
    c = client_for(kasha)
    eric = hire(c, email="eric@kasha.rw")
    aline = hire(c, "Aline", "Uwase", email="aline@kasha.rw")
    me = client_for(kasha, role="member", email="eric@kasha.rw")

    put = me.put("/api/me/photo", content=picture(), headers={"Content-Type": "image/png"})
    assert put.status_code == 200 and put.json()["photo"].startswith(f"/api/employees/{eric['id']}/photo?v=")
    got = me.get(f"/api/employees/{eric['id']}/photo")
    assert got.headers["content-type"] == "image/jpeg"
    with Image.open(io.BytesIO(got.content)) as img:
        assert img.size == (320, 320) and not img.getexif()
    assert me.get("/api/me").json()["photo"] == put.json()["photo"]
    assert me.get("/api/me/photo").content == got.content  # shown in the other applications' header
    assert any(p["photo"] for p in me.get("/api/directory").json() if p["id"] == eric["id"])

    # Not someone else's, unless HR.
    assert me.put(f"/api/employees/{aline['id']}/photo", content=picture()).status_code == 403
    assert c.put(f"/api/employees/{aline['id']}/photo", content=picture("JPEG")).status_code == 200
    assert c.get(f"/api/employees/{aline['id']}").json()["photo"]

    assert me.put("/api/me/photo", content=b"%PDF-1.4 not a picture").json()["detail"]["code"] == "photo_type"
    assert me.delete("/api/me/photo").status_code == 204
    assert me.get("/api/me/photo").status_code == 404
    assert me.get(f"/api/employees/{eric['id']}/photo").status_code == 404
