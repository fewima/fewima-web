"""Public pages, authentication, dashboard, organisation chart, standards, notifications, audit."""
import time
from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.hashers import check_password, make_password
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from pymongo.errors import DuplicateKeyError, PyMongoError

from .helpers import *  # noqa: F401,F403  (helpers, decorators, predicates)
from .helpers import (_error_page, MAX_PASSWORD_LEN, DUMMY_HASH, IP_LOGIN_FAILS, LOGIN_WINDOW, MAX_LOGIN_FAILS)
from .db import clean, db, oid
from .forms import SetupForm
from .policy import GLOBAL_STANDARDS, HOD, ORG, ROLE_LABEL, STAFF, SUPER_ADMIN, UNIT_HEAD


# ---------- public ----------
def landing(request):
    if request.session.get("uid"):
        return redirect("dashboard")
    return render(request, "landing.html", {"org_name": getattr(settings, "ORG_NAME", "Fewima")})


# ---------- first run: create the Super Administrator ----------
@db_safe
def setup_view(request):
    ensure_indexes()
    if not needs_setup():
        return redirect("login")
    form = SetupForm(request.POST or None)
    if request.method == "POST":
        if rl_hit("setup-ip", client_ip(request), 10, 3600):
            messages.error(request, "Too many attempts. Try again later.")
            return render(request, "setup.html", {"form": form}, status=429)
        if form.is_valid():
            c = form.cleaned_data
            email, name = clean_email(c["email"]), c["name"].strip()
            if not email:
                form.add_error("email", "Enter a valid email address.")
            if not NAME_RE.fullmatch(name):
                form.add_error("name", "Enter your full name (2-100 characters, no special symbols).")
            for p in password_problems(c["password"], email, name):
                form.add_error("password", p)
            if not form.errors:
                try:
                    try:
                        db().meta.insert_one({"_id": "bootstrap"})       # atomic: only one first admin can ever win
                    except DuplicateKeyError:
                        if db().staff.count_documents({}):
                            return redirect("login")
                    parts = name.split()
                    db().org.replace_one({"_id": "org"}, {"_id": "org", "name": c["org_name"].strip()}, upsert=True)
                    db().staff.insert_one({
                        "first_name": parts[0], "last_name": " ".join(parts[1:]), "name": name, "email": email,
                        "work_id": f"FEW-{next_seq('work_id'):04d}", "role": SUPER_ADMIN, "department": "", "unit_id": None,
                        "position": "Super Administrator", "status": "Active", "pwv": 0, "must_change": False,
                        "password": make_password(c["password"]), "created": now_iso()})
                except DuplicateKeyError:
                    form.add_error(None, "That account already exists.")
                else:
                    audit(request, "setup_super_admin", email, actor=email)
                    messages.success(request, "Super Administrator created. Sign in to set up your departments.")
                    return redirect("login")
        return render(request, "setup.html", {"form": form}, status=form_feedback(request, form))
    return render(request, "setup.html", {"form": form})


# ---------- auth ----------
@db_safe
def login_view(request):
    if current_user(request):
        return redirect("dashboard")
    ensure_indexes()
    if needs_setup():
        return redirect("setup")
    ctx = {"email": "", "org_name": org_name()}
    if request.method == "POST":
        email = ctx["email"] = clean_email(request.POST.get("email"))
        password = request.POST.get("password", "")
        ip = client_ip(request)
        if not email or not password:
            messages.error(request, "Enter your work email and password.")
            return render(request, "login.html", ctx, status=400)
        if rl_blocked("login-ip", ip, IP_LOGIN_FAILS) or rl_blocked("login-email", email, MAX_LOGIN_FAILS):
            audit(request, "login_blocked", email, actor=email)
            messages.error(request, "Too many failed attempts. Please wait 15 minutes and try again.")
            return render(request, "login.html", ctx, status=429)
        u = db().staff.find_one({"email": email})
        ok = check_password(password[:MAX_PASSWORD_LEN], u["password"] if u else DUMMY_HASH)
        if u and ok and u.get("status") != "Terminated":
            rl_clear("login-email", email)
            request.session.cycle_key()
            now = int(time.time())
            request.session.update({"uid": str(u["_id"]), "name": u["name"], "email": u["email"],
                                    "role": u.get("role", STAFF), "pwv": u.get("pwv", 0),
                                    "login_at": now, "last_seen": now})
            audit(request, "login_ok", email, actor=email)
            return redirect("dashboard")
        rl_hit("login-ip", ip, IP_LOGIN_FAILS, LOGIN_WINDOW)
        rl_hit("login-email", email, MAX_LOGIN_FAILS, LOGIN_WINDOW)
        audit(request, "login_fail", email, actor=email)
        messages.error(request, "Email or password is incorrect.")
        return render(request, "login.html", ctx, status=401)
    return render(request, "login.html", ctx)


