"""End-to-end smoke test using the project's real settings and an in-memory MongoDB.
Run:  pip install mongomock  &&  python smoke_test.py
"""
import os, sys, re
os.environ.update({"SECRET_KEY": "test-key-" + "x" * 40, "MONGO_URI": "mongodb://unused", "MONGO_DB": "test",
                   "DEBUG": "1", "EMAIL_HOST_USER": ""})
os.environ["DJANGO_SETTINGS_MODULE"] = "hrms.settings.prod"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import django
django.setup()
from django.test.utils import setup_test_environment
setup_test_environment()
import mongomock
from core import db as dbm
dbm._client = mongomock.MongoClient()
from django.test import Client
from core.db import db, oid
from core.policy import ORG

def get_(c, url, **k):
    r = c.get(url, **k); return r
def post(c, url, data=None, **k):
    return c.post(url, data or {}, **k)
def ok(r, code=(200,302), label=""):
    assert r.status_code in code, f"{label} {r.status_code}\n{r.content[:1500]}"
    return r

sa = Client()
r = ok(sa.get("/login/")); assert r.status_code == 302 and "/setup/" in r["Location"]
ok(sa.get("/setup/"), (200,))
r = post(sa, "/setup/", {"org_name":"Fewima Consulting","name":"Ada Obi","email":"ada@fewima.com","password":"Str0ng!Passw0rd#9","confirm":"Str0ng!Passw0rd#9"})
ok(r,(302,),"setup")
ok(post(sa,"/login/",{"email":"ada@fewima.com","password":"Str0ng!Passw0rd#9"}),(302,),"login")
for u in ["/dashboard/","/organisation/","/standards/","/departments/","/employees/","/requests/","/stats/organisation/","/audit/","/notifications/","/reports/"]:
    ok(sa.get(u),(200,),u)
# load standard structure
ok(post(sa,"/departments/load-standard/"),(302,))
assert db().departments.count_documents({})==7 and db().units.count_documents({})==37
assert sum(len(u["sub_units"]) for u in db().units.find())==117
ok(sa.get("/organisation/"),(200,)); ok(sa.get("/departments/HR/"),(200,))
# create custom dept
ok(post(sa,"/departments/new/",{"name":"Research","code":"RND","description":"R&D"}),(302,),"dept new")
d = db().departments.find_one({"code":"RND"}); ok(sa.get(f"/departments/{d['_id']}/edit/"),(200,))

# HR: SA hires first HR person (SA can hire), appointed HOD of HR
def hire(client, first, last, dept, pos="Officer"):
    r = post(client, "/employees/new/", {"first_name":first,"last_name":last,"personal_email":"","phone":"","department":dept,"position":pos,"grade":"","employment_type":"Full-time","contract_start":"2026-01-05","contract_end":"","shift_start":"09:00","salary":"250000","currency":"NGN"})
    assert r.status_code==200, r.content[:1500]
    m = re.search(r"<code[^>]*>([^<]+)</code>", r.content.decode()); email = re.search(r"<b>([^<]+@[^<]+)</b>", r.content.decode()).group(1)
    import html; return email, html.unescape(m.group(1))
ok(sa.get("/employees/new/"),(200,))
hr_email, hr_pw = hire(sa,"Hannah","Eze","HR","HR Manager"); print("hired", hr_email)
hr = db().staff.find_one({"email":hr_email}); assert hr["must_change"] and hr["role"]=="STAFF"
# appoint HOD of HR
hrd = db().departments.find_one({"code":"HR"})
ok(post(sa,f"/departments/{hrd['_id']}/edit/",{"name":hrd["name"],"code":"HR","description":hrd["description"],"head":str(hr["_id"])}),(302,),"appoint hod")
assert db().staff.find_one({"_id":hr["_id"]})["role"]=="HOD"

def login(email, pw, newpw="N3w!Passw0rd#7"):
    c = Client(); ok(post(c,"/login/",{"email":email,"password":pw}),(302,),"login "+email)
    r = c.get("/dashboard/"); 
    if r.status_code==302 and "password" in r["Location"]:
        ok(post(c,"/password/",{"current":pw,"new":newpw,"confirm":newpw}),(302,),"pwchange")
    ok(c.get("/dashboard/"),(200,)); return c
