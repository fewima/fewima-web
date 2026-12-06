"""Departments, units and employees: the organisation hierarchy and who controls what.

Super Administrator -> creates departments, appoints Heads of Department
HR department       -> employment (hire, edit, offboard); employees start unplaced in a department
Head of Department  -> creates units, places employees into units, appoints Unit Heads
Unit Head           -> runs the unit's work and reports to the HOD
"""
import re
from datetime import date

from django.conf import settings
from django.contrib import messages
from . import email_notifications as mail
from django.http import Http404
from django.shortcuts import redirect
from django.views.decorators.http import require_POST
from pymongo.errors import DuplicateKeyError

from .helpers import (HR_SCOPES, get_request_types, get_settings, CODE_RE, NAME_RE, audit, can_manage_dept, clean_email, deny, form_feedback, get_oid,
                   is_hod, is_hr, is_sa, is_unit_head, login_required, next_seq, notify, now_iso, page,
                   role_required, temp_password, dept_head_id, unit_member_ids)
from django.contrib.auth.hashers import make_password
from .db import clean, db, oid
from .forms import DepartmentForm, EmployeeForm, OffboardForm, UnitForm
from .policy import HOD, ORG, ROLE_LABEL, STAFF, SUPER_ADMIN, UNIT_HEAD


# =============================================================== departments
@login_required
def departments(request):
    rows = []
    for dp in db().departments.find().sort("name", 1):
        rows.append({**clean(dp), "units": db().units.count_documents({"dept": dp["code"]}),
                     "staff": db().staff.count_documents({"department": dp["code"], "status": "Active"})})
    return page(request, "departments.html", "departments", rows=rows)


@login_required
def department_detail(request, code):
    dp = db().departments.find_one({"code": code.upper()})
    if not dp:
        raise Http404
    units = []
    for u in db().units.find({"dept": dp["code"]}).sort("name", 1):
        units.append({**clean(u), "members": db().staff.count_documents({"unit_id": str(u["_id"]), "status": "Active"})})
    unplaced = clean(list(db().staff.find({"department": dp["code"], "status": "Active", "unit_id": None, "role": STAFF})))
    standards = next((items for c, _n, _d, _u, items in ORG if c == dp["code"]), [])
    return page(request, "department_detail.html", "departments", dp=clean(dp), units=units, unplaced=unplaced,
                standards=standards, can_manage=can_manage_dept(request, dp["code"]),
                staff_n=db().staff.count_documents({"department": dp["code"], "status": "Active"}))


@role_required(SUPER_ADMIN)
def department_edit(request, pk=None):
    doc = None
    if pk:
        doc = db().departments.find_one({"_id": get_oid(pk)})
        if not doc:
            raise Http404
    form = DepartmentForm(request.POST or None, initial=doc)
    candidates = []
    if doc:
        candidates = list(db().staff.find({"department": doc["code"], "status": "Active", "role": {"$ne": SUPER_ADMIN}}).sort("first_name", 1))
        form.fields["head"].choices = [("", "No head assigned")] + [(str(s["_id"]), f"{s['name']} ({s['work_id']})") for s in candidates]
        if request.method == "GET":
            form.initial["head"] = doc.get("head_id", "")
        form.fields["code"].disabled = True
    else:
        del form.fields["head"]
    if request.method == "POST" and form.is_valid():
        c = {k: (v.strip() if isinstance(v, str) else v) for k, v in form.cleaned_data.items()}
        code = doc["code"] if doc else c["code"].upper()
        if not NAME_RE.fullmatch(c["name"]):
            form.add_error("name", "Enter a name of 2-100 characters without special symbols.")
        if not CODE_RE.fullmatch(code):
            form.add_error("code", "Use 2-12 capital letters, numbers or dashes.")
        if not form.errors:
            data = {"name": c["name"], "description": c.get("description", "")}
            try:
                if doc:
                    db().departments.update_one({"_id": doc["_id"]}, {"$set": data})
                else:
                    db().departments.insert_one({**data, "code": code, "head_id": "", "head_name": "", "created": now_iso()})
            except DuplicateKeyError:
                form.add_error("code", "A department with this code already exists.")
            else:
                audit(request, "department_saved", code)
                if doc and c.get("head", "") != doc.get("head_id", ""):
                    _appoint_hod(request, db().departments.find_one({"_id": doc["_id"]}), c.get("head", ""))
                messages.success(request, f"Department {c['name']} was " + ("updated." if doc else
                                 "created. Next: ask HR to add its staff, then appoint its head here."))
                return redirect("department_detail", code=code)
    return page(request, "form.html", "departments", status=form_feedback(request, form), form=form,
                back="departments", title="Edit department" if doc else "New department", save="Save department")


