"""Work requests routed between units.

A unit raises a request and picks the route (e.g. Finance Budgeting -> Procurement Purchasing -> Warehouse).
Each unit on the route is notified when the request reaches it, treats it and forwards it. The last unit finalises
it, and anyone with access can then print or download it as PDF, DOCX, Excel or an image.
"""
import re
from datetime import date

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from . import exports
from .helpers import (get_request_types, get_settings, audit, get_oid, is_sa, login_required, next_seq, notify, now_iso, org_name, page, unit_member_ids,
                   dept_head_id, form_feedback)
from .db import clean, db, oid
from .forms import RequestForm
from .policy import HOD, REQUEST_TYPES, UNIT_HEAD

STATUSES = ("In progress", "Completed", "Rejected", "Cancelled")


def origin_of(request):
    if request.unit:
        u = db().units.find_one({"_id": oid(request.unit)})
        if u:
            return {"unit_id": str(u["_id"]), "unit_name": u["name"], "dept": u["dept"]}
    if request.role == HOD:
        d = db().departments.find_one({"code": request.dept}) or {}
        return {"unit_id": None, "unit_name": f"{d.get('name', request.dept)} (Head's office)", "dept": request.dept}
    if is_sa(request):
        return {"unit_id": None, "unit_name": "Office of the Super Administrator", "dept": ""}
    return None


def visible_filter(request):
    uid = str(request.hr_user["_id"])
    if is_sa(request):
        return {}
    ors = [{"created_by": uid}]
    if request.role == HOD:
        ors.append({"dept_codes": request.dept})
    if request.unit:
        ors.append({"unit_ids": request.unit})
    return {"$or": ors}


def can_view(request, doc):
    uid = str(request.hr_user["_id"])
    return (is_sa(request) or doc["created_by"] == uid or (request.role == HOD and request.dept in doc.get("dept_codes", []))
            or (request.unit and request.unit in doc.get("unit_ids", [])))


def step_perms(request, doc):
    p = {"claim": False, "act": False, "ret": False, "reject": False, "cancel": False, "blocked_final": False}
    if doc["status"] != "In progress":
        return p
    uid = str(request.hr_user["_id"])
    step = doc["route"][doc["current"]]
    cfg = get_settings()
    creator = doc["created_by"] == uid
    p["cancel"] = creator or is_sa(request)
    if creator and cfg["sod_creator"]:
        return p
    in_unit = request.unit == step["unit_id"]
    head_like = is_sa(request) or (request.role == HOD and request.dept == step["dept"]) or (request.role == UNIT_HEAD and in_unit)
    earlier = {h["by"] for h in doc["history"] if h["action"] == "forwarded"}
    p["blocked_final"] = cfg["sod_earlier"] and step["kind"] == "finalize" and uid in earlier        # segregation of duties
    mine = step.get("assignee") == uid
    p["claim"] = in_unit and not step.get("assignee")
    p["act"] = (mine or head_like) and not p["blocked_final"]
    p["ret"] = p["act"] and doc["current"] > 0
    p["reject"] = p["act"]
    return p


def _unit_choices():
    units = list(db().units.find().sort([("dept", 1), ("name", 1)]))
    return units, [("", "(not used)")] + [(str(u["_id"]), f"{u['dept']} · {u['name']}") for u in units]


@login_required
def requests_list(request):
    view = request.GET.get("view", "queue")
    uid = str(request.hr_user["_id"])
    q = request.GET.get("q", "").strip()[:80]
    base = visible_filter(request)
    if view == "mine":
        f = {"created_by": uid}
    elif view == "done":
        f = {**base, "status": "Completed"}
    elif view == "all":
        f = dict(base)
    else:
        view = "queue"
        if request.unit:
            f = {"status": "In progress", "current_unit_id": request.unit}
        elif request.role == HOD:
            f = {"status": "In progress", "current_dept": request.dept}
        elif is_sa(request):
            f = {"status": "In progress"}
        else:
            f = {"_id": None}
    if q:
        f = {"$and": [f, {"$or": [{"title": {"$regex": re.escape(q), "$options": "i"}},
                                  {"ref": {"$regex": re.escape(q), "$options": "i"}}]}]}
    rows = clean(list(db().requests.find(f).sort("created_at", -1).limit(300)))
    today = date.today().isoformat()
    for r in rows:
        r["overdue"] = r["status"] == "In progress" and r.get("due_date") and r["due_date"] < today
    return page(request, "requests.html", "requests", rows=rows, view=view, q=q,
                tabs=[("queue", "Awaiting my unit"), ("mine", "Raised by me"), ("done", "Completed"), ("all", "All")])