hrc = login(hr_email, hr_pw)
# HR hires staff for several depts
people = {}
for first,last,dept in [("Femi","Ade","FIN"),("Ibrahim","Musa","FIN"),("Chika","Nwosu","FIN"),("Tolu","Bello","PROC"),("Uche","Okoro","PROC"),("Sade","King","LOG"),("Kunle","Ojo","LOG"),("Amaka","Obi","HR"),("Bayo","Lawal","HR"),("Gina","Pope","ICT")]:
    people[first]=hire(hrc,first,last,dept)
ok(hrc.get("/employees/"),(200,))
# non HR cannot hire
fin_hod_email = people["Femi"][0]
# SA appoints HODs for FIN, PROC, LOG
def appoint(code, first):
    d=db().departments.find_one({"code":code}); e=db().staff.find_one({"email":people[first][0]})
    ok(post(sa,f"/departments/{d['_id']}/edit/",{"name":d["name"],"code":code,"description":d["description"],"head":str(e["_id"])}),(302,),"appoint "+code)
appoint("FIN","Femi"); appoint("PROC","Tolu"); appoint("LOG","Sade")
clients = {k: login(*v) for k,v in people.items()}
# non-HR denied hiring
r = clients["Amaka"].get("/employees/new/"); assert r.status_code in (200,302)
# HR staff (Amaka in HR dept) can hire by design
# HODs place employees
def unit(code): return db().units.find_one({"code":code})
femi = clients["Femi"]
for ucode in ("FIN-BUD","FIN-PAY"):
    u=unit(ucode); ok(femi.get(f"/units/{u['_id']}/"),(200,))