def _appoint_hod(request, dept, emp_id):
    """Only the Super Administrator appoints a Head of Department."""
    old = dept.get("head_id", "")
    if old and old != emp_id:
        db().staff.update_one({"_id": oid(old), "role": HOD}, {"$set": {"role": STAFF}})
    if not emp_id:
        db().departments.update_one({"_id": dept["_id"]}, {"$set": {"head_id": "", "head_name": ""}})
        audit(request, "hod_removed", dept["code"])
        return
    emp = db().staff.find_one({"_id": oid(emp_id), "department": dept["code"], "status": "Active"})
    if not emp:
        messages.error(request, "That person is not an active employee of this department.")
        return
    if emp.get("role") == UNIT_HEAD and emp.get("unit_id"):
        db().units.update_one({"_id": oid(emp["unit_id"])}, {"$set": {"head_id": "", "head_name": ""}})
    db().staff.update_one({"_id": emp["_id"]}, {"$set": {"role": HOD, "unit_id": None}})
    db().departments.update_one({"_id": dept["_id"]}, {"$set": {"head_id": emp_id, "head_name": emp["name"]}})
    audit(request, "hod_appointed", f"{dept['code']} -> {emp['email']}")
    mail.head_assigned(emp, dept["name"], db().staff.count_documents({"department": dept["code"], "status": "Active"}))
    notify([emp_id], f"You are now Head of {dept['name']}",
           "Create your units, place employees into them and appoint unit heads.", "/departments/" + dept["code"] + "/")


@role_required(SUPER_ADMIN)
@require_POST
def department_delete(request, pk):
    dp = db().departments.find_one({"_id": get_oid(pk)})
    if not dp:
        messages.error(request, "That department no longer exists.")
    elif db().units.count_documents({"dept": dp["code"]}) or db().staff.count_documents({"department": dp["code"]}):
        messages.error(request, "Remove or move this department's units and employees first.")
    else:
        db().departments.delete_one({"_id": dp["_id"]})
        audit(request, "department_deleted", dp["code"])
        messages.success(request, f"Department {dp['name']} was deleted.")
    return redirect("departments")


@role_required(SUPER_ADMIN)
@require_POST
def load_standard_structure(request):
    """One click: create the FEWIMA standard departments, units and sub-units (skips anything that exists)."""
    nd = nu = 0
    for code, name, desc, units, _std in ORG:
        if not db().departments.find_one({"code": code}):
            db().departments.insert_one({"code": code, "name": name, "description": desc, "head_id": "",
                                         "head_name": "", "created": now_iso()})
            nd += 1
        for ucode, uname, udesc, subs in units:
            if not db().units.find_one({"code": ucode}):
                db().units.insert_one({"code": ucode, "name": uname, "dept": code, "description": udesc,
                                       "sub_units": subs, "head_id": "", "head_name": "", "created": now_iso()})
                nu += 1
    audit(request, "standard_structure_loaded", f"{nd} departments, {nu} units")
    messages.success(request, f"Loaded {nd} departments and {nu} units. Now ask HR to add employees, then appoint each Head of Department.")
    return redirect("departments")


