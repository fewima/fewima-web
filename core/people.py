"""Attendance, recruitment and payroll.

Attendance  : everyone clocks in/out; unit heads, HODs and HR see their scope; late = after shift start + grace.
Recruitment : HR creates the candidate (CV), schedules an interview with TWO different approvers who each decide and
              comment; a candidate can be hired only when both recommend. Hiring creates the employee (work ID, email, login).
Payroll     : Finance Payroll unit generates a draft; the Finance head (or Super Admin) finalises it, never the same person
              who generated it (unless Super Admin). Employees then see their payslip.
"""
import re
from datetime import date, datetime

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect
from django.views.decorators.http import require_POST
from pymongo.errors import DuplicateKeyError

from .helpers import (MONTH_RE, NAME_RE, audit, can_approve_payroll, can_payroll, clean_email, deny, form_feedback,
                   get_oid, get_settings, is_hr, is_sa, login_required, notify, now_iso, page)
from .db import clean, db, oid
from .exports import xlsx_response
from .forms import CandidateForm, DecisionForm, InterviewForm
from .orgviews import create_employee
from .policy import HOD, STAFF, SUPER_ADMIN, UNIT_HEAD
from .stats import month_str


# =============================================================== attendance
def is_late(check_in, shift, grace):
    if not check_in or not re.fullmatch(r"\d\d:\d\d", shift or ""):
        return False                                           # rotational shifts are never marked late
    sh, sm = map(int, shift.split(":"))
    ch, cm = map(int, check_in.split(":"))
    return ch * 60 + cm > sh * 60 + sm + grace


def _scope(request):
    """(attendance filter, staff filter or None when the user only sees themselves)."""
    uid = str(request.hr_user["_id"])
    if is_sa(request) or is_hr(request):
        return {}, {}
    if request.role == HOD:
        return {"department": request.dept}, {"department": request.dept}
    if request.role == UNIT_HEAD and request.unit:
        return {"unit_id": request.unit}, {"unit_id": request.unit}
    return {"uid": uid}, None


@login_required
def attendance(request):
    today = date.today().isoformat()
    try:
        day = date.fromisoformat(request.GET.get("date", "")).isoformat() if request.GET.get("date") else today
    except ValueError:
        day = today
        messages.warning(request, "That date wasn't valid, so today is shown.")
    uid, grace = str(request.hr_user["_id"]), get_settings()["late_grace"]
    att_f, staff_f = _scope(request)
    rows = []
    for a in db().attendance.find({"date": day, **att_f}).sort("check_in", 1).limit(2000):
        a["late"] = is_late(a.get("check_in"), a.get("shift"), grace)
        rows.append(clean(a))
    absent = []
    if staff_f is not None and day <= today and date.fromisoformat(day).weekday() < 5:
        present = {r["uid"] for r in rows}
        absent = [clean(s) for s in db().staff.find({**staff_f, "status": "Active", "role": {"$ne": SUPER_ADMIN}})
                  if str(s["_id"]) not in present]
    mine = db().attendance.find_one({"uid": uid, "date": today})
    return page(request, "attendance.html", "attendance", rows=rows, day=day, today=today, mine=clean(mine) if mine else None,
                absent=absent, team=staff_f is not None, n_late=sum(1 for r in rows if r["late"]), grace=grace,
                month_start=today[:8] + "01", shift=request.hr_user.get("shift_start", ""))


@login_required
@require_POST
def clock(request):
    u = request.hr_user
    uid, now, today = str(u["_id"]), datetime.now().strftime("%H:%M"), date.today().isoformat()
    rec = db().attendance.find_one({"uid": uid, "date": today})
    if not rec:
        try:
            db().attendance.insert_one({"uid": uid, "email": u["email"], "name": u["name"], "date": today, "check_in": now,
                                        "check_out": None, "department": u.get("department", ""), "unit_id": u.get("unit_id"),
                                        "shift": u.get("shift_start", "")})
            late = is_late(now, u.get("shift_start", ""), get_settings()["late_grace"])
            messages.success(request, f"Clocked in at {now}." + (" You are marked late." if late else ""))
        except DuplicateKeyError:
            messages.info(request, "You're already clocked in.")
    elif not rec.get("check_out"):
        res = db().attendance.update_one({"_id": rec["_id"], "check_out": None}, {"$set": {"check_out": now}})
        messages.success(request, f"Clocked out at {now}.") if res.modified_count else messages.info(request, "Already clocked out.")
    else:
        messages.info(request, "You've already completed today's attendance.")
    return redirect("attendance")