def logout_view(request):
    audit(request, "logout")
    request.session.flush()
    messages.success(request, "You've been signed out.")
    return redirect("landing")


@login_required
def password_change(request):
    status = 200
    if request.method == "POST":
        u, uid = request.hr_user, request.session["uid"]
        current, new, confirm = request.POST.get("current", ""), request.POST.get("new", ""), request.POST.get("confirm", "")
        if rl_blocked("pwchange", uid, 5):
            messages.error(request, "Too many failed attempts. Try again in 15 minutes.")
            status = 429
        elif not check_password(current[:MAX_PASSWORD_LEN], u["password"]):
            rl_hit("pwchange", uid, 5, LOGIN_WINDOW)
            messages.error(request, "Current password is incorrect.")
            status = 400
        elif confirm != new:
            messages.error(request, "New passwords do not match.")
            status = 400
        elif check_password(new[:MAX_PASSWORD_LEN], u["password"]):
            messages.error(request, "New password must be different from the current one.")
            status = 400
        elif (problems := password_problems(new, u["email"], u["name"])):
            for p in problems:
                messages.error(request, p)
            status = 400
        else:
            pwv = u.get("pwv", 0) + 1
            db().staff.update_one({"_id": u["_id"]}, {"$set": {"password": make_password(new), "pwv": pwv, "must_change": False}})
            request.session["pwv"] = pwv
            request.session.cycle_key()
            rl_clear("pwchange", uid)
            audit(request, "password_changed")
            messages.success(request, "Password updated. Other devices have been signed out.")
            return redirect("dashboard")
    return page(request, "password.html", "", status=status)


# ---------- dashboard ----------
@login_required
def dashboard(request):
    d, today = db(), date.today().isoformat()
    uid = str(request.hr_user["_id"])
    month = today[:7]
    open_f = {"status": "In progress"}
    if request.unit:
        queue_f = {**open_f, "current_unit_id": request.unit}
    elif request.role == HOD:
        queue_f = {**open_f, "current_dept": request.dept}
    elif request.role == SUPER_ADMIN:
        queue_f = dict(open_f)
    else:
        queue_f = {"_id": None}
    ctx = {
        "queue": clean(list(d.requests.find(queue_f).sort("created_at", 1).limit(8))),
        "queue_n": d.requests.count_documents(queue_f),
        "mine": clean(list(d.requests.find({"created_by": uid}).sort("created_at", -1).limit(6))),
        "my_open": d.requests.count_documents({"created_by": uid, **open_f}),
        "today": today,
    }
    if request.role == SUPER_ADMIN:
        rows = []
        for dp in d.departments.find().sort("name", 1):
            rows.append({**clean(dp), "units": d.units.count_documents({"dept": dp["code"]}),
                         "staff": d.staff.count_documents({"department": dp["code"], "status": "Active"}),
                         "open": d.requests.count_documents({**open_f, "current_dept": dp["code"]})})
        ctx.update(
            depts=rows, n_depts=len(rows), n_units=d.units.count_documents({}),
            n_staff=d.staff.count_documents({"status": "Active"}),
            n_open=d.requests.count_documents(open_f),
            n_done=d.requests.count_documents({"status": "Completed", "completed_at": {"$gte": month}}),
            n_overdue=d.requests.count_documents({**open_f, "due_date": {"$gt": "", "$lt": today}}),
            no_head=d.departments.count_documents({"head_id": ""}),
            empty_org=d.departments.count_documents({}) == 0)
    if request.role == HOD:
        units = []
        for u in d.units.find({"dept": request.dept}).sort("name", 1):
            units.append({**clean(u), "members": d.staff.count_documents({"unit_id": str(u["_id"]), "status": "Active"}),
                          "open": d.requests.count_documents({**open_f, "current_unit_id": str(u["_id"])})})
        ctx.update(units=units, unplaced=clean(list(d.staff.find(
            {"department": request.dept, "status": "Active", "unit_id": None, "role": STAFF}).limit(8))))
    if request.role in (UNIT_HEAD, STAFF) and request.unit:
        ctx["unit"] = clean(d.units.find_one({"_id": oid(request.unit)}))
        ctx["unit_members"] = d.staff.count_documents({"unit_id": request.unit, "status": "Active"})
    mine_iv = clean(list(d.candidates.find({"stage": "Interview", "interview.approvers": {"$elemMatch": {"uid": uid, "decision": ""}}})))
    ctx["interviews"] = mine_iv
    if is_hr(request):
        ctx["recent_hires"] = clean(list(d.staff.find({"status": "Active"}).sort("created", -1).limit(5)))
        ctx["unplaced_total"] = d.staff.count_documents({"status": "Active", "unit_id": None, "role": STAFF})
    return page(request, "dashboard.html", "dashboard", **ctx)