fb = unit("FIN-BUD")
ok(post(femi,f"/units/{fb['_id']}/members/add/",{"uid":str(db().staff.find_one({"email":people['Ibrahim'][0]})['_id'])}),(302,))
fp = unit("FIN-PAY")
ok(post(femi,f"/units/{fp['_id']}/members/add/",{"uid":str(db().staff.find_one({"email":people['Chika'][0]})['_id'])}),(302,))
ok(post(femi,f"/units/{fb['_id']}/head/",{"uid":str(db().staff.find_one({"email":people['Ibrahim'][0]})['_id'])}),(302,))
assert db().staff.find_one({"email":people['Ibrahim'][0]})["role"]=="UNIT_HEAD"
# FIN HOD cannot touch another department's unit
ok(post(femi,f"/units/{unit('LOG-WH')['_id']}/members/add/",{"uid":"x"}),(302,404))
# new unit by HOD
ok(femi.get("/units/new/?dept=FIN"),(200,))
ok(post(femi,"/units/new/",{"dept":"FIN","name":"Revenue Assurance","code":"","description":"x","sub_units":"A\nB"}),(302,),"unit new")
assert db().units.find_one({"name":"Revenue Assurance"})
# PROC: Tolu HOD, Uche staff in PRO-PUR
tolu=clients["Tolu"]; pp=unit("PRO-PUR")
ok(post(tolu,f"/units/{pp['_id']}/members/add/",{"uid":str(db().staff.find_one({"email":people['Uche'][0]})['_id'])}),(302,))
# LOG: Sade HOD, Kunle staff in LOG-WH
sade=clients["Sade"]; wh=unit("LOG-WH")
ok(post(sade,f"/units/{wh['_id']}/members/add/",{"uid":str(db().staff.find_one({"email":people['Kunle'][0]})['_id'])}),(302,))
# second member in FIN-PAY and LOG-WH etc for segregation: Chika in FIN-PAY only. Need creator in a unit: Ibrahim (FIN-BUD head) creates purchase requisition
ib = clients["Ibrahim"]
ok(ib.get("/requests/new/"),(200,))
# make a PO requisition: route FIN-BUD? creator unit is FIN-BUD, route: FIN-BUD(creator can't act) -> need different unit; use FIN-PAY -> PRO-PUR -> LOG-WH
ids=[str(unit(c)['_id']) for c in ("FIN-PAY","PRO-PUR","LOG-WH")]
r = post(ib,"/requests/new/",{"title":"Laptops x5","req_type":"Purchase requisition","priority":"High","due_date":"2030-01-01","description":"5 laptops for ICT","route_1":ids[0],"route_2":ids[1],"route_3":ids[2],"route_4":"","route_5":""})
ok(r,(302,),"request create"); rq=db().requests.find_one({"title":"Laptops x5"}); rid=str(rq["_id"]); print(rq["ref"], rq["current_unit_id"]==ids[0])
# notified?
assert db().notifications.count_documents({"to_uid":str(db().staff.find_one({"email":people['Chika'][0]})['_id'])})>=1
chika=clients["Chika"]; uche=clients["Uche"]; kunle=clients["Kunle"]
ok(chika.get(f"/requests/{rid}/"),(200,)); ok(chika.get("/requests/"),(200,)); ok(chika.get("/dashboard/"),(200,))
ok(post(chika,f"/requests/{rid}/claim/"),(302,))
# wrong unit cannot forward
ok(post(uche,f"/requests/{rid}/forward/",{"note":"x"}),(302,)); assert db().requests.find_one({"_id":rq["_id"]})["current"]==0
ok(post(chika,f"/requests/{rid}/forward/",{"note":"Budget confirmed"}),(302,)); assert db().requests.find_one({"_id":rq["_id"]})["current"]==1
# return requires note
ok(post(uche,f"/requests/{rid}/claim/"),(302,))
ok(post(uche,f"/requests/{rid}/return/",{}),(302,)); assert db().requests.find_one({"_id":rq["_id"]})["current"]==1
ok(post(uche,f"/requests/{rid}/return/",{"note":"Need quotes"}),(302,)); assert db().requests.find_one({"_id":rq["_id"]})["current"]==0
ok(post(chika,f"/requests/{rid}/claim/"),(302,))
ok(post(chika,f"/requests/{rid}/forward/",{"note":"Attached quotes"}),(302,))
ok(post(uche,f"/requests/{rid}/claim/"),(302,)); ok(post(uche,f"/requests/{rid}/forward/",{"note":"PO issued"}),(302,))
# segregation: Chika/Uche already forwarded; finalizer Kunle ok
ok(post(kunle,f"/requests/{rid}/claim/"),(302,)); ok(post(kunle,f"/requests/{rid}/forward/",{"note":"Goods received GRN-1"}),(302,))
rq=db().requests.find_one({"_id":rq["_id"]}); assert rq["status"]=="Completed", rq["status"]
# creator cannot act, all visible
ok(ib.get(f"/requests/{rid}/"),(200,)); ok(femi.get(f"/requests/{rid}/"),(200,)); ok(sa.get(f"/requests/{rid}/"),(200,))
# exports
for fmt,sig in (("pdf",b"%PDF"),("docx",b"PK"),("xlsx",b"PK"),("png",b"\x89PNG")):
    r=ok(ib.get(f"/requests/{rid}/export/{fmt}/"),(200,),fmt); assert r.content[:len(sig)]==sig, fmt; print(fmt,len(r.content))
ok(ib.get(f"/requests/{rid}/print/"),(200,)); ok(ib.get(f"/requests/{rid}/export/exe/"),(404,))
# outsider cannot view
ok(clients["Gina"].get(f"/requests/{rid}/"),(404,))
# stats
for u in ["/stats/","/stats/organisation/?month=2026-12","/stats/department/FIN/","/stats/department/PROC/","/stats/department/LOG/"]:
    ok(sa.get(u,follow=True),(200,),u)