def _day(raw, default):
    try:
        return date.fromisoformat(raw).isoformat()
    except (TypeError, ValueError):
        return default


@login_required
def attendance_export(request):
    today = date.today()
    start, end = _day(request.GET.get("from"), today.replace(day=1).isoformat()), _day(request.GET.get("to"), today.isoformat())
    grace, (att_f, _s) = get_settings()["late_grace"], _scope(request)
    out = [[a["date"], a["name"], a["email"], a.get("department", ""), a.get("shift", ""), a.get("check_in") or "",
            a.get("check_out") or "", "Late" if is_late(a.get("check_in"), a.get("shift"), grace) else "On time"]
           for a in db().attendance.find({"date": {"$gte": start, "$lte": end}, **att_f}).sort([("date", 1), ("name", 1)]).limit(50000)]
    audit(request, "attendance_export", f"{start}..{end}")
    return xlsx_response(f"attendance_{start}_to_{end}.xlsx", ["Date", "Name", "Email", "Department", "Shift", "In", "Out", "Status"], out, "Attendance")


# =============================================================== recruitment
STAGES = ("Applied", "Interview", "Hired", "Rejected")


def _my_interviews(uid):
    return clean(list(db().candidates.find({"stage": "Interview", "interview.approvers": {"$elemMatch": {"uid": uid, "decision": ""}}})))


@login_required
def recruitment(request):
    uid = str(request.hr_user["_id"])
    mine = _my_interviews(uid)
    if not is_hr(request):
        if not mine:
            return deny(request, "Recruitment is managed by HR.")
        return page(request, "recruitment.html", "recruitment", rows=[], mine=mine, stage="", tabs=[], hr=False)
    stage = request.GET.get("stage", "")
    f = {"stage": stage} if stage in STAGES else {}
    rows = clean(list(db().candidates.find(f).sort("created", -1).limit(500)))
    return page(request, "recruitment.html", "recruitment", rows=rows, mine=mine, stage=stage, tabs=["", *STAGES], hr=True)


@login_required
def candidate_add(request):
    if not is_hr(request):
        return deny(request, to="dashboard")
    form = CandidateForm(request.POST or None)
    form.fields["department"].choices = [(d["code"], d["name"]) for d in db().departments.find().sort("name", 1)]
    if request.method == "POST" and form.is_valid():
        c = {k: (v.strip() if isinstance(v, str) else v) for k, v in form.cleaned_data.items()}
        email = clean_email(c["email"])
        for k in ("first_name", "last_name", "position"):
            if not NAME_RE.fullmatch(c[k]):
                form.add_error(k, "Remove special symbols.")
        if not email:
            form.add_error("email", "Enter a valid email address.")
        elif db().candidates.find_one({"email": email, "stage": {"$in": ["Applied", "Interview"]}}):
            form.add_error("email", "This candidate is already in the pipeline (duplicate check).")
        elif db().staff.find_one({"personal_email": email}) or db().staff.find_one({"email": email}):
            form.add_error("email", "An employee with this email already exists.")
        if not form.errors:
            rid = db().candidates.insert_one({**c, "email": email, "expected_salary": float(c["expected_salary"]),
                                              "stage": "Applied", "interview": None, "created": now_iso(),
                                              "created_by": request.session["name"]}).inserted_id
            audit(request, "candidate_created", email)
            messages.success(request, f"{c['first_name']} {c['last_name']} was added. Next: schedule the interview.")
            return redirect("candidate_detail", pk=str(rid))
    return page(request, "form.html", "recruitment", status=form_feedback(request, form), form=form, back="recruitment",
                title="New candidate (CV)", save="Create candidate")


@login_required
def candidate_detail(request, pk):
    c = db().candidates.find_one({"_id": get_oid(pk)})
    uid = str(request.hr_user["_id"])
    appr = (c or {}).get("interview") and [a for a in c["interview"]["approvers"] if a["uid"] == uid]
    if not c or not (is_hr(request) or appr):
        raise Http404
    my_turn = bool(appr and appr[0]["decision"] == "" and c["stage"] == "Interview")
    ok_hire = bool(c.get("interview") and c["interview"]["outcome"] == "Recommended" and c["stage"] == "Interview")
    return page(request, "candidate_detail.html", "recruitment", c=clean(c), hr=is_hr(request), my_turn=my_turn, ok_hire=ok_hire)


