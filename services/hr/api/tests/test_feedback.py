"""360 feedback: who may ask, anonymity, results for HR and the person."""

from .conftest import client_for
from .test_hr import hire


def test_anonymous_360_feedback(kasha):
    c = client_for(kasha)
    boss = hire(c, "Diane", "Uwera", email="diane@kasha.rw")
    eric = hire(c, manager_id=boss["id"], email="eric@kasha.rw")
    peers = [hire(c, f"Peer{i}", "Person", email=f"p{i}@kasha.rw") for i in range(3)]
    diane = client_for(kasha, role="member", email="diane@kasha.rw")
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    outsider = client_for(kasha, role="member", email="p0@kasha.rw")
    givers = [{"employee_id": p["id"], "relation": "peer"} for p in peers] + [
        {"employee_id": eric["id"], "relation": "peer"}, {"employee_id": boss["id"], "relation": "manager"}]
    assert outsider.post("/api/feedback", json={"subject_id": eric["id"], "givers": givers}).status_code == 404
    asked = diane.post("/api/feedback", json={"subject_id": eric["id"], "givers": givers, "share_with_subject": True})
    assert asked.status_code == 201, asked.text
    req = asked.json()
    assert req["asked"] == 5 and {g["relation"] for g in req["givers"]} == {"peer", "self", "manager"}  # Eric answers about himself

    def give(client, text, rating):
        row = next(x for x in client.get("/api/me/feedback").json()["to_give"] if x["request_id"] == req["id"])
        assert "Eric" in row["subject"]
        return client.put(f"/api/me/feedback/{row['id']}", json={"answers": [text, "", ""], "rating": rating, "submit": True})

    assert give(me, "I sell well", 4).status_code == 200
    give(diane, "Strong seller", 5)
    for i in range(2):
        give(client_for(kasha, role="member", email=f"p{i}@kasha.rw"), f"peer note {i}", 3)
    seen = c.get(f"/api/feedback/{req['id']}").json()["results"]
    assert seen["hidden_until"] == 3  # only 2 peers have answered: their answers stay hidden
    assert {a["group"] for a in seen["questions"][0]["answers"]} == {"self", "manager"}
    third = give(client_for(kasha, role="member", email="p2@kasha.rw"), "peer note 2", 2)
    assert third.json()["status"] == "done"
    res = c.get(f"/api/feedback/{req['id']}").json()["results"]
    peers_answers = [a for a in res["questions"][0]["answers"] if a["group"] == "others"]
    assert len(peers_answers) == 3 and all(a["by"] is None for a in peers_answers)  # never who wrote what
    assert res["ratings"]["others"] == {"average": 2.7, "count": 3} and res["ratings"]["manager"]["average"] == 5

    assert me.get(f"/api/feedback/{req['id']}").json().get("results") is None  # not until closed and shared
    assert me.post(f"/api/feedback/{req['id']}/close").status_code == 403
    diane.post(f"/api/feedback/{req['id']}/close")
    mine = me.get("/api/me/feedback").json()["about_me"]
    assert len(mine) == 1 and mine[0]["results"]["answered"] == 5 and "givers" not in mine[0]
    assert outsider.get(f"/api/feedback/{req['id']}").status_code == 404