@login_required
def request_new(request):
    origin = origin_of(request)
    if not origin:
        messages.warning(request, "You haven't been placed in a unit yet. Ask your Head of Department to add you to one.")
        return redirect("dashboard")
    units, choices = _unit_choices()
    by_id = {str(u["_id"]): u for u in units}
    code_to_id = {u["code"]: str(u["_id"]) for u in units}
    types = get_request_types()
    presets = {t: [code_to_id[c] for c in codes if c in code_to_id] for t, codes in types.items()}
    form = RequestForm(request.POST or None)
    form.fields["req_type"].choices = [(t, t) for t in types]
    for n in range(1, 6):
        form.fields[f"route_{n}"].choices = choices
    if request.method == "GET" and request.GET.get("type") in types:
        form.initial.update(req_type=request.GET["type"])
        for n, uid in enumerate(presets[request.GET["type"]], 1):
            form.initial[f"route_{n}"] = uid
    if request.method == "POST" and form.is_valid():
        c = form.cleaned_data
        ids = [c[f"route_{n}"] for n in range(1, 6) if c.get(f"route_{n}")]
        if len(ids) < 2:
            form.add_error("route_2", "Choose at least two units: one to treat the request and one to finalise it.")
        elif any(a == b for a, b in zip(ids, ids[1:])):
            form.add_error(None, "The same unit can't appear twice in a row.")
        elif any(i not in by_id for i in ids):
            form.add_error(None, "Unknown unit selected.")
        if c.get("due_date") and c["due_date"] < date.today():
            form.add_error("due_date", "The due date can't be in the past.")
        if not form.errors:
            now, uid, n = now_iso(), str(request.hr_user["_id"]), len(ids)
            route = []
            for i, unit_id in enumerate(ids):
                u = by_id[unit_id]
                route.append({"unit_id": unit_id, "unit_name": u["name"], "dept": u["dept"],
                              "kind": "finalize" if i == n - 1 else ("treat" if i == 0 else "process"),
                              "status": "active" if i == 0 else "waiting", "assignee": "", "assignee_name": "",
                              "activated_at": now if i == 0 else "", "done_at": "", "note": ""})
            ref = f"REQ-{date.today().year}-{next_seq('req' + str(date.today().year)):05d}"
            doc = {"ref": ref, "title": c["title"].strip(), "type": c["req_type"], "priority": c["priority"],
                   "description": c["description"].strip(), "due_date": c["due_date"].isoformat() if c.get("due_date") else "",
                   "created_by": uid, "created_by_name": request.hr_user["name"], "created_at": now, "origin": origin,
                   "route": route, "current": 0, "status": "In progress", "v": 0, "completed_at": "",
                   "current_unit_id": ids[0], "current_dept": route[0]["dept"],
                   "unit_ids": sorted({*ids, *([origin["unit_id"]] if origin["unit_id"] else [])}),
                   "dept_codes": sorted({s["dept"] for s in route} | ({origin["dept"]} if origin["dept"] else set())),
                   "history": [{"at": now, "by": uid, "by_name": request.hr_user["name"], "action": "submitted",
                                "detail": f"Sent to {route[0]['unit_name']}", "unit_id": origin["unit_id"], "dept": origin["dept"],
                                "unit_name": origin["unit_name"]}]}
            rid = db().requests.insert_one(doc).inserted_id
            audit(request, "request_created", ref)
            notify(unit_member_ids(ids[0]), f"New task: {doc['title']}", f"{ref} from {origin['unit_name']} needs your unit's action.",
                   f"/requests/{rid}/")
            notify([dept_head_id(route[0]["dept"])], f"New task for {route[0]['unit_name']}", doc["title"], f"/requests/{rid}/")
            messages.success(request, f"{ref} was sent to {route[0]['unit_name']}. They have been notified.")
            return redirect("request_detail", pk=str(rid))
    return page(request, "request_form.html", "requests", status=form_feedback(request, form), form=form,
                presets=presets, origin=origin)


@login_required
def request_detail(request, pk):
    doc = db().requests.find_one({"_id": get_oid(pk)})
    if not doc or not can_view(request, doc):
        raise Http404
    p = step_perms(request, doc)
    today = date.today().isoformat()
    return page(request, "request_detail.html", "requests", r=clean(doc), p=p,
                overdue=doc["status"] == "In progress" and bool(doc.get("due_date")) and doc["due_date"] < today)