# ---------- organisation chart & standards ----------
@login_required
def org_chart(request):
    d = db()
    heads = {str(s["_id"]): s["name"] for s in d.staff.find({"role": {"$in": [HOD, UNIT_HEAD]}}, {"name": 1})}
    counts = {}
    for s in d.staff.find({"status": "Active"}, {"unit_id": 1, "department": 1}):
        counts[("u", s.get("unit_id"))] = counts.get(("u", s.get("unit_id")), 0) + 1
        counts[("d", s.get("department"))] = counts.get(("d", s.get("department")), 0) + 1
    units_by_dept = {}
    for u in d.units.find().sort("name", 1):
        units_by_dept.setdefault(u["dept"], []).append({**clean(u), "head": heads.get(u.get("head_id"), ""),
                                                         "n": counts.get(("u", str(u["_id"])), 0)})
    tree = [{**clean(dp), "head": heads.get(dp.get("head_id"), ""), "n": counts.get(("d", dp["code"]), 0),
             "units": units_by_dept.get(dp["code"], [])} for dp in d.departments.find().sort("name", 1)]
    sa = d.staff.find_one({"role": SUPER_ADMIN})
    return page(request, "org_chart.html", "org", tree=tree, sa_name=sa["name"] if sa else "")


@login_required
def standards(request):
    dept_std = {code: items for code, _n, _d, _u, items in ORG}
    deps = [{"code": dp["code"], "name": dp["name"], "items": dept_std.get(dp["code"], [])}
            for dp in db().departments.find().sort("name", 1) if dept_std.get(dp["code"])]
    return page(request, "standards.html", "standards", global_standards=GLOBAL_STANDARDS, deps=deps)


# ---------- notifications ----------
@login_required
def notifications(request):
    uid = str(request.hr_user["_id"])
    if request.method == "POST":
        db().notifications.update_many({"to_uid": uid, "read": False}, {"$set": {"read": True}})
        return redirect("notifications")
    rows = clean(list(db().notifications.find({"to_uid": uid}).sort("created", -1).limit(100)))
    return page(request, "notifications.html", "", rows=rows)


@login_required
def notification_go(request, pk):
    n = db().notifications.find_one({"_id": get_oid(pk), "to_uid": str(request.hr_user["_id"])})
    if not n:
        return redirect("notifications")
    db().notifications.update_one({"_id": n["_id"]}, {"$set": {"read": True}})
    return safe_redirect(request, n.get("link"), "notifications")


@role_required(SUPER_ADMIN)
def audit_view(request):
    rows = clean(list(db().audit_log.find().sort("time", -1).limit(300)))
    return page(request, "audit.html", "audit", rows=rows)
