"""Business-type modules: pharmacy insurance and claims, restaurant bills and kitchen, scale barcodes."""

from .conftest import client_for
from .test_sales import basket, new_id, on_hand, sell, till  # noqa: F401  (till is a fixture)

SETTINGS = {"vat_registered": True, "insurance_enabled": True, "restaurant_enabled": True, "scale_enabled": True,
            "scale_prefix": "2", "scale_mode": "weight"}


def ean13(first12: str) -> str:
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(first12))
    return first12 + str((10 - total % 10) % 10)


# ---------- pharmacy insurance ----------

def test_insurer_and_patient_share_and_claims(till):
    c, amox, soda = till["c"], till["amox"], till["soda"]
    assert c.put("/api/business", json=SETTINGS).status_code == 200
    assert c.get("/api/me").json()["business"]["modules"] == {"insurance": True, "restaurant": True, "scale": True}
    rssb = c.post("/api/insurers", json={"name": "RSSB", "coverage": 85}).json()
    c.put(f"/api/insurers/{rssb['id']}/products/{soda}", json={"coverage": 0})  # not covered

    rx = {"prescription_number": "RX-9", "prescriber": "Dr Mugisha"}
    q = c.post("/api/sales/quote", json=basket(till, (amox, 1), (soda, 1), insurer_id=rssb["id"])).json()
    assert (q["total"], q["insurer_share"], q["patient_share"]) == (4000, 2550, 1450)
    assert [l["coverage"] for l in q["lines"]] == [85, 0]

    no_member = sell(till, (amox, 1, rx), insurer_id=rssb["id"], payments=[{"method": "cash", "amount": 450}])
    assert no_member.json()["detail"]["code"] == "member_number_required"
    short = sell(till, (amox, 1, rx), (soda, 1), insurer_id=rssb["id"], member_number="RSSB-123",
                 payments=[{"method": "cash", "amount": 1000}])
    assert short.json()["detail"]["code"] == "not_enough_paid"
    sale = sell(till, (amox, 1, rx), (soda, 1), insurer_id=rssb["id"], member_number="RSSB-123",
                member_name="Jean Bosco", payments=[{"method": "cash", "amount": 1450}])
    assert sale.status_code == 201, sale.text
    s = sale.json()
    assert (s["insurer"], s["insurer_share"], s["patient_share"], s["change"]) == ("RSSB", 2550, 1450, 0)
    assert sorted((p["method"], p["amount"]) for p in s["payments"]) == [("cash", 1450), ("insurance", 2550)]
    shift = c.get("/api/shifts/current", params={"branch_id": till["branch"]}).json()
    assert shift["expected_cash"] == 10000 + 1450

    # The insurer's agreed price replaces the shop's price for its patients.
    c.put(f"/api/insurers/{rssb['id']}/products/{amox}", json={"tariff": 2800})
    assert c.post("/api/sales/quote", json=basket(till, (amox, 1), insurer_id=rssb["id"])).json()["insurer_share"] == 2380

    returned = c.post("/api/returns", json={"id": new_id(), "sale_id": s["id"], "reason": "x", "lines": [
        {"sale_line_id": c.get(f"/api/sales/{s['id']}/returnable").json()[0]["sale_line_id"], "quantity": 1}]})
    assert returned.json()["detail"]["code"] == "insured_sale"

    unclaimed = c.get("/api/insurance/unclaimed", params={"insurer_id": rssb["id"]}).json()
    assert unclaimed["total"] == 2550 and unclaimed["sales"][0]["member_number"] == "RSSB-123"
    claim = c.post("/api/insurance/claims", json={"insurer_id": rssb["id"], "from": unclaimed["from"],
                                                  "to": str(unclaimed["to"])})
    assert claim.status_code == 201, claim.text
    assert (claim.json()["number"], claim.json()["total"], claim.json()["status"]) == ("CL-00001", 2550, "draft")
    again = c.post("/api/insurance/claims", json={"insurer_id": rssb["id"], "from": unclaimed["from"], "to": str(unclaimed["to"])})
    assert again.json()["detail"]["code"] == "nothing_to_claim"
    csv = c.get(f"/api/insurance/claims/{claim.json()['id']}", params={"format": "csv"})
    assert "RSSB-123" in csv.text and "Amoxicillin" in csv.text and "Soda" not in csv.text
    assert c.post(f"/api/insurance/claims/{claim.json()['id']}/send").json()["status"] == "sent"
    paid = c.post(f"/api/insurance/claims/{claim.json()['id']}/paid", json={"amount": 2000, "reference": "TRF-77"}).json()
    assert (paid["status"], paid["rejected"]) == ("paid", 550)

    listed = c.post("/api/insurers", json={"name": "MMI", "coverage": 90, "listed_only": True}).json()
    q = c.post("/api/sales/quote", json=basket(till, (amox, 1), insurer_id=listed["id"])).json()
    assert q["insurer_share"] == 0  # amoxicillin is not on MMI's list
    c.put(f"/api/insurers/{listed['id']}/products/{amox}", json={})
    assert c.post("/api/sales/quote", json=basket(till, (amox, 1), insurer_id=listed["id"])).json()["insurer_share"] == 2700


# ---------- restaurant ----------

