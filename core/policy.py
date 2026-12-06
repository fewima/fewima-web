"""Organisation model, standards and workflow presets (from FEWIMA Organisational Structure & Standards)."""

SUPER_ADMIN, HOD, UNIT_HEAD, STAFF = "SUPER_ADMIN", "HOD", "UNIT_HEAD", "STAFF"
ROLES = (SUPER_ADMIN, HOD, UNIT_HEAD, STAFF)
ROLE_LABEL = {SUPER_ADMIN: "Super Administrator", HOD: "Head of Department",
              UNIT_HEAD: "Unit Head", STAFF: "Staff"}
HR_CODE = "HR"                      # members of this department manage employment

PRIORITIES = ("Low", "Normal", "High", "Urgent")
EMPLOYMENT_TYPES = ("Full-time", "Part-time", "Fixed-term contract", "Intern")
SHIFTS = ("08:00", "09:00", "10:00", "Rotational")
EXIT_TYPES = ("Resignation", "Termination", "Retirement", "End of contract")
CURRENCIES = ("NGN", "USD", "GBP", "EUR", "GHS")

# Default routes (unit codes, in order). The LAST unit finalises the request.
REQUEST_TYPES = {
    "Leave request": ["HR-COM", "HR-REL"],
    "Personal travel allowance (PTA)": ["HR-COM", "FIN-PAY"],
    "Purchase requisition": ["FIN-BUD", "PRO-PUR", "LOG-WH"],
    "IT access / support request": ["ICT-SEC", "ICT-SVC"],
    "Contract review": ["LEG-CON", "LEG-SEC"],
    "Official travel request": ["ADM-TRV", "FIN-PAY"],
    "Facilities / maintenance request": ["ADM-GEN", "ADM-AST"],
    "Vehicle / transport request": ["LOG-TR", "LOG-DIS"],
    "General document approval": [],
}

GLOBAL_STANDARDS = [
    ("Delegation of Authority", "A written matrix of who can approve what, and up to what value. Reviewed yearly."),
    ("Segregation of duties", "No single person can initiate, approve and complete the same transaction."),
    ("Role-based access", "Users get only the access their role needs; removed at exit, reviewed quarterly."),
    ("Audit trail", "All approvals, edits and deletions are recorded with user, date and time."),
    ("Document control", "Policies carry an owner, version number, effective date and review date."),
    ("Approval turnaround & escalation", "Pending approvals show on the approver's dashboard and escalate if not actioned in time."),
    ("Data protection & confidentiality", "Personal, financial and legal data is collected only when needed and shared only with authorised roles."),
    ("Code of conduct", "Integrity, anti-bribery, conflict-of-interest declaration and a protected whistleblowing channel."),
    ("Risk management", "Each department keeps a risk register aligned to ISO 31000, reviewed quarterly."),
    ("Business continuity", "Critical processes have continuity plans tested at least once a year."),
    ("Performance reporting", "Each department publishes a monthly scorecard of agreed KPIs and service levels."),
    ("Records retention", "A single retention schedule governs how long each record is kept and how it is destroyed."),
]

