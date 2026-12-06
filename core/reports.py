"""Statistics pages and the reporting chain: unit head -> head of department -> super administrator."""
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from . import stats
from .helpers import (MONTH_RE, audit, can_manage_dept, can_see_stats, deny, dept_head_id, form_feedback, get_oid, is_hod,
                   is_sa, is_unit_head, login_required, notify, now_iso, page, super_admin_ids)
from .db import clean, db, oid
from .exports import xlsx_response
from .forms import ReportForm
from .policy import HOD, SUPER_ADMIN, UNIT_HEAD

COLS = ["originated", "received", "completed", "pending", "overdue", "returned", "avg_hours", "on_time_pct"]
HEAD = ["Raised", "Received", "Completed", "Pending", "Overdue", "Returned", "Avg hours/step", "On-time %"]


def _month(request):
    m = request.GET.get("month", "")
    return m if MONTH_RE.fullmatch(m) else stats.month_str()


def _export(name, month, rows, first):
    out = [[r["name"], r.get("head", ""), r.get("staff", ""), *[r["m"][c] for c in COLS]] for r in rows]
    return xlsx_response(f"{name}_{month}.xlsx", [first, "Head", "Staff", *HEAD], out, "Statistics")


@login_required
def stats_home(request):
    if is_sa(request):
        return redirect("stats_org")
    if request.role == HOD:
        return redirect("stats_dept", code=request.dept)
    if request.role == UNIT_HEAD and request.unit:
        return redirect("stats_unit", pk=request.unit)
    return deny(request, "Statistics are available to unit heads, heads of department and the Super Administrator.")


@login_required
def stats_org(request):
    if not is_sa(request):
        return deny(request)
    month = _month(request)
    rows, by_status = stats.organisation_report(month)
    if request.GET.get("export") == "xlsx":
        audit(request, "stats_export", f"organisation {month}")
        return _export("organisation", month, rows, "Department")
    return page(request, "stats.html", "stats", level="Organisation", title="Organisation statistics", month=month,
                rows=rows, tot=stats.totals(rows), by_status=by_status, first="Department", cols=COLS, head=HEAD,
                sub="Every department rolled up for the Super Administrator.")


@login_required
def stats_dept(request, code):
    dept = db().departments.find_one({"code": code.upper()})
    if not dept:
        raise Http404
    if not can_manage_dept(request, dept["code"]):
        return deny(request)
    month = _month(request)
    rows, own, staff_n = stats.department_report(dept, month)
    if request.GET.get("export") == "xlsx":
        audit(request, "stats_export", f"{dept['code']} {month}")
        return _export(dept["code"], month, rows, "Unit")
    reports = clean(list(db().reports.find({"level": "unit", "dept": dept["code"], "period": month}).sort("submitted_at", -1)))
    return page(request, "stats.html", "stats", level="Department", title=f"{dept['name']}: statistics", month=month,
                rows=rows, tot=own, first="Unit", cols=COLS, head=HEAD, dept=clean(dept), staff_n=staff_n, unit_reports=reports,
                sub="Every unit in the department. Submit the monthly department report from the Reports page.",
                back_link="/stats/organisation/" if is_sa(request) else "")


@login_required
def stats_unit(request, pk):
    u = db().units.find_one({"_id": get_oid(pk)})
    if not u:
        raise Http404
    if not (can_manage_dept(request, u["dept"]) or is_unit_head(request, u["_id"])):
        return deny(request)
    month = _month(request)
    m = stats.unit_metrics(u["_id"], month)
    row = {"name": u["name"], "head": u.get("head_name", ""), "link": "", "m": m,
           "staff": db().staff.count_documents({"unit_id": str(u["_id"]), "status": "Active"})}
    if request.GET.get("export") == "xlsx":
        audit(request, "stats_export", f"{u['code']} {month}")
        return _export(u["code"], month, [row], "Unit")
    return page(request, "stats.html", "stats", level="Unit", title=f"{u['name']}: statistics", month=month, rows=[row],
                tot=m, first="Unit", cols=COLS, head=HEAD, unit=clean(u), people=m["people"],
                sub="Work received, treated and forwarded by this unit.",
                back_link=f"/stats/department/{u['dept']}/" if not is_unit_head(request, u["_id"]) else "")


# ---------------------------------------------------------------- narrative reports
def _scope_filter(request):
    if is_sa(request):
        return {}
    if request.role == HOD:
        return {"dept": request.dept}
    if request.role == UNIT_HEAD:
        return {"scope_id": request.unit, "level": "unit"}
    return {"_id": None}


