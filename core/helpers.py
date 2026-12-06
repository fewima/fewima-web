"""Shared helpers: sessions, access control, audit, notifications, error pages."""
import functools
import hashlib
import logging
import re
import secrets
import string
import time
from datetime import datetime, timezone

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.utils.html import escape
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from pymongo import ReturnDocument
from pymongo.errors import PyMongoError

from .db import db, oid
from .policy import HR_CODE, HOD, REQUEST_TYPES, ROLE_LABEL, ROLES, STAFF, SUPER_ADMIN, UNIT_HEAD

log = logging.getLogger("fewima.security")

MONTH_RE = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
NAME_RE = re.compile(r"[^<>{}$\\]{2,100}")
CODE_RE = re.compile(r"[A-Z0-9-]{2,12}")
MAX_LOGIN_FAILS, IP_LOGIN_FAILS, LOGIN_WINDOW = 5, 25, 15 * 60
IDLE_SECONDS = getattr(settings, "SESSION_IDLE_SECONDS", 30 * 60)
ABSOLUTE_SECONDS = getattr(settings, "SESSION_ABSOLUTE_SECONDS", 8 * 3600)
MAX_PASSWORD_LEN = 128
WEAK_FRAGMENTS = ("password", "123456", "qwerty", "letmein", "welcome", "admin", "iloveyou")
DUMMY_HASH = make_password("timing-equaliser-not-a-real-password")
DB_DOWN_MSG = "Something went wrong on our side and nothing was changed. Please try again in a moment."


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


# ---------- error pages ----------
def _error_page(request, status, title, message):
    try:
        return render(request, "error.html", {"status": status, "title": title, "message": message}, status=status)
    except Exception:
        return HttpResponse(f"<h1>{status} · {escape(title)}</h1><p>{escape(message)}</p>", status=status)


def error_400(request, exception=None):
    return _error_page(request, 400, "Bad request", "We couldn't understand that request.")


def error_403(request, exception=None):
    return _error_page(request, 403, "Access denied", "You don't have permission to view this page.")


def error_404(request, exception=None):
    return _error_page(request, 404, "Page not found", "The page or record doesn't exist, or you may not have access to it.")


def error_500(request):
    return _error_page(request, 500, "Something went wrong", "An unexpected error occurred and was logged.")


def csrf_failed(request, reason=""):
    return _error_page(request, 403, "Form expired", "Your form expired for security reasons. Refresh the page and try again.")


def flash_form_errors(request, form):
    for field, errs in form.errors.items():
        fld = form.fields.get(field)
        label = f"{fld.label or field}: " if fld and field != "__all__" else ""
        for e in errs:
            messages.error(request, f"{label}{e}")


def form_feedback(request, form):
    if request.method == "POST" and form.errors:
        flash_form_errors(request, form)
        return 400
    return 200


def db_safe(view):
    @functools.wraps(view)
    def wrapper(request, *a, **k):
        try:
            return view(request, *a, **k)
        except PyMongoError:
            log.exception("database error in %s", view.__name__)
            if request.method == "POST":
                messages.error(request, DB_DOWN_MSG)
                return redirect("dashboard" if request.session.get("uid") else "landing")
            return _error_page(request, 503, "Service unavailable", "We can't reach the database right now.")
    return wrapper


# ---------- generic helpers ----------
def client_ip(request):
    return request.META.get("REMOTE_ADDR", "0.0.0.0")


def clean_email(raw):
    v = raw.strip().lower() if isinstance(raw, str) else ""
    if not v or len(v) > 254:
        return ""
    try:
        validate_email(v)
    except ValidationError:
        return ""
    return v


def get_oid(pk):
    try:
        return oid(pk)
    except Exception:
        raise Http404


def safe_redirect(request, target, default):
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                                  require_https=request.is_secure()):
        return redirect(target)
    return redirect(default)


def password_problems(pw, email="", name=""):
    out = []
    if len(pw) < 8:
        out.append("Password must be at least 8 characters.")
    if len(pw) > MAX_PASSWORD_LEN:
        out.append(f"Password must be at most {MAX_PASSWORD_LEN} characters.")
    if not re.search(r"[a-z]", pw):
        out.append("Add a lowercase letter.")
    if not re.search(r"[A-Z]", pw):
        out.append("Add an uppercase letter.")
    if not re.search(r"\d", pw):
        out.append("Add a number.")
    if not re.search(r"[^\w\s]", pw):
        out.append("Add a symbol (e.g. ! @ # $).")
    low = pw.lower()
    local = email.split("@")[0].lower()
    if len(local) >= 4 and local in low:
        out.append("Password must not contain your email name.")
    if any(w in low for w in WEAK_FRAGMENTS):
        out.append("Password contains a very common word or pattern.")
    if name and any(len(p) >= 4 and p.lower() in low for p in name.split()):
        out.append("Password must not contain your name.")
    try:
        validate_password(pw)
    except ValidationError as e:
        out.extend(m for m in e.messages if m not in out)
    return out


