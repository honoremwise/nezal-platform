"""The larger made-up demo organisations: a real-looking structure for the org chart."""

from app import demo
from app.db import tenant_session
from app.models import Contract, Department, Employee, Position


def test_big_demo_organisations():
    added = dict(demo.seed())
    assert added["Ikaze Digital Services"] > 40 and added["Imena Telecom"] > 60
    assert dict(demo.seed())["Imena Telecom"] == 0  # once only
    org = demo.org_id("imena-telecom")
    with tenant_session(org) as db:
        people = db.query(Employee).filter(Employee.org_id == org).all()
        by_id = {e.id: e for e in people}
        ceo = [e for e in people if e.manager_id is None]
        assert [e.job_title for e in ceo] == ["Chief Executive Officer"] and ceo[0].email == "owner@imena-telecom.demo.rw"
        # Everyone reaches the CEO through their managers (no loops).
        for e in people:
            seen, m = set(), e
            while m.manager_id is not None:
                assert m.id not in seen
                seen.add(m.id)
                m = by_id[m.manager_id]
            assert m.id == ceo[0].id
        depts = {d.code: d for d in db.query(Department).filter(Department.org_id == org)}
        assert depts["RAN"].parent_id == depts["TEC"].id and by_id[depts["RAN"].head_id].job_title == "Radio Network Manager"
        assert by_id[depts["TEC"].head_id].manager_id == ceo[0].id
        hr = next(e for e in people if e.email == "hr-manager@imena-telecom.demo.rw")
        assert hr.job_title == "Chief Human Resources Officer"
        assert db.query(Position).filter(Position.org_id == org).count() > 30
        assert db.query(Contract).filter(Contract.org_id == org, Contract.position_id.is_not(None)).count() == len(people)
        assert len({e.national_id for e in people}) == len(people) and len({e.full_name for e in people}) == len(people)