def test_tables_bills_kitchen_recipes_and_split_bills(till, kasha):
    c, soda, branch = till["c"], till["soda"], till["branch"]
    beef = c.post("/api/products", json={"sku": "BEEF", "name": "Beef", "unit": "kg", "price": 0}).json()["id"]
    brochette = c.post("/api/products", json={"sku": "BRO", "name": "Brochette", "unit": "piece", "price": 2500,
                                              "kitchen": True}).json()
    assert brochette["kitchen"] is True
    c.post("/api/stock/receive", json={"id": new_id(), "branch_id": branch, "lines": [{"product_id": beef, "quantity": 1}]})
    recipe = c.put(f"/api/products/{brochette['id']}/recipe", json={"lines": [{"ingredient_id": beef, "quantity": 0.2}]})
    assert recipe.json() == [{"ingredient_id": beef, "name": "Beef", "unit": "kg", "quantity": "0.2"}]

    t1 = c.post("/api/tables", json={"branch_id": branch, "name": "T1", "seats": 4}).json()
    bill = c.post("/api/bills", json={"branch_id": branch, "table_id": t1["id"], "guests": 2}).json()
    assert c.post("/api/bills", json={"branch_id": branch, "table_id": t1["id"]}).json()["detail"]["code"] == "table_busy"
    bill = c.post(f"/api/bills/{bill['id']}/items", json={"items": [
        {"product_id": brochette["id"], "quantity": 2, "note": "well done"}, {"product_id": soda, "quantity": 2}]}).json()
    assert bill["due"] == 7000 and [i["status"] for i in bill["items"]] == ["new", "new"]
    sent = c.post(f"/api/bills/{bill['id']}/send").json()
    assert sent["ticket"] == 1 and all(i["status"] == "sent" for i in sent["items"])
    tickets = c.get("/api/kitchen", params={"branch_id": branch}).json()
    assert [(i["name"], i["quantity"], i["note"]) for i in tickets[0]["items"]] == [("Brochette", "2", "well done")]
    assert tickets[0]["table"] == "T1"
    assert c.post(f"/api/kitchen/{tickets[0]['id']}/ready").json()["status"] == "ready"

    waiter = client_for(kasha, role="member")
    soda_item = next(i for i in bill["items"] if i["product_id"] == soda)
    assert waiter.post(f"/api/bills/{bill['id']}/items/{soda_item['id']}/void", json={"reason": "spilt"}).status_code == 403

    # Split by items: one guest pays a brochette and a soda.
    bro_item = next(i for i in bill["items"] if i["product_id"] == brochette["id"])
    first = c.post(f"/api/bills/{bill['id']}/pay", json={"id": new_id(), "items": [
        {"item_id": bro_item["id"], "quantity": 1}, {"item_id": soda_item["id"], "quantity": 1}],
        "payments": [{"method": "cash", "amount": 3500}]})
    assert first.status_code == 201, first.text
    assert first.json()["sale"]["total"] == 3500 and first.json()["bill"]["status"] == "open"
    assert first.json()["bill"]["due"] == 3500
    # The other guest pays the rest, split over two payments.
    rest = c.post(f"/api/bills/{bill['id']}/pay", json={"id": new_id(), "payments": [
        {"method": "cash", "amount": 2000}, {"method": "momo", "amount": 1500, "reference": "MP5"}]}).json()
    assert rest["bill"]["status"] == "closed" and len(rest["bill"]["sales"]) == 2
    assert c.get("/api/tables", params={"branch_id": branch}).json()[0]["bill"] is None

    beef_row = on_hand(till, beef)
    assert beef_row["quantity"] == "0.6"  # 2 brochettes x 0.2 kg
    assert on_hand(till, soda)["quantity"] == "22"
    # The kitchen keeps serving when the records are behind: beef goes below zero until counted.
    takeaway = c.post("/api/bills", json={"branch_id": branch, "label": "Take-away: Eric"}).json()
    c.post(f"/api/bills/{takeaway['id']}/items", json={"items": [{"product_id": brochette["id"], "quantity": 4}]})
    c.post(f"/api/bills/{takeaway['id']}/pay", json={"id": new_id(), "payments": [{"method": "cash", "amount": 10000}]})
    assert on_hand(till, beef)["quantity"] == "-0.2"


# ---------- supermarket ----------

def test_scale_barcodes_and_shelf_labels(till):
    c, branch = till["c"], till["branch"]
    c.put("/api/business", json=SETTINGS)
    tomatoes = c.post("/api/products", json={"sku": "TOM", "name": "Tomatoes", "unit": "kg", "price": 1200,
                                             "vat_class": "A", "plu": "123"}).json()
    assert tomatoes["plu"] == "00123"
    assert c.post("/api/products", json={"sku": "TOM2", "name": "X", "unit": "kg", "plu": "00123"}).json()["detail"]["code"] == "plu_taken"
    c.post("/api/stock/receive", json={"id": new_id(), "branch_id": branch, "lines": [{"product_id": tomatoes["id"], "quantity": 10}]})

    weighed = c.get("/api/scan", params={"code": ean13("210012300750"), "branch_id": branch}).json()
    assert weighed["product"]["id"] == tomatoes["id"] and weighed["quantity"] == "0.75" and weighed["label_price"] == 900
    sale = sell(till, (tomatoes["id"], weighed["quantity"]))
    assert sale.status_code == 201 and sale.json()["total"] == 900

    c.put("/api/business", json={**SETTINGS, "scale_mode": "price"})
    by_price = c.get("/api/scan", params={"code": ean13("210012300600"), "branch_id": branch}).json()
    assert by_price["quantity"] == "0.5" and by_price["label_price"] == 600

    soda_labels = c.get("/api/labels", params={"branch_id": branch, "product_ids": f"{till['soda']},{tomatoes['id']}"}).json()
    assert [(l["name"], l["gross"]) for l in soda_labels] == [("Soda 50 cl", 1000), ("Tomatoes", 1200)]