# =============================================================== units
def _unit_code(dept_code, name):
    base = f"{dept_code[:4]}-{re.sub('[^A-Z0-9]', '', name.upper())[:4] or 'UNIT'}"
    code, n = base, 1
    while db().units.find_one({"code": code}):
        n += 1
        code = f"{base}{n}"
    return code[:12]


@login_required
def unit_detail(request, pk):
    u = db().units.find_one({"_id": get_oid(pk)})
    if not u:
        raise Http404
    uid = str(u["_id"])
    members = clean(list(db().staff.find({"unit_id": uid, "status": "Active"}).sort("first_name", 1)))
    manage = is_sa(request) or is_hod(request, u["dept"])
    cands = []
    if manage:
        cands = clean(list(db().staff.find({"department": u["dept"], "status": "Active", "role": STAFF,
                                            "unit_id": {"$ne": uid}}).sort("first_name", 1)))
    unit_names = {str(x["_id"]): x["name"] for x in db().units.find({"dept": u["dept"]}, {"name": 1})}
    for c in cands:
        c["from_unit"] = unit_names.get(c.get("unit_id"), "Unplaced")
    dept = db().departments.find_one({"code": u["dept"]})
    return page(request, "unit_detail.html", "departments", u=clean(u), members=members, cands=cands, dept=clean(dept),
                manage=manage, can_edit=manage or is_unit_head(request, uid),
                open_n=db().requests.count_documents({"status": "In progress", "current_unit_id": uid}))


@login_required
def unit_edit(request, pk=None):
    doc, dept_code = None, request.GET.get("dept", request.POST.get("dept", "")).upper()
    if pk:
        doc = db().units.find_one({"_id": get_oid(pk)})
        if not doc:
            raise Http404
        dept_code = doc["dept"]
    dept = db().departments.find_one({"code": dept_code})
    if not dept:
        raise Http404
    allowed = can_manage_dept(request, dept_code) or (doc and is_unit_head(request, doc["_id"]))
    if not allowed:
        return deny(request, to="org")
    initial = {**(doc or {}), "sub_units": "\n".join((doc or {}).get("sub_units", []))}
    form = UnitForm(request.POST or None, initial=initial)
    if doc:
        form.fields["code"].disabled = True
    if request.method == "POST" and form.is_valid():
        c = {k: (v.strip() if isinstance(v, str) else v) for k, v in form.cleaned_data.items()}
        subs = [s.strip()[:100] for s in c.get("sub_units", "").splitlines() if s.strip()][:30]
        if not NAME_RE.fullmatch(c["name"]):
            form.add_error("name", "Enter a name of 2-100 characters without special symbols.")
        code = doc["code"] if doc else (c.get("code", "").upper() or _unit_code(dept_code, c["name"]))
        if not CODE_RE.fullmatch(code):
            form.add_error("code", "Use 2-12 capital letters, numbers or dashes.")
        if not form.errors:
            data = {"name": c["name"], "description": c.get("description", ""), "sub_units": subs}
            try:
                if doc:
                    db().units.update_one({"_id": doc["_id"]}, {"$set": data})
                    new_id = doc["_id"]
                else:
                    new_id = db().units.insert_one({**data, "code": code, "dept": dept_code, "head_id": "",
                                                    "head_name": "", "created": now_iso()}).inserted_id
            except DuplicateKeyError:
                form.add_error("code", "That unit code already exists.")
            else:
                audit(request, "unit_saved", code)
                messages.success(request, f"Unit {c['name']} was " + ("updated." if doc else "created. Now place employees in it."))
                return redirect("unit_detail", pk=str(new_id))
    return page(request, "form.html", "departments", status=form_feedback(request, form), form=form,
                back="department_detail", back_arg=dept_code, hidden={"dept": dept_code},
                title=("Edit unit" if doc else f"New unit in {dept['name']}"), save="Save unit")


