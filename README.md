# Fewima Organisation Management (Django + MongoDB)

Super Administrator > Departments > Units > Employees, with HR-controlled employment, unit-to-unit work requests
(export as PDF / Word / Excel / image), statistics and reports, attendance, recruitment and payroll.

## Run (Windows)
    python -m venv venv
    venv\Scripts\activate
    pip install -r requirements.txt
    copy .env.example .env        # then fill in MONGO_URI, MONGO_DB, SECRET_KEY, e-mail settings
    python manage.py runserver --settings=hrms.settings.dev
Open http://127.0.0.1:8000/login/ . On the first visit you are sent to **/setup/** to create the Super Administrator.

## First-run flow
1. Setup creates the Super Administrator.
2. Departments > **Load FEWIMA standard structure** (7 departments, 37 units, 117 sub-units), or create your own.
3. HR (HR department staff, or the Super Admin for the very first HR person) adds employees. The system generates the work ID,
   work email and a one-time login code (shown once and e-mailed to the employee's personal address).
4. Super Admin opens a department > Edit > appoints the Head of Department.
5. HOD creates units, places employees in them and appoints unit heads.
6. Staff raise **Work requests**; units on the route are notified, treat and forward; the last unit finalises; print or download.
7. Statistics (unit > department > organisation) and monthly reports (unit head > HOD > Super Admin).
8. **Settings** (Super Admin): who counts as HR, segregation-of-duties switches, late grace, pension/tax rates, request types and routes.

## Project notes
- The app is `core/`. Collections are stored in your existing database under the prefix `fw_` (`COLLECTION_PREFIX`),
  so the old HR app's collections (users, employees, departments, leaves, ...) are never touched. Old data is not migrated.
- Strict CSP is kept: no inline scripts. Page behaviour lives in `core/static/js/app.js`.
- Secrets live only in `.env` (see `.env.example`). `prod.py` reads `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` from the environment;
  without them e-mails print to the console.
- Tests: `pip install mongomock` then `python smoke_test.py` (uses an in-memory MongoDB and the real settings).

## UI (v2 design system)
- One stylesheet (`core/static/css/app.css`) with design tokens, a responsive app shell (sidebar on desktop, slide-out drawer and bottom navigation on phones),
  stacked card-style tables on small screens (`table.t.stack` + `data-label`), a vertical workflow stepper and org tree on mobile, and print styles.
- Icons are an inline SVG sprite in `core/templates/_icons.html`. All behaviour (drawer, menus, dismissible alerts, password toggle, double-submit guard) is in `core/static/js/app.js`, so the strict CSP still holds.
- No Python, URL or database changes were made.