# code, name, description, units[(code, name, description, [sub-units])], standards[(area, text)]
ORG = [
 ("ICT", "ICT Department", "Provides, secures and supports the technology, systems and data every other department depends on.", [
   ("ICT-INF", "Infrastructure & Network", "Runs servers, cloud services, networks and connectivity.",
    ["Servers & Cloud Hosting", "Network & Connectivity", "End-User Devices & Hardware"]),
   ("ICT-APP", "Software & Applications", "Builds, configures and maintains business applications.",
    ["System Development (FEWIMA)", "Web & Mobile Applications", "Business Analysis", "Quality Assurance & Testing"]),
   ("ICT-SEC", "Information Security", "Protects systems and data; manages access and incidents.",
    ["Identity & Access Management", "Security Monitoring", "Incident Response", "Security Risk & Compliance"]),
   ("ICT-SVC", "IT Service Desk & Support", "First point of contact for all technical issues.",
    ["Level 1 Helpdesk", "Level 2 Desktop Support", "IT Asset Management"]),
   ("ICT-DAT", "Data & Analytics", "Owns data quality, databases and management reporting.",
    ["Database Administration", "Business Intelligence & Reports", "Data Governance"]),
 ], [
   ("Information security", "Align to ISO/IEC 27001; least privilege; MFA; access reviewed quarterly."),
   ("Service management", "Follow ITIL; every request is a ticket with priority, owner and SLA."),
   ("Change management", "No live change without request, test evidence, approval and rollback plan."),
   ("Backup & recovery", "Daily backups, off-site copy, restore tests twice a year, documented DR plan."),
   ("Data governance", "One owner per data set; defined retention; minimum personal data."),
   ("Audit trail", "All user actions logged with user, date, time and before/after values."),
   ("Asset control", "Every device tagged, assigned to a named user and recorded until disposal."),
 ]),
 ("LEGAL", "Legal Department", "Protects the organisation's legal interests, ensures compliance and supports governance.", [
   ("LEG-SEC", "Corporate Secretariat & Governance", "Supports the Board and maintains statutory records.",
    ["Board & Committee Affairs", "Company Registers & Filings", "Policy & Document Control"]),
   ("LEG-CON", "Contracts & Commercial", "Drafts, reviews and tracks all agreements.",
    ["Drafting & Review", "Contract Repository & Renewals", "Vendor & Client Agreements"]),
   ("LEG-LIT", "Litigation & Dispute Resolution", "Manages claims, disputes and external counsel.",
    ["Case Management", "Arbitration & Mediation", "External Counsel Management"]),
   ("LEG-REG", "Regulatory Compliance", "Monitors laws and regulations that affect the organisation.",
    ["Licences & Permits", "Data Protection & Privacy", "Ethics, Anti-Bribery & AML"]),
   ("LEG-EMP", "Employment & Advisory Services", "Advises management and HR on legal matters.",
    ["Employment Law Advisory", "Intellectual Property", "General Legal Opinions"]),
 ], [
   ("Contract control", "All contracts reviewed by Legal before signature; one contract register."),
   ("Authority to sign", "Only persons in the Delegation of Authority matrix may sign."),
   ("Compliance monitoring", "Compliance calendar with reminders 60 and 30 days ahead."),
   ("Confidentiality", "Legal files classified confidential; access limited to named staff."),
   ("Conflict of interest", "Annual declaration by all staff; conflicts recorded and managed."),
   ("Whistleblowing & ethics", "Protected channel; every report logged, investigated and closed in writing."),
   ("Policy lifecycle", "Every policy has an owner, version number and yearly review date."),
 ]),
 ("HR", "Human Resources Department", "Attracts, develops, rewards and supports staff from recruitment to exit.", [
   ("HR-TAL", "Talent Acquisition", "Recruits and selects new employees.",
    ["CV Creation", "Interview Section", "Offer & Background Checks"]),
   ("HR-ONB", "Onboarding & Joining", "Brings new employees into the organisation.",
    ["Onboarding Station", "Joining Flow", "Induction"]),
   ("HR-COM", "Compensation, Allowances & Leave", "Manages pay inputs, allowances and time off.",
    ["Personal Travel Allowance (PTA)", "Leave Management", "Benefits & Insurance", "Payroll Inputs"]),
   ("HR-REL", "Employee Relations & Records", "Maintains staff records and handles workplace matters.",
    ["Personnel Records", "Discipline & Grievance", "Staff Welfare"]),
   ("HR-LRN", "Learning & Performance", "Develops people and measures performance.",
    ["Training & Development", "Performance Appraisal", "Succession Planning"]),
   ("HR-OFF", "Offboarding & Exit", "Manages every kind of departure.",
    ["Resignation & Termination", "Exit Interview", "Clearance & Final Settlement"]),
 ], [
   ("Fair recruitment", "Approved vacancy before advertising; every interview scored by two approvers."),
   ("Equal opportunity", "No discrimination in hiring, pay or promotion; decisions recorded."),
   ("Employment records", "One version-controlled digital personnel file per employee."),
   ("Onboarding checklist", "No work ID, email or login issued until documents are uploaded and HR approves."),
   ("Leave and allowances", "Leave and PTA follow policy and are approved before taking effect."),
   ("Performance & development", "Annual objectives, mid-year and year-end reviews, a training plan for everyone."),
   ("Exit control", "Access removed on last day; clearance by ICT, Admin, Finance and Logistics before final pay."),
   ("Employee data privacy", "Personnel and salary data visible only to authorised HR and Finance roles."),
 ]),
 ("ADMIN", "Administration Department", "Keeps premises, services and records running smoothly and safely.", [
   ("ADM-GEN", "General Services & Facilities", "Maintains offices, utilities and general services.",
    ["Building Maintenance", "Cleaning & Janitorial", "Utilities & Power", "Security Services"]),
   ("ADM-OFF", "Office Management & Registry", "Handles correspondence, front desk and records.",
    ["Reception & Front Desk", "Mail & Courier", "Registry & Archive"]),
   ("ADM-TRV", "Travel, Events & Protocol", "Organises official travel, meetings and visitors.",
    ["Travel Booking & Accommodation", "Meetings & Events", "Visitor & Protocol Services"]),
   ("ADM-HSE", "Health, Safety & Environment", "Ensures a safe and healthy workplace.",
    ["Occupational Safety", "Emergency & Fire Preparedness", "Medical & First Aid"]),
   ("ADM-AST", "Office Assets & Supplies", "Controls furniture, equipment and consumables.",
    ["Asset Register & Tagging", "Stationery & Consumables", "Asset Disposal"]),
 ], [
   ("Records management", "Registry with retention schedule; documents logged with date, sender and recipient."),
   ("Health & safety", "ISO 45001 principles; risk assessments, fire drills twice a year, incident log."),
   ("Visitor control", "All visitors registered, badged and escorted; log kept for audit."),
   ("Facilities maintenance", "Planned maintenance schedule; faults logged and tracked to closure."),
   ("Asset accountability", "Each asset tagged and assigned to a custodian; annual verification."),
   ("Travel approval", "Official travel needs prior approval, purpose and budget; claims reconciled on time."),
 ]),
 ("FIN", "Finance Department", "Safeguards the organisation's money and ensures accurate, compliant financial information.", [
   ("FIN-ACC", "Financial Accounting & Reporting", "Records transactions and produces financial statements.",
    ["General Ledger", "Accounts Payable", "Accounts Receivable", "Fixed Assets"]),
   ("FIN-BUD", "Budgeting & Financial Planning", "Prepares budgets and monitors spending against them.",
    ["Annual Budget", "Cost Control", "Forecasting & Analysis"]),
   ("FIN-TRS", "Treasury & Cash Management", "Manages bank accounts, cash flow and currencies.",
    ["Bank Reconciliation", "Cash Flow Management", "Foreign Currency Management", "Petty Cash"]),
   ("FIN-PAY", "Payroll & Staff Payments", "Pays salaries, allowances and claims.",
    ["Payroll Processing", "Statutory Deductions", "PTA & Expense Claims"]),
   ("FIN-TAX", "Tax & Statutory Compliance", "Ensures tax and statutory obligations are met.",
    ["Tax Filing", "Statutory Remittances"]),
   ("FIN-AUD", "Internal Audit & Control", "Independent assurance on controls and risk (reports to the Board).",
    ["Control Testing", "Risk Review", "Fraud Investigation"]),
 ], [
   ("Accounting framework", "IFRS (or local framework); monthly close within a fixed number of working days."),
   ("Segregation of duties", "Whoever raises a payment cannot approve or release it; two bank signatories."),
   ("Internal control", "COSO framework; key controls documented, tested and reported yearly."),
   ("Budget discipline", "No spending without an approved budget line; variances explained in writing."),
   ("Reconciliation", "Bank, supplier, customer and payroll accounts reconciled monthly."),
   ("Payroll accuracy", "Payroll runs only from HR-approved changes; statutory deductions remitted on time."),
   ("Audit independence", "Internal Audit reports to the Board or Audit Committee, with unrestricted access."),
 ]),
 ("LOG", "Logistics Department", "Moves and stores goods efficiently, safely and with full traceability.", [
   ("LOG-WH", "Warehouse & Inventory", "Receives, stores and controls stock.",
    ["Goods Receiving (GRN)", "Storage & Bin Management", "Stock Control & Cycle Counts", "Dispatch"]),
   ("LOG-TR", "Transport & Fleet", "Operates and maintains company vehicles.",
    ["Fleet Management", "Route Planning", "Driver Management", "Vehicle Maintenance"]),
   ("LOG-DIS", "Distribution & Delivery", "Delivers goods to destinations and customers.",
    ["Delivery Scheduling", "Proof of Delivery", "Returns Handling"]),
   ("LOG-IMP", "Import, Export & Customs", "Manages cross-border movements and paperwork.",
    ["Customs Clearing", "Shipping Documentation", "Freight Forwarding"]),
   ("LOG-SCP", "Supply Chain Planning", "Plans demand and stock levels.",
    ["Demand Planning", "Stock Replenishment", "Logistics Performance Reporting"]),
 ], [
   ("Goods receipt", "Every delivery checked against the PO, counted and recorded on a GRN."),
   ("Inventory accuracy", "Cycle counts and annual stock count; discrepancies approved before adjustment."),
   ("Traceability", "Every movement recorded with item, quantity, location, date and handler."),
   ("Fleet safety", "Pre-trip checks, valid licences and insurance, scheduled servicing, trip log."),
   ("Proof of delivery", "Signed or digital delivery note for every dispatch; escalate within one working day."),
   ("Warehouse safety", "Safe storage, labelling, restricted access, fire protection."),
   ("Trade compliance", "Customs, import and export documents checked before shipment."),
 ]),
 ("PROC", "Procurement Department", "Obtains goods, works and services at the right quality, price and time through a fair process.", [
   ("PRO-SRC", "Sourcing & Vendor Management", "Selects, registers and monitors suppliers.",
    ["Vendor Registration & Due Diligence", "Vendor Master Data", "Vendor Performance Review"]),
   ("PRO-TEN", "Tendering & Contracting", "Runs competitive bids and awards contracts.",
    ["Request for Quotation / Proposal", "Bid Evaluation", "Contract Award (with Legal)"]),
   ("PRO-PUR", "Purchasing & Order Management", "Converts approved requests into orders.",
    ["Purchase Requisition Review", "Purchase Order Issue", "Order Tracking & Expediting"]),
   ("PRO-CAT", "Category & Strategic Procurement", "Plans spend by category and seeks savings.",
    ["Spend Analysis", "Framework Agreements", "Cost-Saving Initiatives"]),
   ("PRO-CMP", "Procurement Compliance & Records", "Keeps the procurement file and checks adherence.",
    ["Procurement Records", "Policy Compliance Checks"]),
 ], [
   ("Competitive buying", "Minimum quotations or formal tender above thresholds; single-source justified."),
   ("Vendor onboarding", "Suppliers registered only after due diligence and conflict declaration."),
   ("Purchase approval", "No PO without an approved requisition and confirmed budget line."),
   ("Three-way match", "Pay only when PO, goods received note and invoice agree."),
   ("Ethics", "No gifts or inducements; personal interests declared."),
   ("Contract management", "Contracts above agreed values reviewed by Legal; deliverables tracked."),
   ("Supplier performance", "Quality, delivery and price scored regularly."),
 ]),
]
