"""Suppliers, purchase orders, and receiving goods against them into stock."""

import uuid

import pytest

from .conftest import client_for


def new_id() -> str:
    return str(uuid.uuid4())


@pytest.fixture
def shop(kasha):
    c = client_for(kasha)
    branch = c.get("/api/branches").json()[0]["id"]
    supplier = c.post("/api/suppliers", json={"name": "Sulfo Rwanda", "phone": "0788000000",
                                               "email": "Orders@Sulfo.rw", "tin": "100200300"}).json()
    sugar = c.post("/api/products", json={"sku": "SUG", "name": "Sugar 1 kg", "unit": "pack"}).json()["id"]
    amox = c.post("/api/products", json={"sku": "AMOX", "name": "Amoxicillin", "unit": "box",
                                         "tracks_lots": True}).json()["id"]
    return {"c": c, "branch": branch, "supplier": supplier, "sugar": sugar, "amox": amox}


def order_body(shop, **extra):
    return {"supplier_id": shop["supplier"]["id"], "branch_id": shop["branch"], "expected_on": "2026-12-01",
            "lines": [{"product_id": shop["sugar"], "quantity": 50, "unit_cost": 1100},
                      {"product_id": shop["amox"], "quantity": 20, "unit_cost": 2500}], **extra}


def stock_of(c, branch, product):
    return next(r for r in c.get("/api/stock", params={"branch_id": branch}).json() if r["product_id"] == product)


def test_suppliers(shop):
    c = shop["c"]
    assert shop["supplier"]["email"] == "orders@sulfo.rw"
    assert c.post("/api/suppliers", json={"name": "sulfo rwanda"}).json()["detail"]["code"] == "name_taken"
    assert c.post("/api/suppliers", json={"name": "X", "email": "not-an-email"}).status_code == 422
    changed = c.patch(f"/api/suppliers/{shop['supplier']['id']}", json={"name": "Sulfo Rwanda Ltd", "is_active": False})
    assert changed.json()["name"] == "Sulfo Rwanda Ltd" and changed.json()["is_active"] is False
    # An inactive supplier gets no new orders.
    assert c.post("/api/purchases", json=order_body(shop)).json()["detail"]["code"] == "supplier_inactive"


def test_a_purchase_order_from_draft_to_received(shop):
    c = shop["c"]
    made = c.post("/api/purchases", json=order_body(shop))
    assert made.status_code == 201, made.text
    po = made.json()
    assert po["number"] == "PO-00001" and po["status"] == "draft" and po["total"] == 50 * 1100 + 20 * 2500
    assert c.post("/api/purchases", json=order_body(shop)).json()["number"] == "PO-00002"

    # Drafts can be changed; nothing can be received yet.
    edited = c.put(f"/api/purchases/{po['id']}", json={**order_body(shop), "lines": [
        {"product_id": shop["sugar"], "quantity": 40, "unit_cost": 1000},
        {"product_id": shop["amox"], "quantity": 20, "unit_cost": 2500}]})
    assert edited.json()["total"] == 40 * 1000 + 20 * 2500
    lines = {l["product_id"]: l["id"] for l in edited.json()["lines"]}
    early = c.post(f"/api/purchases/{po['id']}/receive", json={"id": new_id(), "lines": [
        {"line_id": lines[shop["sugar"]], "quantity": 1}]})
    assert early.json()["detail"]["code"] == "not_ordered"

    assert c.post(f"/api/purchases/{po['id']}/order").json()["status"] == "ordered"
    assert c.put(f"/api/purchases/{po['id']}", json=order_body(shop)).json()["detail"]["code"] == "not_a_draft"

    # First delivery: part of the sugar and a batch of amoxicillin.
    first = c.post(f"/api/purchases/{po['id']}/receive", json={"id": new_id(), "lines": [
        {"line_id": lines[shop["sugar"]], "quantity": 30},
        {"line_id": lines[shop["amox"]], "quantity": 20, "lot_code": "AX-77", "expires_on": "2028-03-31"}]})
    assert first.status_code == 201, first.text
    assert first.json()["order"]["status"] == "partly_received"
    assert stock_of(c, shop["branch"], shop["sugar"])["quantity"] == "30"
    assert stock_of(c, shop["branch"], shop["amox"])["batches"][0]["code"] == "AX-77"

    # More than ordered is refused; the rest completes the order.
    too_many = c.post(f"/api/purchases/{po['id']}/receive", json={"id": new_id(), "lines": [
        {"line_id": lines[shop["sugar"]], "quantity": 11}]})
    assert too_many.json()["detail"]["code"] == "more_than_ordered"
    rest = c.post(f"/api/purchases/{po['id']}/receive", json={"id": new_id(), "lines": [
        {"line_id": lines[shop["sugar"]], "quantity": 10}]})
    assert rest.json()["order"]["status"] == "received"
    assert stock_of(c, shop["branch"], shop["sugar"])["quantity"] == "40"

    detail = c.get(f"/api/purchases/{po['id']}").json()
    assert len(detail["receipts"]) == 2 and detail["received_quantity"] == "60"
    assert c.post(f"/api/purchases/{po['id']}/cancel").json()["detail"]["code"] == "cannot_cancel"
    assert [o["number"] for o in c.get("/api/purchases", params={"status": "open"}).json()] == ["PO-00002"]


