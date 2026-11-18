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
