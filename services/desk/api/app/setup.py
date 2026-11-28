"""What a business starts with on its first sign-in: three desks with categories and request types (forms).
The company renames, changes, adds or switches off any of them in Settings."""

import secrets
import uuid

from sqlalchemy.orm import Session

from .models import DEFAULT_TARGETS, Category, Desk, RequestType


def f(label: str, kind: str, required: bool = False, help: str | None = None, **more) -> dict:
    key = "".join(c if c.isalnum() else "_" for c in label.lower()).strip("_")[:40]
    while "__" in key:
        key = key.replace("__", "_")
    return {"key": key, "label": label, "kind": kind, "required": required, "help": help, **more}


TRAVEL = ["Bus", "Company car", "Own car", "Motorbike taxi", "Flight", "Other"]

STARTER = [
    ("IT support", "staff", "Laptops, phones, email, internet, software and access.",
     ["Laptop and devices", "Email and accounts", "Network and internet", "Software", "Access"],
     [("Something is not working", "Laptop and devices", "normal", [
         f("What is not working", "select", True, options=["Laptop", "Phone", "Printer", "Email", "Internet", "Software", "Other"]),
         f("Since when", "date"),
         f("Who is affected", "select", True, options=["Just me", "My team", "Everyone"]),
         f("Error message", "text", help="Copy it exactly if there is one."),
     ]),
      ("New equipment", "Laptop and devices", "low", [
          f("What do you need", "select", True, options=["Laptop", "Phone", "Monitor", "Headset", "Other"]),
          f("Why", "textarea", True),
          f("Needed by", "date"),
      ]),
      ("Access to a system", "Access", "normal", [
          f("Which system", "text", True),
          f("Access needed", "select", True, options=["Read only", "Change", "Administrator"]),
          f("Until", "date", help="Leave empty if it is for as long as you are in the job."),
      ])]),
    ("Finance and travel", "staff", "Mission money, transport and hotel bookings, refunds of expenses.",
     ["Missions", "Transport", "Hotels", "Expenses"],
     [("Mission money", "Missions", "normal", [
         f("Destination", "text", True),
         f("Purpose of the mission", "textarea", True),
         f("Dates", "daterange", True),
         f("Days of allowance", "number", True, help="The number of days the daily allowance is paid for."),
         f("Amount requested", "money", True, currency="RWF"),
         f("Transport", "select", True, options=TRAVEL),
         f("Hotel needed", "checkbox"),
         f("Paid to (MoMo or bank account)", "text", True),
     ]),
      ("Transport booking", "Transport", "normal", [
          f("From", "text", True), f("To", "text", True),
          f("Travel date", "date", True), f("Return date", "date"),
          f("Way of travelling", "select", True, options=TRAVEL),
          f("Number of people", "number", True),
      ]),
      ("Hotel booking", "Hotels", "normal", [
          f("City", "text", True),
          f("Check-in and check-out", "daterange", True),
          f("Budget per night", "money", currency="RWF"),
          f("Hotel you prefer", "text"),
      ]),
      ("Refund of expenses", "Expenses", "low", [
          f("What was paid", "textarea", True),
          f("Amount", "money", True, currency="RWF"),
          f("Date paid", "date", True),
          f("Receipt number", "text", help="Keep the receipt: Finance may ask for it."),
      ])]),
    ("Customer care", "customers", "Questions, complaints and problems from customers.",
     ["Question", "Complaint", "Order or delivery", "Payment"], []),
]


def starter_desks(db: Session, org_id: uuid.UUID) -> None:
    for name, kind, description, categories, types in STARTER:
        desk = Desk(id=uuid.uuid4(), org_id=org_id, name=name, kind=kind, description=description, is_active=True,
                    targets=DEFAULT_TARGETS, inbound_token=secrets.token_urlsafe(24))
        db.add(desk)
        cats = {c: Category(id=uuid.uuid4(), org_id=org_id, desk_id=desk.id, name=c, is_active=True) for c in categories}
        db.add_all(cats.values())
        db.flush()
        for i, (type_name, category, priority, fields) in enumerate(types):
            db.add(RequestType(org_id=org_id, desk_id=desk.id, name=type_name, category_id=cats[category].id,
                               priority=priority, fields=fields, approvers=[], is_active=True, position=i))
    db.flush()