@login_required
def interview_create(request, pk):
    c = db().candidates.find_one({"_id": get_oid(pk)})
    if not is_hr(request):
        return deny(request, to="dashboard")
    if not c or c["stage"] not in ("Applied", "Interview"):
        raise Http404
    people = list(db().staff.find({"status": "Active"}).sort("first_name", 1))
    choices = [("", "Choose…")] + [(str(p["_id"]), f"{p['name']} ({p.get('position', '')})") for p in people]
    form = InterviewForm(request.POST or None)
    form.fields["approver_1"].choices = form.fields["approver_2"].choices = choices
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        a1, a2 = d["approver_1"], d["approver_2"]
        if not a1 or not a2:
            form.add_error(None, "Choose both approvers.")
        elif a1 == a2:
            form.add_error("approver_2", "The two approvers must be different people.")
        elif d["date"] < date.today():
            form.add_error("date", "The interview date can't be in the past.")
        if not form.errors:
            names = {str(p["_id"]): p["name"] for p in people}
            appr = [{"uid": u, "name": names[u], "decision": "", "score": None, "comment": "", "at": ""} for u in (a1, a2)]
            db().candidates.update_one({"_id": c["_id"]}, {"$set": {"stage": "Interview", "interview": {
                "date": d["date"].isoformat(), "approvers": appr, "outcome": "Pending", "created_by": request.session["name"]}}})
            notify([a1, a2], f"Interview to assess: {c['first_name']} {c['last_name']}",
                   f"{c['position']} on {d['date']}. Record your decision and comment.", f"/recruitment/{pk}/")
            audit(request, "interview_scheduled", c["email"])
            messages.success(request, "Interview scheduled. Both approvers were notified on their dashboards.")
            return redirect("candidate_detail", pk=pk)
    return page(request, "form.html", "recruitment", status=form_feedback(request, form), form=form, back="candidate_detail",
                back_arg=pk, title=f"Interview: {c['first_name']} {c['last_name']}", save="Schedule interview",
                note="Two different approvers each give a decision and a comment. A candidate can only be hired when both recommend.")


@login_required
def interview_decide(request, pk):
    c = db().candidates.find_one({"_id": get_oid(pk)})
    uid = str(request.hr_user["_id"])
    if not c or c["stage"] != "Interview" or not c.get("interview"):
        raise Http404
    idx = next((i for i, a in enumerate(c["interview"]["approvers"]) if a["uid"] == uid), None)
    if idx is None:
        raise Http404
    if c["interview"]["approvers"][idx]["decision"]:
        messages.info(request, "You already submitted your decision.")
        return redirect("candidate_detail", pk=pk)
    form = DecisionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        appr = c["interview"]["approvers"]
        appr[idx].update(decision=d["decision"], score=d["score"], comment=d["comment"].strip(), at=now_iso())
        decs = [a["decision"] for a in appr]
        outcome = "Pending" if "" in decs else ("Rejected" if "Rejected" in decs else ("On hold" if "On hold" in decs else "Recommended"))
        db().candidates.update_one({"_id": c["_id"]}, {"$set": {"interview.approvers": appr, "interview.outcome": outcome}})
        audit(request, "interview_decision", f"{c['email']} {d['decision']}")
        if outcome != "Pending":
            hr_ids = [str(s["_id"]) for s in db().staff.find({"department": "HR", "status": "Active"}, {"_id": 1})]
            notify(hr_ids, f"Interview outcome: {c['first_name']} {c['last_name']}", f"Both approvers have decided: {outcome}.", f"/recruitment/{pk}/")
        messages.success(request, "Your decision was recorded.")
        return redirect("candidate_detail", pk=pk)
    return page(request, "form.html", "recruitment", status=form_feedback(request, form), form=form, back="candidate_detail",
                back_arg=pk, title=f"Your assessment: {c['first_name']} {c['last_name']}", save="Submit decision")


