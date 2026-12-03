"""Stock: receiving, batches and expiry, earliest expiry first, transfers, counts, and the add-only history."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import tenant_session

from .conftest import client_for


def new_id() -> str:
    return str(uuid.uuid4())


@pytest.fixture
def shop(kasha):
    client = client_for(kasha)
    main = client.get("/api/branches").json()[0]["id"]
    town = client.post("/api/branches", json={"name": "Town"}).json()["id"]
    sugar = client.post("/api/products", json={"sku": "SUG-1", "name": "Sugar 1 kg", "unit": "pack", "price": 1500}).json()["id"]
    rice = client.post("/api/products", json={"sku": "RICE", "name": "Rice", "unit": "kg", "price": 1200}).json()["id"]
    amox = client.post("/api/products", json={"sku": "AMOX", "name": "Amoxicillin 500 mg", "unit": "box",
                                              "price": 3000, "tracks_lots": True}).json()["id"]
    return {"client": client, "main": main, "town": town, "sugar": sugar, "rice": rice, "amox": amox}


def on_hand(client, branch, product_id):
    row = next(r for r in client.get("/api/stock", params={"branch_id": branch}).json() if r["product_id"] == product_id)
    return row


def test_receive_and_on_hand(shop):
    c = shop["client"]
    done = c.post("/api/stock/receive", json={"id": new_id(), "branch_id": shop["main"], "lines": [
        {"product_id": shop["sugar"], "quantity": 24},
        {"product_id": shop["rice"], "quantity": "12.5"},
    ]})
    assert done.status_code == 201, done.text
    assert [line["quantity"] for line in done.json()["lines"]] == ["24", "12.5"]
    assert on_hand(c, shop["main"], shop["sugar"])["quantity"] == "24"
    assert on_hand(c, shop["main"], shop["rice"])["quantity"] == "12.5"
    assert on_hand(c, shop["town"], shop["sugar"])["quantity"] == "0"


def test_the_same_action_sent_twice_counts_once(shop):
    c, op = shop["client"], new_id()
    body = {"id": op, "branch_id": shop["main"], "lines": [{"product_id": shop["sugar"], "quantity": 10}]}
    assert c.post("/api/stock/receive", json=body).status_code == 201
    again = c.post("/api/stock/receive", json=body)
    assert again.status_code == 200 and again.json()["id"] == op
    assert on_hand(c, shop["main"], shop["sugar"])["quantity"] == "10"


def test_whole_units_and_batches_are_checked(shop):
    c = shop["client"]
    half = c.post("/api/stock/receive", json={"id": new_id(), "branch_id": shop["main"],
                                               "lines": [{"product_id": shop["sugar"], "quantity": "1.5"}]})
    assert half.json()["detail"] == {"code": "whole_numbers_only", "field": "lines.0.quantity"}
    no_batch = c.post("/api/stock/receive", json={"id": new_id(), "branch_id": shop["main"],
                                                   "lines": [{"product_id": shop["amox"], "quantity": 5}]})
    assert no_batch.json()["detail"] == {"code": "lot_required", "field": "lines.0.lot_code"}


def test_earliest_expiry_goes_first(shop):
    c = shop["client"]
    c.post("/api/stock/receive", json={"id": new_id(), "branch_id": shop["main"], "lines": [
        {"product_id": shop["amox"], "quantity": 10, "lot_code": "LATE", "expires_on": "2028-06-30"},
        {"product_id": shop["amox"], "quantity": 4, "lot_code": "SOON", "expires_on": "2027-01-31"},
    ]})
    row = on_hand(c, shop["main"], shop["amox"])
    assert row["quantity"] == "14" and [b["code"] for b in row["batches"]] == ["SOON", "LATE"]
    assert row["next_expiry"] == "2027-01-31"

    # Moving 6 to Town takes all 4 of SOON, then 2 of LATE.
    moved = c.post("/api/stock/transfer", json={"id": new_id(), "from_branch_id": shop["main"],
                                                 "to_branch_id": shop["town"],
                                                 "lines": [{"product_id": shop["amox"], "quantity": 6}]})
    assert moved.status_code == 201, moved.text
    outs = [(l["lot"], l["quantity"]) for l in moved.json()["lines"] if l["kind"] == "transfer_out"]
    assert outs == [("SOON", "-4"), ("LATE", "-2")]
    assert [b["quantity"] for b in on_hand(c, shop["main"], shop["amox"])["batches"]] == ["8"]
    assert on_hand(c, shop["town"], shop["amox"])["quantity"] == "6"


def test_stock_never_goes_below_zero(shop):
    c = shop["client"]
    c.post("/api/stock/receive", json={"id": new_id(), "branch_id": shop["main"],
                                        "lines": [{"product_id": shop["sugar"], "quantity": 3}]})
    too_many = c.post("/api/stock/transfer", json={"id": new_id(), "from_branch_id": shop["main"],
                                                    "to_branch_id": shop["town"],
                                                    "lines": [{"product_id": shop["sugar"], "quantity": 2},
                                                              {"product_id": shop["sugar"], "quantity": 2}]})
    assert too_many.status_code == 409 and too_many.json()["detail"]["code"] == "not_enough_stock"
    assert on_hand(c, shop["main"], shop["sugar"])["quantity"] == "3"  # nothing half-done

    lost = c.post("/api/stock/adjust", json={"id": new_id(), "branch_id": shop["main"], "product_id": shop["sugar"],
                                              "quantity": -5, "reason": "lost"})
    assert lost.json()["detail"]["code"] == "not_enough_stock"


def test_adjust_and_count(shop):
    c = shop["client"]
    c.post("/api/stock/receive", json={"id": new_id(), "branch_id": shop["main"],
                                        "lines": [{"product_id": shop["sugar"], "quantity": 20}]})
    damaged = c.post("/api/stock/adjust", json={"id": new_id(), "branch_id": shop["main"],
                                                 "product_id": shop["sugar"], "quantity": -2, "reason": "damaged"})
    assert damaged.status_code == 201 and damaged.json()["lines"][0]["quantity"] == "-2"

    counted = c.post("/api/stock/count", json={"id": new_id(), "branch_id": shop["main"],
                                                "product_id": shop["sugar"], "counted": 15})
    assert counted.status_code == 201
    assert counted.json()["expected"] == "18" and counted.json()["lines"][0]["quantity"] == "-3"
    assert on_hand(c, shop["main"], shop["sugar"])["quantity"] == "15"

    history = c.get("/api/stock/history", params={"product_id": shop["sugar"]}).json()
    assert [h["kind"] for h in history] == ["count", "adjust", "receive"]
    assert history[1]["reason"] == "damaged" and history[0]["user_name"] == "Aline Uwase"


def test_staff_can_look_but_not_move_stock(kasha, shop):
    staff = client_for(kasha, role="member")
    assert staff.get("/api/stock").status_code == 200
    move = staff.post("/api/stock/receive", json={"id": new_id(), "branch_id": shop["main"],
                                                   "lines": [{"product_id": shop["sugar"], "quantity": 1}]})
    assert move.json()["detail"]["code"] == "managers_only"


def test_other_businesses_branches_and_products_are_refused(simba, shop):
    other = client_for(simba)
    their_branch = other.get("/api/branches").json()[0]["id"]
    c = shop["client"]
    assert c.post("/api/stock/receive", json={"id": new_id(), "branch_id": their_branch,
                                               "lines": [{"product_id": shop["sugar"], "quantity": 1}]}).status_code == 404
    assert other.post("/api/stock/receive", json={"id": new_id(), "branch_id": their_branch,
                                                   "lines": [{"product_id": shop["sugar"], "quantity": 1}]}).status_code == 404
    assert other.get("/api/stock/history").json() == []


def test_the_history_cannot_be_changed(kasha, shop):
    c = shop["client"]
    c.post("/api/stock/receive", json={"id": new_id(), "branch_id": shop["main"],
                                        "lines": [{"product_id": shop["sugar"], "quantity": 5}]})
    for statement in ("UPDATE stock_movements SET quantity = 500", "DELETE FROM stock_movements"):
        with tenant_session(kasha.id) as db:
            with pytest.raises(DBAPIError):
                db.execute(text(statement))
    assert on_hand(c, shop["main"], shop["sugar"])["quantity"] == "5"


def test_a_count_made_offline_compares_with_the_shelf_at_that_time(shop):
    """Counted on a device without internet, sent later: stock received after the count is not mistaken for a
    difference, a matching count records nothing, and a count older than 3 days is refused."""
    import time
    from datetime import datetime, timedelta, timezone

    c = shop["client"]
    c.post("/api/stock/receive", json={"id": new_id(), "branch_id": shop["main"],
                                        "lines": [{"product_id": shop["sugar"], "quantity": 10}]})
    time.sleep(0.05)
    counted_at = datetime.now(timezone.utc).isoformat()
    time.sleep(0.05)
    # After the count (still offline at the shop), 6 more arrive and are recorded first.
    c.post("/api/stock/receive", json={"id": new_id(), "branch_id": shop["main"],
                                        "lines": [{"product_id": shop["sugar"], "quantity": 6}]})
    body = {"id": new_id(), "branch_id": shop["main"], "product_id": shop["sugar"], "counted": 9, "counted_at": counted_at}
    late = c.post("/api/stock/count", json=body)
    assert late.status_code == 201, late.text
    assert late.json()["expected"] == "10" and late.json()["lines"][0]["quantity"] == "-1"
    assert on_hand(c, shop["main"], shop["sugar"])["quantity"] == "15"
    assert c.post("/api/stock/count", json=body).json()["id"] == late.json()["id"]  # sent twice: once

    same = c.post("/api/stock/count", json={**body, "id": new_id(), "counted": 15,
                                            "counted_at": datetime.now(timezone.utc).isoformat()})
    assert same.status_code == 201 and same.json()["unchanged"] is True
    old = c.post("/api/stock/count", json={**body, "id": new_id(), "counted_at": (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()})
    assert old.json()["detail"]["code"] == "count_too_old"