@login_required
@require_POST
def request_action(request, pk, action):
    d = db()
    doc = d.requests.find_one({"_id": get_oid(pk)})
    if not doc or not can_view(request, doc):
        raise Http404
    me, uid, now = request.hr_user, str(request.hr_user["_id"]), now_iso()
    note = request.POST.get("note", "").strip()[:1000]
    back = redirect("request_detail", pk=pk)

    def entry(act, detail="", step=None):
        s = step or {}
        return {"at": now, "by": uid, "by_name": me["name"], "action": act, "detail": detail,
                "unit_id": s.get("unit_id"), "dept": s.get("dept"), "unit_name": s.get("unit_name", "")}

    if action == "comment":
        if note:
            d.requests.update_one({"_id": doc["_id"]}, {"$push": {"history": entry("comment", note)}})
        else:
            messages.error(request, "Write a comment first.")
        return back
    if doc["status"] != "In progress":
        messages.info(request, "This request is already closed.")
        return back
    p, route, i = step_perms(request, doc), doc["route"], doc["current"]
    step = route[i]
    hist, upd, notices, msg = None, {}, [], ""

    if action == "claim" and p["claim"]:
        step.update(assignee=uid, assignee_name=me["name"])
        hist, upd, msg = entry("claimed", "", step), {"route": route}, "You are now treating this request."
    elif action == "forward" and p["act"]:
        step.update(status="done", done_at=now, note=note)
        if not step.get("assignee"):
            step.update(assignee=uid, assignee_name=me["name"])
        if i == len(route) - 1:
            hist = entry("completed", note or "Request finalised", step)
            upd = {"route": route, "status": "Completed", "completed_at": now, "current_unit_id": None, "current_dept": None}
            notices = [(unit_member_ids(doc["origin"]["unit_id"]) if doc["origin"]["unit_id"] else []) + [doc["created_by"]],
                       f"Completed: {doc['title']}", f"{doc['ref']} was finalised by {step['unit_name']}. You can now print or download it."]
            msg = "Request finalised. You can now print or download it."
        else:
            nxt = route[i + 1]
            nxt.update(status="active", activated_at=now)
            hist = entry("forwarded", note or f"Treated; sent to {nxt['unit_name']}", step)
            upd = {"route": route, "current": i + 1, "current_unit_id": nxt["unit_id"], "current_dept": nxt["dept"]}
            notices = [unit_member_ids(nxt["unit_id"]) + [dept_head_id(nxt["dept"])], f"New task: {doc['title']}",
                       f"{doc['ref']} was forwarded to {nxt['unit_name']} by {step['unit_name']}."]
            msg = f"Forwarded to {nxt['unit_name']}."
    elif action == "return" and p["ret"]:
        if not note:
            messages.error(request, "Say why you are returning it.")
            return back
        prev = route[i - 1]
        step.update(status="waiting", assignee="", assignee_name="", activated_at="")
        prev.update(status="active", assignee="", assignee_name="", done_at="", activated_at=now)
        hist = entry("returned", note, step)
        upd = {"route": route, "current": i - 1, "current_unit_id": prev["unit_id"], "current_dept": prev["dept"]}
        notices = [unit_member_ids(prev["unit_id"]) + [dept_head_id(prev["dept"])], f"Returned: {doc['title']}",
                   f"{step['unit_name']} sent {doc['ref']} back: {note}"]
        msg = f"Returned to {prev['unit_name']}."
    elif action == "reject" and p["reject"]:
        if not note:
            messages.error(request, "Give a reason for rejecting.")
            return back
        step.update(status="rejected", done_at=now, note=note)
        hist = entry("rejected", note, step)
        upd = {"route": route, "status": "Rejected", "completed_at": now, "current_unit_id": None, "current_dept": None}
        notices = [[doc["created_by"]], f"Rejected: {doc['title']}", f"{doc['ref']} was rejected by {step['unit_name']}: {note}"]
        msg = "Request rejected."
    elif action == "cancel" and p["cancel"]:
        step.update(status="cancelled")
        hist = entry("cancelled", note or "Withdrawn", step)
        upd = {"route": route, "status": "Cancelled", "completed_at": now, "current_unit_id": None, "current_dept": None}
        notices = [unit_member_ids(step["unit_id"]), f"Cancelled: {doc['title']}", f"{doc['ref']} was withdrawn."]
        msg = "Request cancelled."
    else:
        audit(request, "access_denied", f"request {doc['ref']} {action}")
        messages.error(request, "That action isn't available to you right now.")
        return back

    res = d.requests.update_one({"_id": doc["_id"], "status": "In progress", "current": i, "v": doc.get("v", 0)},
                                {"$set": {**upd, "v": doc.get("v", 0) + 1}, "$push": {"history": hist}})
    if not res.modified_count:
        messages.info(request, "Someone else just updated this request. Review it and try again.")
        return back
    audit(request, f"request_{action}", doc["ref"])
    if notices:
        notify(notices[0], notices[1], notices[2], f"/requests/{pk}/")
    messages.success(request, msg)
    return back


def _load(request, pk):
    doc = db().requests.find_one({"_id": get_oid(pk)})
    if not doc or not can_view(request, doc):
        raise Http404
    return doc


@login_required
def request_export(request, pk, fmt):
    doc = _load(request, pk)
    if fmt not in exports.BUILDERS:
        raise Http404
    audit(request, "request_export", f"{doc['ref']} {fmt}")
    return exports.file_response(exports.BUILDERS[fmt](doc, org_name()), fmt, doc["ref"])


@login_required
def request_print(request, pk):
    doc = _load(request, pk)
    audit(request, "request_print", doc["ref"])
    return page(request, "request_print.html", "requests", r=clean(doc))