@login_required
@require_POST
def unit_delete(request, pk):
    u = db().units.find_one({"_id": get_oid(pk)})
    if not u:
        raise Http404
    if not can_manage_dept(request, u["dept"]):
        return deny(request)
    uid = str(u["_id"])
    if db().staff.count_documents({"unit_id": uid}):
        messages.error(request, "Move this unit's members out first.")
    elif db().requests.count_documents({"unit_ids": uid, "status": "In progress"}):
        messages.error(request, "This unit still has open requests.")
    else:
        db().units.delete_one({"_id": u["_id"]})
        audit(request, "unit_deleted", u["code"])
        messages.success(request, f"Unit {u['name']} was deleted.")
    return redirect("department_detail", code=u["dept"])


@login_required
@require_POST
def unit_member_add(request, pk):
    """Head of Department places an employee (added by HR) into a unit of the same department."""
    u = db().units.find_one({"_id": get_oid(pk)})
    if not u:
        raise Http404
    if not can_manage_dept(request, u["dept"]):
        return deny(request)
    emp = db().staff.find_one({"_id": get_oid(request.POST.get("uid", "")), "department": u["dept"],
                               "status": "Active", "role": STAFF})
    if not emp:
        messages.error(request, "Choose an active employee of this department.")
    else:
        db().staff.update_one({"_id": emp["_id"]}, {"$set": {"unit_id": str(u["_id"])}})
        audit(request, "unit_member_added", f"{emp['email']} -> {u['code']}")
        notify([str(emp["_id"])], f"You were placed in {u['name']}", "You can now receive and treat this unit's tasks.",
               f"/units/{u['_id']}/")
        messages.success(request, f"{emp['name']} is now in {u['name']}.")
    return redirect("unit_detail", pk=str(u["_id"]))


@login_required
@require_POST
def unit_member_remove(request, pk, uid):
    u = db().units.find_one({"_id": get_oid(pk)})
    if not u:
        raise Http404
    if not can_manage_dept(request, u["dept"]):
        return deny(request)
    emp = db().staff.find_one({"_id": get_oid(uid), "unit_id": str(u["_id"])})
    if emp:
        if emp.get("role") == UNIT_HEAD:
            db().units.update_one({"_id": u["_id"]}, {"$set": {"head_id": "", "head_name": ""}})
        db().staff.update_one({"_id": emp["_id"]}, {"$set": {"unit_id": None, "role": STAFF}})
        audit(request, "unit_member_removed", f"{emp['email']} <- {u['code']}")
        messages.success(request, f"{emp['name']} was removed from {u['name']}.")
    return redirect("unit_detail", pk=str(u["_id"]))


@login_required
@require_POST
def unit_head_set(request, pk):
    u = db().units.find_one({"_id": get_oid(pk)})
    if not u:
        raise Http404
    if not can_manage_dept(request, u["dept"]):
        return deny(request)
    new = request.POST.get("uid", "")
    if u.get("head_id") and u["head_id"] != new:
        db().staff.update_one({"_id": oid(u["head_id"]), "role": UNIT_HEAD}, {"$set": {"role": STAFF}})
    if not new:
        db().units.update_one({"_id": u["_id"]}, {"$set": {"head_id": "", "head_name": ""}})
    else:
        emp = db().staff.find_one({"_id": get_oid(new), "unit_id": str(u["_id"]), "status": "Active"})
        if not emp or emp.get("role") == HOD:
            messages.error(request, "Choose a member of this unit.")
            return redirect("unit_detail", pk=str(u["_id"]))
        db().staff.update_one({"_id": emp["_id"]}, {"$set": {"role": UNIT_HEAD}})
        db().units.update_one({"_id": u["_id"]}, {"$set": {"head_id": new, "head_name": emp["name"]}})
        notify([new], f"You are now Head of {u['name']}", "You lead this unit and report to your Head of Department.",
               f"/units/{u['_id']}/")
        audit(request, "unit_head_appointed", f"{u['code']} -> {emp['email']}")
        messages.success(request, f"{emp['name']} is now the head of {u['name']}.")
    return redirect("unit_detail", pk=str(u["_id"]))