@login_required
def reports_list(request):
    if not can_see_stats(request):
        return deny(request)
    rows = clean(list(db().reports.find(_scope_filter(request)).sort("submitted_at", -1).limit(200)))
    return page(request, "reports.html", "reports", rows=rows, can_submit=request.role in (HOD, UNIT_HEAD))


@login_required
def report_new(request):
    if request.role not in (HOD, UNIT_HEAD) or (request.role == UNIT_HEAD and not request.unit):
        return deny(request, "Only unit heads and heads of department submit reports.", "reports")
    form = ReportForm(request.POST or None, initial={"period": stats.month_str()})
    if request.role == UNIT_HEAD:
        scope = db().units.find_one({"_id": oid(request.unit)})
        level, scope_id, scope_name, dept = "unit", request.unit, scope["name"], scope["dept"]
    else:
        scope = db().departments.find_one({"code": request.dept})
        level, scope_id, scope_name, dept = "department", request.dept, scope["name"], request.dept
    if request.method == "POST" and form.is_valid():
        c = form.cleaned_data
        period = c["period"].strip()
        if not MONTH_RE.fullmatch(period):
            form.add_error("period", "Choose a valid month.")
        elif period > stats.month_str():
            form.add_error("period", "You can't report on a future month.")
        elif db().reports.find_one({"level": level, "scope_id": scope_id, "period": period}):
            form.add_error("period", "A report for this month was already submitted.")
        if not form.errors:
            m = stats.unit_metrics(scope_id, period) if level == "unit" else stats.dept_metrics(scope_id, period)
            rid = db().reports.insert_one({
                "level": level, "scope_id": scope_id, "scope_name": scope_name, "dept": dept, "period": period,
                "summary": c["summary"].strip(), "challenges": c.get("challenges", "").strip(), "plans": c.get("plans", "").strip(),
                "stats": stats.snapshot(m), "status": "Submitted", "submitted_by": str(request.hr_user["_id"]),
                "submitted_by_name": request.hr_user["name"], "submitted_at": now_iso()}).inserted_id
            audit(request, "report_submitted", f"{level} {scope_name} {period}")
            if level == "unit":
                head = dept_head_id(dept)
                to = [head] if head else super_admin_ids()
                to_name = "Head of Department"
            else:
                to, to_name = super_admin_ids(), "Super Administrator"
            notify(to, f"{scope_name} report for {period}", f"Submitted by {request.hr_user['name']}.", f"/reports/{rid}/")
            messages.success(request, f"Report submitted to the {to_name}.")
            return redirect("report_detail", pk=str(rid))
    return page(request, "form.html", "reports", status=form_feedback(request, form), form=form, back="reports",
                title=f"{scope_name}: monthly report", save="Submit report",
                note="The month's statistics are attached automatically.")


@login_required
def report_detail(request, pk):
    r = db().reports.find_one({"_id": get_oid(pk)})
    if not r or not (is_sa(request) or (request.role == HOD and r["dept"] == request.dept)
                     or (request.role == UNIT_HEAD and r["level"] == "unit" and r["scope_id"] == request.unit)):
        raise Http404
    can_ack = r["status"] == "Submitted" and ((r["level"] == "unit" and (is_sa(request) or is_hod(request, r["dept"])))
                                              or (r["level"] == "department" and is_sa(request)))
    return page(request, "report_detail.html", "reports", r=clean(r), can_ack=can_ack)


@login_required
@require_POST
def report_ack(request, pk):
    r = db().reports.find_one({"_id": get_oid(pk)})
    if not r:
        raise Http404
    allowed = (r["level"] == "unit" and (is_sa(request) or is_hod(request, r["dept"]))) or (r["level"] == "department" and is_sa(request))
    if not allowed:
        return deny(request, to="reports")
    db().reports.update_one({"_id": r["_id"], "status": "Submitted"}, {"$set": {
        "status": "Acknowledged", "ack_by": request.hr_user["name"], "ack_at": now_iso(),
        "ack_note": request.POST.get("note", "").strip()[:1000]}})
    notify([r["submitted_by"]], f"Report acknowledged: {r['scope_name']} {r['period']}",
           request.POST.get("note", "").strip()[:200], f"/reports/{pk}/")
    audit(request, "report_acknowledged", pk)
    messages.success(request, "Report acknowledged.")
    return redirect("report_detail", pk=pk)