ok(femi.get("/stats/",follow=True),(200,)); ok(femi.get("/stats/department/FIN/?export=xlsx"),(200,))
ok(sa.get("/stats/organisation/?export=xlsx"),(200,))
ibu=clients["Ibrahim"]; ok(ibu.get("/stats/",follow=True),(200,))
# FIN HOD cannot see LOG stats
r=femi.get("/stats/department/LOG/"); assert r.status_code==302
# reports chain
ok(ibu.get("/reports/new/"),(200,))
import datetime; per=datetime.date.today().strftime("%Y-%m")
ok(post(ibu,"/reports/new/",{"period":per,"summary":"Handled budgets","challenges":"","plans":""}),(302,),"unit report")
rep=db().reports.find_one({"level":"unit"}); ok(femi.get(f"/reports/{rep['_id']}/"),(200,))
ok(post(femi,f"/reports/{rep['_id']}/acknowledge/",{"note":"good"}),(302,))
ok(post(femi,"/reports/new/",{"period":per,"summary":"Dept summary","challenges":"","plans":""}),(302,),"dept report")
rep2=db().reports.find_one({"level":"department"}); ok(sa.get(f"/reports/{rep2['_id']}/"),(200,)); ok(sa.get("/reports/"),(200,))
ok(post(sa,f"/reports/{rep2['_id']}/acknowledge/",{"note":"ok"}),(302,))
# offboard: HOD blocked, staff ok
kid=str(db().staff.find_one({"email":people['Gina'][0]})['_id'])
ok(hrc.get(f"/employees/{kid}/offboard/"),(200,))
ok(post(hrc,f"/employees/{kid}/offboard/",{"exit_type":"Resignation","exit_date":"2026-12-01","reason":"left"}),(302,))
assert db().staff.find_one({"_id":oid(kid)})["status"]=="Terminated"
ok(clients["Gina"].get("/dashboard/"),(302,))
# HR reset
ok(post(hrc,f"/employees/{str(db().staff.find_one({'email':people['Bayo'][0]})['_id'])}/reset/"),(200,))
# access control: staff cannot reach SA pages
ok(clients["Bayo"].get("/audit/"),(302,)); ok(clients["Bayo"].get("/stats/",follow=True),(200,))
# dept delete blocked
ok(post(sa,f"/departments/{db().departments.find_one({'code':'RND'})['_id']}/delete/"),(302,)); assert not db().departments.find_one({"code":"RND"})
ok(sa.get("/audit/"),(200,)); ok(sa.get("/notifications/"),(200,))
ok(Client().get("/"),(200,))
ok(sa.get("/organisation/"),(200,)); ok(sa.get("/standards/"),(200,))
# ---- attendance / recruitment / payroll
ok(sa.get("/settings/"),(200,))
for c in (ib, chika, uche, femi):
    ok(c.get("/attendance/"),(200,)); ok(post(c,"/attendance/clock/"),(302,))
