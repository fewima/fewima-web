from django.urls import path

from . import orgviews as o, people as pe, reports as rp, views as v, workflow as w

urlpatterns = [
    path("", v.landing, name="landing"),
    path("setup/", v.setup_view, name="setup"),
    path("login/", v.login_view, name="login"),
    path("logout/", v.logout_view, name="logout"),
    path("password/", v.password_change, name="password"),
    path("dashboard/", v.dashboard, name="dashboard"),
    path("organisation/", v.org_chart, name="org"),
    path("standards/", v.standards, name="standards"),
    path("notifications/", v.notifications, name="notifications"),
    path("notifications/<str:pk>/go/", v.notification_go, name="notification_go"),
    path("audit/", v.audit_view, name="audit"),
    path("settings/", o.org_settings, name="settings"),

    path("departments/", o.departments, name="departments"),
    path("departments/new/", o.department_edit, name="department_add"),
    path("departments/load-standard/", o.load_standard_structure, name="load_standard"),
    path("departments/<str:pk>/edit/", o.department_edit, name="department_edit"),
    path("departments/<str:pk>/delete/", o.department_delete, name="department_delete"),
    path("departments/<str:code>/", o.department_detail, name="department_detail"),

    path("units/new/", o.unit_edit, name="unit_add"),
    path("units/<str:pk>/", o.unit_detail, name="unit_detail"),
    path("units/<str:pk>/edit/", o.unit_edit, name="unit_edit"),
    path("units/<str:pk>/delete/", o.unit_delete, name="unit_delete"),
    path("units/<str:pk>/members/add/", o.unit_member_add, name="unit_member_add"),
    path("units/<str:pk>/members/<str:uid>/remove/", o.unit_member_remove, name="unit_member_remove"),
    path("units/<str:pk>/head/", o.unit_head_set, name="unit_head_set"),

    path("employees/", o.employees, name="employees"),
    path("employees/new/", o.employee_edit, name="employee_add"),
    path("employees/<str:pk>/edit/", o.employee_edit, name="employee_edit"),
    path("employees/<str:pk>/reset/", o.employee_reset, name="employee_reset"),
    path("employees/<str:pk>/offboard/", o.employee_offboard, name="employee_offboard"),

    path("requests/", w.requests_list, name="requests"),
    path("requests/new/", w.request_new, name="request_new"),
    path("requests/<str:pk>/", w.request_detail, name="request_detail"),
    path("requests/<str:pk>/print/", w.request_print, name="request_print"),
    path("requests/<str:pk>/export/<str:fmt>/", w.request_export, name="request_export"),
    path("requests/<str:pk>/<str:action>/", w.request_action, name="request_action"),

    path("stats/", rp.stats_home, name="stats"),
    path("stats/organisation/", rp.stats_org, name="stats_org"),
    path("stats/department/<str:code>/", rp.stats_dept, name="stats_dept"),
    path("stats/unit/<str:pk>/", rp.stats_unit, name="stats_unit"),
    path("reports/", rp.reports_list, name="reports"),
    path("reports/new/", rp.report_new, name="report_new"),
    path("reports/<str:pk>/", rp.report_detail, name="report_detail"),
    path("reports/<str:pk>/acknowledge/", rp.report_ack, name="report_ack"),

    path("attendance/", pe.attendance, name="attendance"),
    path("attendance/clock/", pe.clock, name="clock"),
    path("attendance/export/", pe.attendance_export, name="attendance_export"),

    path("recruitment/", pe.recruitment, name="recruitment"),
    path("recruitment/new/", pe.candidate_add, name="candidate_add"),
    path("recruitment/<str:pk>/", pe.candidate_detail, name="candidate_detail"),
    path("recruitment/<str:pk>/interview/", pe.interview_create, name="interview_create"),
    path("recruitment/<str:pk>/assess/", pe.interview_decide, name="interview_decide"),
    path("recruitment/<str:pk>/<str:action>/", pe.candidate_decide, name="candidate_decide"),

    path("payroll/", pe.payroll, name="payroll"),
    path("payroll/run/", pe.payroll_run, name="payroll_run"),
    path("payroll/finalize/", pe.payroll_finalize, name="payroll_finalize"),
    path("payroll/export/", pe.payroll_export, name="payroll_export"),
    path("payroll/<str:pk>/adjust/", pe.payroll_adjust, name="payroll_adjust"),
    path("payslips/", pe.payslips, name="payslips"),
    path("payslips/<str:pk>/", pe.payslip, name="payslip"),
]
