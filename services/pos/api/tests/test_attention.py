"""The POS bell: what needs someone now."""

from .conftest import client_for
from .test_sales import new_id, sell, till  # noqa: F401  (till is a fixture)


def test_the_bell_shows_what_needs_attention(kasha, till):
    c = till["c"]
    assert c.get("/api/attention").json() == {"items": [], "count": 0}
    c.patch(f"/api/products/{till['soda']}", json={"sku": "SODA", "name": "Soda 50 cl", "unit": "bottle", "price": 1000,
                                                    "reorder_level": 20, "category_id": till["drinks"]})
    sale = sell(till, (till["soda"], 5)).json()  # 24 - 5 = 19: below 20
    cashier = client_for(kasha, role="member")
    line = c.get(f"/api/sales/{sale['id']}/returnable").json()[0]["sale_line_id"]
    cn = cashier.post("/api/returns", json={"id": new_id(), "sale_id": sale["id"], "reason": "Flat",
                                            "lines": [{"sale_line_id": line, "quantity": 1}]}).json()
    got = c.get("/api/attention").json()
    kinds = {i["kind"]: i for i in got["items"]}
    assert kinds["refund_waiting"]["title"] == cn["number"] and kinds["stock_low"]["count"] == 1
    assert "Soda" in kinds["stock_low"]["detail"] and got["count"] >= 2
    assert cashier.get("/api/attention").json()["count"] == 0  # cashiers see their own news only
    c.post(f"/api/returns/{cn['id']}/approve", json={})
    news = cashier.get("/api/attention").json()["items"]
    assert [(i["kind"], i["title"]) for i in news] == [("refund_approved", cn["number"])]
    assert not any(i["kind"] == "refund_waiting" for i in c.get("/api/attention").json()["items"])