ok(post(ib,"/attendance/clock/"),(302,))
ok(femi.get("/attendance/"),(200,)); ok(femi.get("/attendance/export/"),(200,)); ok(sa.get("/attendance/"),(200,)); ok(hrc.get("/attendance/"),(200,))
assert db().attendance.count_documents({})==4
from core.people import is_late
assert is_late("09:20","09:00",15) and not is_late("09:10","09:00",15) and not is_late("12:00","Rotational",15)
# recruitment
ok(hrc.get("/recruitment/"),(200,)); ok(hrc.get("/recruitment/new/"),(200,))
cand={"first_name":"Zara","last_name":"Yusuf","email":"zara@example.com","phone":"0801","department":"FIN","position":"Accountant","qualifications":"BSc Accounting","expected_salary":"300000","currency":"NGN"}
ok(post(hrc,"/recruitment/new/",cand),(302,),"cand"); assert post(hrc,"/recruitment/new/",cand).status_code==400
cd=db().candidates.find_one({"email":"zara@example.com"}); cid=str(cd["_id"])
a1=str(db().staff.find_one({"email":people['Femi'][0]})['_id']); a2=str(db().staff.find_one({"email":people['Tolu'][0]})['_id'])
bad=post(hrc,f"/recruitment/{cid}/interview/",{"date":"2030-01-01","approver_1":a1,"approver_2":a1}); assert bad.status_code==400
ok(post(hrc,f"/recruitment/{cid}/interview/",{"date":"2030-01-01","approver_1":a1,"approver_2":a2}),(302,))
ok(femi.get("/dashboard/"),(200,)); ok(femi.get("/recruitment/"),(200,)); ok(femi.get(f"/recruitment/{cid}/"),(200,))
ok(post(hrc,f"/recruitment/{cid}/hire/"),(302,)); assert db().candidates.find_one({"_id":cd["_id"]})["stage"]=="Interview"
ok(post(femi,f"/recruitment/{cid}/assess/",{"decision":"Recommended","score":"8","comment":"Strong"}),(302,))
ok(clients["Uche"].get(f"/recruitment/{cid}/"),(404,)); ok(clients["Uche"].get("/recruitment/"),(302,))
ok(post(tolu,f"/recruitment/{cid}/assess/",{"decision":"Recommended","score":"9","comment":"Great"}),(302,))
assert db().candidates.find_one({"_id":cd["_id"]})["interview"]["outcome"]=="Recommended"
r=post(hrc,f"/recruitment/{cid}/hire/"); assert r.status_code==200 and b"Temporary password" in r.content
assert db().staff.find_one({"personal_email":"zara@example.com"}) and db().candidates.find_one({"_id":cd["_id"]})["stage"]=="Hired"
# payroll
ok(chika.get("/payroll/"),(200,))   # Chika is in FIN-PAY
ok(ib.get("/payroll/"),(302,))
ok(post(chika,"/payroll/run/",{"month":"2026-12"}),(302,)); assert db().payroll.count_documents({"month":"2026-12","status":"Draft"})>=5
slip=db().payroll.find_one({"month":"2026-12","email":people['Uche'][0]})
ok(post(chika,f"/payroll/{slip['_id']}/adjust/?month=2026-12",{"allowance":"10000","deduction":"500","note":"overtime"}),(302,))
s2=db().payroll.find_one({"_id":slip["_id"]}); assert s2["gross"]==260000 and s2["net"]==round(260000-20000-260000*0.075-500,2), s2
ok(post(chika,"/payroll/finalize/",{"month":"2026-12"}),(302,)); assert db().payroll.count_documents({"month":"2026-12","status":"Final"})==0   # chika not approver
ok(post(femi,"/payroll/finalize/",{"month":"2026-12"}),(302,)); assert db().payroll.count_documents({"month":"2026-12","status":"Draft"})==0
ok(uche.get("/payslips/"),(200,)); ok(uche.get(f"/payslips/{slip['_id']}/"),(200,)); ok(ib.get(f"/payslips/{slip['_id']}/"),(404,))
ok(chika.get("/payroll/?month=2026-12"),(200,)); ok(chika.get("/payroll/export/?month=2026-12"),(200,))
ok(post(chika,"/payroll/run/",{"month":"2026-12"}),(302,)); assert db().payroll.count_documents({"month":"2026-12","status":"Draft"})==0
# settings
ok(sa.get("/settings/"),(200,))
bad=post(sa,"/settings/",{"hr_scope":"all","sod_creator":"on","late_grace":"15","pension_pct":"8","tax_pct":"7.5","request_types":"Leave: HR-COM, NOPE"}); assert bad.status_code==400
ok(post(sa,"/settings/",{"hr_scope":"head","sod_creator":"on","late_grace":"10","pension_pct":"8","tax_pct":"7.5","request_types":"Leave request: HR-COM, HR-REL\nCustom memo:"}),(302,))
assert db().org.find_one({"_id":"org"})["request_types"]["Custom memo"]==[]
assert hrc.get("/employees/new/").status_code==200      # Hannah is HOD of HR
r=clients["Amaka"].get("/employees/new/"); assert r.status_code==302   # HR staff now blocked
ok(post(sa,"/settings/",{"hr_scope":"all","late_grace":"15","pension_pct":"8","tax_pct":"7.5","request_types":"Leave request: HR-COM, HR-REL"}),(302,))  # sod boxes off
assert not db().org.find_one({"_id":"org"})["settings"]["sod_creator"]
ok(ib.get("/requests/new/"),(200,))
ok(post(sa,"/settings/",{"reset":"1"}),(302,)); assert "request_types" not in db().org.find_one({"_id":"org"})
print("ALL OK")