def temp_password():
    """One-time login code issued by HR. The user must replace it at first sign-in."""
    rnd = secrets.SystemRandom()
    chars = [secrets.choice(string.ascii_uppercase), secrets.choice(string.ascii_lowercase),
             secrets.choice(string.digits), secrets.choice("!@#$%&*")]
    chars += [secrets.choice(string.ascii_letters + string.digits) for _ in range(8)]
    rnd.shuffle(chars)
    return "".join(chars)


def next_seq(name):
    return db().counters.find_one_and_update({"_id": name}, {"$inc": {"n": 1}}, upsert=True,
                                             return_document=ReturnDocument.AFTER)["n"]


# ---------- rate limiting (TTL collection) ----------
def _key(scope, ident):
    return f"{scope}:{hashlib.sha256(str(ident).encode()).hexdigest()}"


def rl_hit(scope, ident, limit, window):
    key, now, col = _key(scope, ident), time.time(), db().throttle
    r = col.find_one_and_update({"_id": key, "reset": {"$gt": now}}, {"$inc": {"n": 1}},
                                return_document=ReturnDocument.AFTER)
    if r is None:
        col.replace_one({"_id": key}, {"_id": key, "n": 1, "reset": now + window,
                                       "expires": datetime.fromtimestamp(now + window, tz=timezone.utc)}, upsert=True)
        return 1 > limit
    return r["n"] > limit


def rl_blocked(scope, ident, limit):
    r = db().throttle.find_one({"_id": _key(scope, ident), "reset": {"$gt": time.time()}})
    return bool(r and r["n"] >= limit)


def rl_clear(scope, ident):
    db().throttle.delete_one({"_id": _key(scope, ident)})


# ---------- audit & notifications ----------
def audit(request, action, target="", actor=None):
    try:
        db().audit_log.insert_one({"time": now_iso(), "actor": actor or request.session.get("email", ""),
                                   "role": request.session.get("role", ""), "ip": client_ip(request),
                                   "action": action, "target": str(target)[:300]})
    except Exception:
        log.exception("audit write failed")


def notify(uids, title, body="", link=""):
    uids = sorted({str(u) for u in uids if u})
    if uids:
        now = now_iso()
        db().notifications.insert_many([{"to_uid": u, "title": title, "body": body, "link": link,
                                         "created": now, "read": False} for u in uids])


def unit_member_ids(unit_id):
    return [str(s["_id"]) for s in db().staff.find({"unit_id": str(unit_id), "status": "Active"}, {"_id": 1})]


def dept_head_id(code):
    d = db().departments.find_one({"code": code}, {"head_id": 1})
    return (d or {}).get("head_id", "")


def super_admin_ids():
    return [str(s["_id"]) for s in db().staff.find({"role": SUPER_ADMIN, "status": "Active"}, {"_id": 1})]


# ---------- schema ----------
_ready = False


def ensure_indexes():
    global _ready
    if _ready:
        return
    d = db()
    d.staff.create_index("email", unique=True)
    d.staff.create_index("work_id", unique=True, sparse=True)
    d.departments.create_index("code", unique=True)
    d.units.create_index("code", unique=True)
    d.requests.create_index("ref", unique=True)
    d.requests.create_index("unit_ids")
    d.requests.create_index("current_unit_id")
    d.notifications.create_index([("to_uid", 1), ("read", 1)])
    d.audit_log.create_index("time")
    d.attendance.create_index([("uid", 1), ("date", 1)], unique=True)
    d.payroll.create_index([("month", 1), ("uid", 1)], unique=True)
    d.candidates.create_index("email")
    d.throttle.create_index("expires", expireAfterSeconds=0)
    _ready = True


def needs_setup():
    return db().staff.count_documents({}) == 0


def org_name():
    o = db().org.find_one({"_id": "org"})
    return o["name"] if o else getattr(settings, "ORG_NAME", "Fewima")


DEFAULT_SETTINGS = {"hr_scope": "all", "sod_creator": True, "sod_earlier": True,
                    "pension_pct": 8.0, "tax_pct": 7.5, "late_grace": 15}
HR_SCOPES = (("all", "All HR department staff"), ("leads", "HR head and HR unit heads only"), ("head", "Head of HR only"))


def get_settings():
    """Decisions the Super Administrator can change under Settings."""
    o = db().org.find_one({"_id": "org"}) or {}
    return {**DEFAULT_SETTINGS, **o.get("settings", {})}


def get_request_types():
    o = db().org.find_one({"_id": "org"}) or {}
    return o.get("request_types") or REQUEST_TYPES