def test_receiving_needs_batches_and_counts_once(shop):
    c = shop["c"]
    po = c.post("/api/purchases", json=order_body(shop)).json()
    c.post(f"/api/purchases/{po['id']}/order")
    amox_line = next(l["id"] for l in po["lines"] if l["product_id"] == shop["amox"])
    no_batch = c.post(f"/api/purchases/{po['id']}/receive", json={"id": new_id(), "lines": [
        {"line_id": amox_line, "quantity": 5}]})
    assert no_batch.json()["detail"] == {"code": "lot_required", "field": "lines.0.lot_code"}

    body = {"id": new_id(), "lines": [{"line_id": amox_line, "quantity": 5, "lot_code": "B1", "expires_on": "2028-01-31"}]}
    assert c.post(f"/api/purchases/{po['id']}/receive", json=body).status_code == 201
    assert c.post(f"/api/purchases/{po['id']}/receive", json=body).status_code == 200  # same delivery sent twice
    assert stock_of(c, shop["branch"], shop["amox"])["quantity"] == "5"
    detail = c.get(f"/api/purchases/{po['id']}").json()
    assert next(l for l in detail["lines"] if l["id"] == amox_line)["received"] == "5"


def test_cancel_before_receiving(shop):
    c = shop["c"]
    po = c.post("/api/purchases", json=order_body(shop)).json()
    assert c.post(f"/api/purchases/{po['id']}/cancel").json()["status"] == "cancelled"
    assert c.post(f"/api/purchases/{po['id']}/order").json()["detail"]["code"] == "not_a_draft"


def test_other_businesses_and_staff(kasha, simba, shop):
    po = shop["c"].post("/api/purchases", json=order_body(shop)).json()
    other = client_for(simba)
    assert other.get(f"/api/purchases/{po['id']}").status_code == 404
    assert other.get("/api/suppliers").json() == []
    assert other.post("/api/purchases", json={**order_body(shop), "branch_id": other.get("/api/branches").json()[0]["id"]}
                      ).status_code == 404  # Kasha's supplier is unknown to Simba
    staff = client_for(kasha, role="member")
    # Purchase orders carry what the shop pays suppliers: managers only.
    assert staff.get(f"/api/purchases/{po['id']}").json()["detail"]["code"] == "managers_only"
    assert staff.get("/api/purchases").json()["detail"]["code"] == "managers_only"
    assert staff.post(f"/api/purchases/{po['id']}/order").json()["detail"]["code"] == "managers_only"
