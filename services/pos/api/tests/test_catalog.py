"""Branches, categories and products, kept apart per business."""

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from app.db import SessionLocal, tenant_session
from app.models import Product

from .conftest import client_for

TEA = {"sku": "TEA-500", "name": "Rwanda tea 500 g", "barcode": "6001234567890", "price": 2500, "unit": "pack"}


def test_products_and_categories(kasha):
    client = client_for(kasha)
    drinks = client.post("/api/categories", json={"name": "Drinks"})
    assert drinks.status_code == 201
    assert client.post("/api/categories", json={"name": "drinks"}).json()["detail"]["code"] == "name_taken"

    made = client.post("/api/products", json={**TEA, "category_id": drinks.json()["id"]})
    assert made.status_code == 201, made.text
    product = made.json()
    assert product["category"] == "Drinks" and product["vat_class"] == "B" and product["price"] == 2500

    again = client.post("/api/products", json={**TEA, "barcode": None})
    assert again.status_code == 409 and again.json()["detail"] == {"code": "sku_taken", "field": "sku"}
    clash = client.post("/api/products", json={**TEA, "sku": "TEA-250"})
    assert clash.json()["detail"]["code"] == "barcode_taken"

    assert [p["sku"] for p in client.get("/api/products", params={"q": "tea"}).json()] == ["TEA-500"]
    assert len(client.get("/api/products", params={"q": "6001234567890"}).json()) == 1

    # An update sends the whole product (the screen always does), category included.
    changed = client.patch(f"/api/products/{product['id']}",
                           json={**TEA, "category_id": drinks.json()["id"], "price": 2700, "is_active": False})
    assert changed.json()["price"] == 2700 and changed.json()["is_active"] is False
    assert client.get("/api/products", params={"active": True}).json() == []

    assert client.delete(f"/api/categories/{drinks.json()['id']}").json()["detail"]["code"] == "category_in_use"
    assert client.get("/api/categories").json()[0]["products"] == 1


def test_bad_input_is_refused(kasha):
    client = client_for(kasha)
    assert client.post("/api/products", json={**TEA, "price": -1}).status_code == 422
    assert client.post("/api/products", json={**TEA, "vat_class": "Z"}).status_code == 422
    assert client.post("/api/products", json={**TEA, "sku": "   "}).status_code == 422


def test_staff_can_look_but_not_change(kasha):
    client_for(kasha)  # the business exists
    staff = client_for(kasha, role="member")
    assert staff.get("/api/products").status_code == 200
    assert staff.post("/api/products", json=TEA).json()["detail"]["code"] == "managers_only"


def test_changes_need_the_csrf_header(kasha):
    client = client_for(kasha)
    del client.headers["X-CSRF-Token"]
    assert client.post("/api/categories", json={"name": "Food"}).status_code == 403


def test_one_business_never_sees_another(kasha, simba):
    a, b = client_for(kasha), client_for(simba)
    theirs = b.post("/api/products", json=TEA).json()
    b_category = b.post("/api/categories", json={"name": "Drinks"}).json()

    # Same SKU and barcode are fine in another business.
    assert a.post("/api/products", json=TEA).status_code == 201
    assert len(a.get("/api/products").json()) == 1
    assert a.get(f"/api/products/{theirs['id']}").status_code == 404
    assert a.patch(f"/api/products/{theirs['id']}", json=TEA).status_code == 404
    assert a.post("/api/products", json={**TEA, "sku": "X", "barcode": None,
                                         "category_id": b_category["id"]}).status_code == 404
    assert a.delete(f"/api/categories/{b_category['id']}").status_code == 404
    assert [c["name"] for c in a.get("/api/categories").json()] == []


def test_the_database_itself_keeps_businesses_apart(kasha, simba):
    client_for(kasha).post("/api/products", json=TEA)
    client_for(simba).post("/api/products", json={**TEA, "sku": "SIMBA-1"})

    # Even a query with no business filter only sees the current business.
    with tenant_session(kasha.id) as db:
        assert [p.sku for p in db.scalars(select(Product))] == ["TEA-500"]
    # No business chosen: nothing at all.
    with SessionLocal() as db:
        assert db.scalars(select(Product)).all() == []
    # Writing a row for another business is refused by PostgreSQL.
    with tenant_session(kasha.id) as db:
        db.add(Product(org_id=simba.id, sku="SNEAKY", name="Sneaky", price=1))
        with pytest.raises(DBAPIError):
            db.commit()


def test_prices_with_or_without_vat(kasha):
    client = client_for(kasha)
    inside = client.post("/api/products", json={**TEA, "price": 300}).json()
    assert inside["prices"] == {"gross": 300, "vat": 46, "net": 254}  # 300 x 18 / 118 = 45.76
    on_top = client.post("/api/products", json={**TEA, "sku": "B2B", "barcode": None, "price": 1000,
                                                 "price_includes_vat": False}).json()
    assert on_top["prices"] == {"gross": 1180, "vat": 180, "net": 1000}
    exempt = client.post("/api/products", json={**TEA, "sku": "MILK", "barcode": None, "price": 800,
                                                "vat_class": "A"}).json()
    assert exempt["prices"] == {"gross": 800, "vat": 0, "net": 800}


def test_category_defaults_and_prescriptions(kasha):
    client = client_for(kasha)
    abx = client.post("/api/categories", json={"name": "Antibiotics", "vat_class": "A"}).json()
    assert abx["vat_class"] == "A" and abx["needs_prescription"] is False
    amox = client.post("/api/products", json={**TEA, "sku": "AMOX", "barcode": None, "name": "Amoxicillin",
                                              "category_id": abx["id"], "vat_class": "A"}).json()
    other = client.post("/api/products", json={**TEA, "sku": "PARA", "barcode": None, "name": "Paracetamol"}).json()

    # Without "apply", existing products keep their own settings.
    kept = client.patch(f"/api/categories/{abx['id']}", json={"name": "Antibiotics", "needs_prescription": True})
    assert kept.json()["products_changed"] == 0
    assert client.get(f"/api/products/{amox['id']}").json()["needs_prescription"] is False

    pushed = client.patch(f"/api/categories/{abx['id']}", json={"name": "Antibiotics", "vat_class": "A",
                                                                  "needs_prescription": True, "apply_to_products": True})
    assert pushed.json()["products_changed"] == 1 and pushed.json()["needs_prescription"] is True
    assert client.get(f"/api/products/{amox['id']}").json()["needs_prescription"] is True
    assert client.get(f"/api/products/{other['id']}").json()["needs_prescription"] is False  # not in the category

    # One product can still be set differently.
    single = client.patch(f"/api/products/{amox['id']}", json={**TEA, "sku": "AMOX", "barcode": None,
                                                                "name": "Amoxicillin", "category_id": abx["id"],
                                                                "vat_class": "A", "needs_prescription": False})
    assert single.json()["needs_prescription"] is False
    assert client.post("/api/categories", json={"name": "Bad", "vat_class": "Z"}).status_code == 422