# ---------- sessions & access ----------
def current_user(request):
    """Re-validated against the database on EVERY request, so role changes, resets and exits apply immediately."""
    uid = request.session.get("uid")
    if not uid:
        return None
    now = int(time.time())
    if (now - request.session.get("last_seen", now) > IDLE_SECONDS or
            now - request.session.get("login_at", now) > ABSOLUTE_SECONDS):
        request.session.flush()
        messages.info(request, "Your session expired. Please sign in again.")
        return None
    try:
        u = db().staff.find_one({"_id": oid(uid)})
    except PyMongoError:
        raise
    except Exception:
        u = None
    if not u or u.get("pwv", 0) != request.session.get("pwv", 0) or u.get("status") == "Terminated":
        request.session.flush()
        messages.warning(request, "You've been signed out. Please sign in again.")
        return None
    u["role"] = u.get("role") if u.get("role") in ROLES else STAFF
    request.session.update({"last_seen": now, "role": u["role"], "name": u["name"], "email": u["email"]})
    return u


def login_required(view):
    cached = never_cache(view)

    @functools.wraps(view)
    def wrapper(request, *a, **k):
        u = current_user(request)
        if not u:
            return redirect("login")
        request.hr_user, request.role = u, u["role"]
        request.dept, request.unit = u.get("department") or "", u.get("unit_id") or ""
        name = getattr(request.resolver_match, "url_name", "")
        if u.get("must_change") and name not in ("password", "logout"):
            messages.warning(request, "Please replace your temporary password before continuing.")
            return redirect("password")
        return cached(request, *a, **k)
    return db_safe(wrapper)


def role_required(*allowed):
    def deco(view):
        @login_required
        @functools.wraps(view)
        def wrapper(request, *a, **k):
            if request.role not in allowed:
                audit(request, "access_denied", request.path)
                messages.error(request, "You don't have permission to do that.")
                return redirect("dashboard")
            return view(request, *a, **k)
        return wrapper
    return deco


def deny(request, msg="You don't have permission to do that.", to="dashboard"):
    audit(request, "access_denied", request.path)
    messages.error(request, msg)
    return redirect(to)


# permission predicates ------------------------------------------------------
def is_sa(r):
    return r.role == SUPER_ADMIN


def is_hr(r):
    """HR department personnel (and the Super Administrator) are in charge of employment."""
    if is_sa(r):
        return True
    if r.dept != HR_CODE:
        return False
    scope = get_settings()["hr_scope"]
    if scope == "head":
        return r.role == HOD
    if scope == "leads":
        return r.role in (HOD, UNIT_HEAD)
    return True


def is_hod(r, code=None):
    return r.role == HOD and (code is None or r.dept == code)


def can_manage_dept(r, code):
    return is_sa(r) or is_hod(r, code)


PAYROLL_UNIT = "FIN-PAY"


def can_payroll(r):
    """Super Admin, the Finance head, and members of the Payroll & Staff Payments unit."""
    if is_sa(r):
        return True
    if r.dept != "FIN":
        return False
    if r.role == HOD:
        return True
    u = db().units.find_one({"code": PAYROLL_UNIT}, {"_id": 1})
    return bool(u and r.unit == str(u["_id"]))


def can_approve_payroll(r):
    return is_sa(r) or is_hod(r, "FIN")


def pending_interviews(uid):
    return db().candidates.count_documents({"stage": "Interview", "interview.approvers": {"$elemMatch": {"uid": uid, "decision": ""}}})


def is_unit_head(r, unit_id):
    return r.role == UNIT_HEAD and r.unit == str(unit_id)


def can_see_stats(r):
    return r.role in (SUPER_ADMIN, HOD, UNIT_HEAD)


def page(request, template, nav="", status=200, **ctx):
    u = request.hr_user
    dep = db().departments.find_one({"code": request.dept}) if request.dept else None
    unit = None
    if request.unit:
        try:
            unit = db().units.find_one({"_id": oid(request.unit)})
        except Exception:
            unit = None
    ctx.update(
        nav=nav, org_name=org_name(), role=request.role, role_label=ROLE_LABEL[request.role],
        me={"name": u["name"], "email": u["email"], "work_id": u.get("work_id", ""),
            "dept": dep["name"] if dep else "", "dept_code": request.dept,
            "unit": unit["name"] if unit else "", "unit_id": request.unit},
        can_payroll=can_payroll(request), can_recruit=is_hr(request) or pending_interviews(str(u["_id"])) > 0,
        is_sa=is_sa(request), is_hr=is_hr(request), is_hod=request.role == HOD,
        is_unit_head=request.role == UNIT_HEAD, can_stats=can_see_stats(request),
        unread=db().notifications.count_documents({"to_uid": str(u["_id"]), "read": False}),
        currency=getattr(settings, "CURRENCY", "₦"))
    return render(request, template, ctx, status=status)