# =============================================================== employees (HR controls employment)
def _slug(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _work_email(first, last):
    domain = getattr(settings, "ORG_EMAIL_DOMAIN", "fewima.com")
    base, n = f"{_slug(first)}.{_slug(last)}" if _slug(last) else _slug(first), 0
    while True:
        email = f"{base}{n or ''}@{domain}"
        if not db().staff.find_one({"email": email}):
            return email
        n += 1


@login_required
def employees(request):
    q = request.GET.get("q", "").strip()[:100]
    dep, st = request.GET.get("department", "").strip()[:12], request.GET.get("status", "Active")
    f = {}
    if q:
        f["$or"] = [{k: {"$regex": re.escape(q), "$options": "i"}} for k in ("name", "email", "position", "work_id")]
    if st in ("Active", "Terminated"):
        f["status"] = st
    if is_hr(request):
        if dep:
            f["department"] = dep
    elif request.role == HOD:
        f["department"] = request.dept
    elif request.role == UNIT_HEAD and request.unit:
        f["unit_id"] = request.unit
    elif dep:
        f["department"] = dep
    proj = {"password": 0} if is_hr(request) else {"password": 0, "salary": 0, "personal_email": 0, "phone": 0}
    rows = clean(list(db().staff.find(f, proj).sort("first_name", 1).limit(1000)))
    units = {str(u["_id"]): u["name"] for u in db().units.find({}, {"name": 1})}
    for r in rows:
        r["unit_name"] = units.get(r.get("unit_id"), "")
    if (q or dep) and not rows:
        messages.info(request, "No employees match your search.")
    return page(request, "employees.html", "employees", rows=rows, q=q, dep=dep, st=st,
                departments=clean(list(db().departments.find().sort("name", 1))), role_labels=ROLE_LABEL)


def _check_employee(form, data, doc):
    start, end = data["contract_start"], data.get("contract_end")
    if not date(1950, 1, 1) <= start <= date.today().replace(year=date.today().year + 1):
        form.add_error("contract_start", "Date is out of range.")
    if end and end < start:
        form.add_error("contract_end", "End date can't be before the start date.")
    if data["employment_type"] == "Fixed-term contract" and not end:
        form.add_error("contract_end", "Fixed-term staff need an end date.")
    for k in ("first_name", "last_name", "position"):
        if not NAME_RE.fullmatch(data[k]):
            form.add_error(k, "Remove special symbols.")


@login_required
def employee_edit(request, pk=None):
    if not is_hr(request):
        return deny(request, "Only HR manages employment records.", "employees")
    doc = None
    if pk:
        doc = db().staff.find_one({"_id": get_oid(pk)})
        if not doc:
            raise Http404
        if doc.get("role") == SUPER_ADMIN and not is_sa(request):
            return deny(request, to="employees")
    form = EmployeeForm(request.POST or None, initial=doc)
    form.fields["department"].choices = [(d["code"], d["name"]) for d in db().departments.find().sort("name", 1)]
    if not form.fields["department"].choices:
        messages.warning(request, "The Super Administrator must create departments before employees can be added.")
        return redirect("employees")
    if request.method == "POST" and form.is_valid():
        c = {k: (v.strip() if isinstance(v, str) else v) for k, v in form.cleaned_data.items()}
        _check_employee(form, c, doc)
        if doc and c["department"] != doc.get("department") and doc.get("role") in (HOD, UNIT_HEAD):
            form.add_error("department", "This person heads a department or unit. Ask the Super Administrator / HOD to replace them first.")
        if not form.errors:
            data = {"first_name": c["first_name"], "last_name": c["last_name"], "name": f"{c['first_name']} {c['last_name']}",
                    "personal_email": clean_email(c.get("personal_email")), "phone": c.get("phone", ""),
                    "department": c["department"], "position": c["position"], "grade": c.get("grade", ""),
                    "employment_type": c["employment_type"], "contract_start": c["contract_start"].isoformat(),
                    "contract_end": c["contract_end"].isoformat() if c.get("contract_end") else "",
                    "shift_start": c["shift_start"], "salary": float(c["salary"] or 0), "currency": c["currency"]}
            if doc:
                if c["department"] != doc.get("department"):
                    data["unit_id"] = None
                db().staff.update_one({"_id": doc["_id"]}, {"$set": data})
                audit(request, "employee_updated", doc["email"])
                messages.success(request, f"{data['name']}'s record was updated.")
                return redirect("employees")
            email, work_id, temp = create_employee(request, data)
            return page(request, "employee_credentials.html", "employees", emp=data, work_id=work_id, login_email=email,
                        temp=temp, title="Employee created")
    return page(request, "form.html", "employees", status=form_feedback(request, form), form=form, back="employees",
                title="Edit employee" if doc else "New employee", save="Save employee",
                note=None if doc else "The system will generate the work ID, work email and a one-time login code. "
                                      "The employee starts in their department with no unit; their Head of Department places them.")


@login_required
@require_POST
def employee_reset(request, pk):
    if not is_hr(request):
        return deny(request, to="employees")
    e = db().staff.find_one({"_id": get_oid(pk)})
    if not e or e.get("role") == SUPER_ADMIN or e.get("status") == "Terminated":
        messages.error(request, "That login can't be reset here.")
        return redirect("employees")
    temp = temp_password()
    db().staff.update_one({"_id": e["_id"]}, {"$set": {"password": make_password(temp), "must_change": True},
                                              "$inc": {"pwv": 1}})
    audit(request, "login_reset", e["email"])
    return page(request, "employee_credentials.html", "employees", emp=e, work_id=e["work_id"], login_email=e["email"],
                temp=temp, title="Login reset")


@login_required
def employee_offboard(request, pk):
    if not is_hr(request):
        return deny(request, to="employees")
    e = db().staff.find_one({"_id": get_oid(pk)})
    if not e or e.get("status") == "Terminated" or e.get("role") == SUPER_ADMIN:
        raise Http404
    form = OffboardForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if e["_id"] == request.hr_user["_id"]:
            form.add_error(None, "You can't offboard yourself.")
        elif e.get("role") in (HOD, UNIT_HEAD):
            form.add_error(None, "This person heads a department or unit. Appoint a replacement first.")
        elif db().requests.count_documents({"status": "In progress", "route": {"$elemMatch": {"assignee": str(e["_id"]), "status": "active"}}}):
            form.add_error(None, "This person is treating open requests. Reassign them first.")
        else:
            c = form.cleaned_data
            db().staff.update_one({"_id": e["_id"]}, {"$set": {
                "status": "Terminated", "unit_id": None, "exit_type": c["exit_type"], "exit_date": c["exit_date"].isoformat(),
                "exit_reason": c["reason"].strip(), "exited_by": request.session["name"]}, "$inc": {"pwv": 1}})
            audit(request, "employee_offboarded", f"{e['email']} {c['exit_type']}")
            heads = [dept_head_id(x) for x in ("ICT", "ADMIN", "FIN", "LOG")]
            notify(heads, f"Exit clearance: {e['name']}", f"{c['exit_type']} on {c['exit_date']}. Recover equipment and remove access.", "")
            messages.success(request, f"{e['name']} was offboarded. Access was removed immediately and clearance heads were notified.")
            return redirect("employees")
    return page(request, "form.html", "employees", status=form_feedback(request, form), form=form, back="employees",
                title=f"Offboard {e['name']}", save="Confirm offboarding",
                note="Access is removed immediately. ICT, Admin, Finance and Logistics heads are notified for clearance.")


# =============================================================== organisation settings (Super Administrator)
@role_required(SUPER_ADMIN)
def org_settings(request):
    """The rules the Super Administrator can change: who counts as HR for employment, segregation of duties, request routes."""
    types = get_request_types()
    text = "\n".join(f"{n}: {', '.join(c)}" for n, c in types.items())
    cfg = get_settings()
    if request.method == "POST":
        if request.POST.get("reset"):
            db().org.update_one({"_id": "org"}, {"$unset": {"settings": "", "request_types": ""}})
            audit(request, "settings_reset")
            messages.success(request, "Settings were reset to the defaults.")
            return redirect("settings")
        text = request.POST.get("request_types", "")
        scope = request.POST.get("hr_scope", "all")
        errors, parsed = [], {}
        codes_ok = {u["code"] for u in db().units.find({}, {"code": 1})}
        nums = {}
        for k, hi in (("pension_pct", 30), ("tax_pct", 50), ("late_grace", 180)):
            try:
                nums[k] = float(request.POST.get(k, ""))
                if not 0 <= nums[k] <= hi:
                    raise ValueError
            except ValueError:
                errors.append(f"{k.replace('_', ' ').capitalize()} must be a number from 0 to {hi}.")
        nums["late_grace"] = int(nums.get("late_grace", 15))
        if scope not in dict(HR_SCOPES):
            errors.append("Choose who may manage employment.")
        for ln in text.splitlines():
            if not ln.strip():
                continue
            if ":" not in ln:
                errors.append(f"Use 'Name: CODE, CODE' on each line: {ln[:40]}")
                continue
            name, rest = ln.split(":", 1)
            name, codes = name.strip(), [c.strip().upper() for c in rest.split(",") if c.strip()]
            if not NAME_RE.fullmatch(name) or name in parsed:
                errors.append(f"Invalid or duplicate request type: {name[:40]}")
            elif len(codes) == 1 or len(codes) > 5:
                errors.append(f"{name}: use 0 (chosen at request time) or 2-5 unit codes.")
            elif [c for c in codes if c not in codes_ok]:
                errors.append(f"{name}: unknown unit code(s) " + ", ".join(c for c in codes if c not in codes_ok))
            elif any(a == b for a, b in zip(codes, codes[1:])):
                errors.append(f"{name}: the same unit can't appear twice in a row.")
            else:
                parsed[name] = codes
        if not parsed and not errors:
            errors.append("Keep at least one request type.")
        if errors:
            for e in errors:
                messages.error(request, e)
            return page(request, "settings.html", "settings", status=400, cfg={**cfg, "hr_scope": scope,
                        "sod_creator": bool(request.POST.get("sod_creator")), "sod_earlier": bool(request.POST.get("sod_earlier")), **nums},
                        scopes=HR_SCOPES, types_text=text)
        db().org.update_one({"_id": "org"}, {"$set": {"settings": {
            "hr_scope": scope, "sod_creator": bool(request.POST.get("sod_creator")),
            "sod_earlier": bool(request.POST.get("sod_earlier")), **nums}, "request_types": parsed}}, upsert=True)
        audit(request, "settings_saved", scope)
        messages.success(request, "Settings saved. They apply immediately.")
        return redirect("settings")
    return page(request, "settings.html", "settings", cfg=cfg, scopes=HR_SCOPES, types_text=text)


def create_employee(request, data):
    """HR creates the employment record: work ID, work email and one-time login code. Used by hiring and recruitment."""
    work_id, temp = f"FEW-{next_seq('work_id'):04d}", temp_password()
    email = _work_email(data["first_name"], data["last_name"])
    db().staff.insert_one({**data, "email": email, "work_id": work_id, "role": STAFF, "unit_id": None,
                           "hire_date": data["contract_start"], "status": "Active", "pwv": 0, "must_change": True,
                           "password": make_password(temp), "created": now_iso(), "created_by": request.session["name"]})
    audit(request, "employee_hired", f"{email} {work_id}")
    head = dept_head_id(data["department"])
    notify([head], f"New employee: {data['name']}", f"{data['position']} joined your department. Place them into a unit.",
           "/departments/" + data["department"] + "/")
    mail.employee_credentials(data, work_id, email, temp)
    mgr = db().staff.find_one({"_id": oid(head)}) if head else None
    dept = db().departments.find_one({"code": data["department"]})
    if mgr and dept:
        mail.manager_new_member(mgr, data, dept["name"])
    return email, work_id, temp
