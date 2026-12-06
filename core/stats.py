"""Statistics: unit -> department -> organisation. Everything is computed from the request routes and history."""
from calendar import monthrange
from datetime import date, datetime

from .db import db


def month_str(d=None):
    return (d or date.today()).strftime("%Y-%m")


def bounds(month):
    y, m = map(int, month.split("-"))
    return date(y, m, 1).isoformat(), date(y, m, monthrange(y, m)[1]).isoformat()


def _hours(a, b):
    try:
        return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 3600
    except (TypeError, ValueError):
        return None


def metrics(match, query, start, end):
    """match(obj) -> bool tests a route step, history entry or origin by its unit_id / dept."""
    m = {"originated": 0, "received": 0, "completed": 0, "pending": 0, "overdue": 0, "returned": 0,
         "rejected": 0, "on_time": 0}
    hours, people = [], {}
    today = date.today().isoformat()
    for r in db().requests.find(query).limit(20000):
        if match(r["origin"]) and start <= r["created_at"][:10] <= end:
            m["originated"] += 1
        for s in r["route"]:
            if not match(s):
                continue
            if s.get("activated_at") and start <= s["activated_at"][:10] <= end:
                m["received"] += 1
            if s["status"] == "done" and s.get("done_at") and start <= s["done_at"][:10] <= end:
                m["completed"] += 1
                h = _hours(s.get("activated_at"), s["done_at"])
                if h is not None:
                    hours.append(h)
                if not r.get("due_date") or s["done_at"][:10] <= r["due_date"]:
                    m["on_time"] += 1
            if s["status"] == "active" and r["status"] == "In progress":
                m["pending"] += 1
                if r.get("due_date") and r["due_date"] < today:
                    m["overdue"] += 1
            if s["status"] == "rejected" and s.get("done_at") and start <= s["done_at"][:10] <= end:
                m["rejected"] += 1
        for h in r["history"]:
            if not match(h) or not (start <= h["at"][:10] <= end):
                continue
            if h["action"] == "returned":
                m["returned"] += 1
            if h["action"] in ("forwarded", "completed"):
                people[h["by_name"]] = people.get(h["by_name"], 0) + 1
    m["avg_hours"] = round(sum(hours) / len(hours), 1) if hours else None
    m["on_time_pct"] = round(m["on_time"] * 100 / m["completed"]) if m["completed"] else None
    total = m["completed"] + m["pending"]
    m["done_pct"] = round(m["completed"] * 100 / total) if total else 0
    m["people"] = sorted(people.items(), key=lambda x: -x[1])
    return m


def unit_metrics(unit_id, month):
    s, e = bounds(month)
    return metrics(lambda o: o.get("unit_id") == str(unit_id), {"unit_ids": str(unit_id)}, s, e)


def dept_metrics(code, month):
    s, e = bounds(month)
    return metrics(lambda o: o.get("dept") == code, {"dept_codes": code}, s, e)


TOTAL_KEYS = ("originated", "received", "completed", "pending", "overdue", "returned", "rejected")


def totals(rows):
    t = {k: sum(r["m"][k] for r in rows) for k in TOTAL_KEYS}
    tot = t["completed"] + t["pending"]
    t["done_pct"] = round(t["completed"] * 100 / tot) if tot else 0
    return t


def department_report(dept, month):
    """One row per unit plus the department's own totals."""
    rows = []
    for u in db().units.find({"dept": dept["code"]}).sort("name", 1):
        uid = str(u["_id"])
        rows.append({"name": u["name"], "link": f"/stats/unit/{uid}/?month={month}", "head": u.get("head_name", ""),
                     "staff": db().staff.count_documents({"unit_id": uid, "status": "Active"}),
                     "m": unit_metrics(uid, month)})
    return rows, dept_metrics(dept["code"], month), db().staff.count_documents({"department": dept["code"], "status": "Active"})


def organisation_report(month):
    rows = []
    for dp in db().departments.find().sort("name", 1):
        rows.append({"name": dp["name"], "link": f"/stats/department/{dp['code']}/?month={month}", "head": dp.get("head_name", ""),
                     "staff": db().staff.count_documents({"department": dp["code"], "status": "Active"}),
                     "units": db().units.count_documents({"dept": dp["code"]}), "m": dept_metrics(dp["code"], month)})
    s, e = bounds(month)
    by_status = {}
    for r in db().requests.find({"created_at": {"$gte": s, "$lte": e + "T23:59:59"}}, {"status": 1}):
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    return rows, by_status


def snapshot(m):
    """Small copy of the numbers stored inside a submitted report."""
    return {k: m[k] for k in (*TOTAL_KEYS, "avg_hours", "on_time_pct", "done_pct")}