@login_required
@require_POST
def candidate_decide(request, pk, action):
    c = db().candidates.find_one({"_id": get_oid(pk)})
    if not is_hr(request):
        return deny(request)
    if not c or action not in ("hire", "reject") or c["stage"] not in ("Applied", "Interview"):
        raise Http404
    if action == "reject":
        db().candidates.update_one({"_id": c["_id"]}, {"$set": {"stage": "Rejected", "decided_by": request.session["name"], "decided_at": now_iso()}})
        audit(request, "candidate_rejected", c["email"])
        messages.success(request, "Candidate rejected.")
        return redirect("recruitment")
    if not (c.get("interview") and c["interview"]["outcome"] == "Recommended"):
        messages.error(request, "Both interview approvers must recommend the candidate before hiring.")
        return redirect("candidate_detail", pk=pk)
    claim = db().candidates.update_one({"_id": c["_id"], "stage": "Interview"}, {"$set": {"stage": "Hired", "decided_by": request.session["name"], "decided_at": now_iso()}})
    if not claim.modified_count:
        return redirect("recruitment")
    data = {"first_name": c["first_name"], "last_name": c["last_name"], "name": f"{c['first_name']} {c['last_name']}",
            "personal_email": c["email"], "phone": c.get("phone", ""), "department": c["department"], "position": c["position"],
            "grade": "", "employment_type": "Full-time", "contract_start": date.today().isoformat(), "contract_end": "",
            "shift_start": "09:00", "salary": c["expected_salary"], "currency": c["currency"]}
    email, work_id, temp = create_employee(request, data)
    db().candidates.update_one({"_id": c["_id"]}, {"$set": {"work_id": work_id}})
    audit(request, "candidate_hired", f"{c['email']} {work_id}")
    return page(request, "employee_credentials.html", "recruitment", emp=data, work_id=work_id, login_email=email, temp=temp,
                title="Candidate hired. Review contract details under Employees.")


# =============================================================== payroll
def build_payslip(emp, month, allowance=0.0, deduction=0.0, note=""):
    cfg = get_settings()
    basic = float(emp.get("salary", 0))
    gross = round(basic + allowance, 2)
    pension, tax = round(basic * cfg["pension_pct"] / 100, 2), round(gross * cfg["tax_pct"] / 100, 2)
    return {"month": month, "uid": str(emp["_id"]), "email": emp["email"], "name": emp["name"], "work_id": emp.get("work_id", ""),
            "department": emp.get("department", ""), "position": emp.get("position", ""), "currency": emp.get("currency", "NGN"),
            "basic": basic, "allowance": allowance, "other_deduction": deduction, "note": note, "gross": gross,
            "pension": pension, "tax": tax, "net": round(gross - pension - tax - deduction, 2)}


def _m(request):
    m = request.GET.get("month", request.POST.get("month", ""))
    return m if MONTH_RE.fullmatch(m) else month_str()


@login_required
def payroll(request):
    if not can_payroll(request):
        return deny(request, "Payroll is limited to Finance Payroll staff.")
    month = _m(request)
    rows = clean(list(db().payroll.find({"month": month}).sort("name", 1)))
    tot = {}
    for r in rows:
        t = tot.setdefault(r["currency"], {"currency": r["currency"], "n": 0, "basic": 0, "gross": 0, "pension": 0, "tax": 0, "net": 0})
        t["n"] += 1
        for k in ("basic", "gross", "pension", "tax", "net"):
            t[k] += r[k]
    final = bool(rows) and all(r["status"] == "Final" for r in rows)
    return page(request, "payroll.html", "payroll", rows=rows, month=month, totals=list(tot.values()), final=final,
                can_approve=can_approve_payroll(request), drafts=sum(1 for r in rows if r["status"] == "Draft"))


@login_required
@require_POST
def payroll_run(request):
    if not can_payroll(request):
        return deny(request)
    month = _m(request)
    if db().payroll.find_one({"month": month, "status": "Final"}):
        messages.error(request, f"Payroll for {month} is already finalised.")
        return redirect(f"/payroll/?month={month}")
    now, n, ids = now_iso(), 0, []
    for emp in db().staff.find({"status": "Active", "salary": {"$gt": 0}}):
        old = db().payroll.find_one({"month": month, "uid": str(emp["_id"])}) or {}
        slip = build_payslip(emp, month, old.get("allowance", 0.0), old.get("other_deduction", 0.0), old.get("note", ""))
        db().payroll.update_one({"month": month, "uid": slip["uid"]}, {"$set": {
            **slip, "status": "Draft", "generated_by": request.session["name"], "generated_by_uid": str(request.hr_user["_id"]), "generated_at": now}}, upsert=True)
        ids.append(slip["uid"])
        n += 1
    db().payroll.delete_many({"month": month, "status": "Draft", "uid": {"$nin": ids}})
    audit(request, "payroll_generated", f"{month} ({n})")
    messages.success(request, f"Draft payroll for {month} generated for {n} employees. The Finance head must finalise it.")
    return redirect(f"/payroll/?month={month}")


@login_required
@require_POST
def payroll_adjust(request, pk):
    if not can_payroll(request):
        return deny(request)
    s = db().payroll.find_one({"_id": get_oid(pk)})
    if not s or s["status"] != "Draft":
        raise Http404
    try:
        allow, ded = float(request.POST.get("allowance") or 0), float(request.POST.get("deduction") or 0)
        if min(allow, ded) < 0 or max(allow, ded) > 1e9:
            raise ValueError
    except ValueError:
        messages.error(request, "Enter valid amounts (zero or more).")
        return redirect(f"/payroll/?month={s['month']}")
    emp = db().staff.find_one({"_id": oid(s["uid"])})
    slip = build_payslip(emp, s["month"], allow, ded, request.POST.get("note", "").strip()[:200])
    db().payroll.update_one({"_id": s["_id"]}, {"$set": slip})
    audit(request, "payroll_adjusted", f"{s['email']} {s['month']}")
    messages.success(request, f"Adjustment saved for {s['name']}.")
    return redirect(f"/payroll/?month={s['month']}")


@login_required
@require_POST
def payroll_finalize(request):
    if not can_approve_payroll(request):
        return deny(request, "Only the Finance head or Super Administrator can finalise payroll.", "payroll")
    month = _m(request)
    drafts = list(db().payroll.find({"month": month, "status": "Draft"}))
    if not drafts:
        messages.error(request, "There is no draft payroll to finalise.")
    elif not is_sa(request) and any(d.get("generated_by_uid") == str(request.hr_user["_id"]) for d in drafts):
        messages.error(request, "Segregation of duties: payroll can't be finalised by the person who generated it.")
    else:
        db().payroll.update_many({"month": month, "status": "Draft"}, {"$set": {"status": "Final", "finalized_by": request.session["name"], "finalized_at": now_iso()}})
        notify([d["uid"] for d in drafts], f"Your {month} payslip is ready", "You can view and print it under Payslips.", "/payslips/")
        audit(request, "payroll_finalized", f"{month} ({len(drafts)})")
        messages.success(request, f"Payroll for {month} is final. Payslips are now visible to employees.")
    return redirect(f"/payroll/?month={month}")


@login_required
def payroll_export(request):
    if not can_payroll(request):
        return deny(request)
    month = _m(request)
    out = [[r.get("work_id", ""), r["name"], r["department"], r["currency"], r["basic"], r["allowance"], r["gross"], r["pension"],
            r["tax"], r["other_deduction"], r["net"], r["status"]] for r in db().payroll.find({"month": month}).sort("name", 1)]
    audit(request, "payroll_export", month)
    return xlsx_response(f"payroll_{month}.xlsx", ["Work ID", "Name", "Department", "Currency", "Basic", "Allowance", "Gross", "Pension",
                                                  "Tax", "Other deduction", "Net", "Status"], out, "Payroll")


@login_required
def payslips(request):
    rows = clean(list(db().payroll.find({"uid": str(request.hr_user["_id"]), "status": "Final"}).sort("month", -1)))
    return page(request, "payslips.html", "payslips", rows=rows)


@login_required
def payslip(request, pk):
    s = db().payroll.find_one({"_id": get_oid(pk)})
    mine = s and s["uid"] == str(request.hr_user["_id"]) and s["status"] == "Final"
    if not s or not (mine or can_payroll(request)):
        raise Http404                                              # never reveal other people's payslips
    audit(request, "payslip_viewed", f"{s['email']} {s['month']}")
    return page(request, "payslip.html", "payslips", s=clean(s))
