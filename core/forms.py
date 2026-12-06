from django import forms

from .policy import CURRENCIES, EMPLOYMENT_TYPES, EXIT_TYPES, PRIORITIES, REQUEST_TYPES, SHIFTS


def _choices(seq):
    return [(x, x) for x in seq]


def _date():
    return forms.DateInput(attrs={"type": "date"})


class SetupForm(forms.Form):
    org_name = forms.CharField(label="Organisation name", max_length=120)
    name = forms.CharField(label="Your full name", max_length=100)
    email = forms.EmailField(label="Work email")
    password = forms.CharField(label="Password", widget=forms.PasswordInput, max_length=128)
    confirm = forms.CharField(label="Confirm password", widget=forms.PasswordInput, max_length=128)

    def clean(self):
        c = super().clean()
        if c.get("password") and c.get("password") != c.get("confirm"):
            self.add_error("confirm", "Passwords do not match.")
        return c


class DepartmentForm(forms.Form):
    name = forms.CharField(label="Department name", max_length=100)
    code = forms.CharField(label="Short code", max_length=12, help_text="2-12 letters/numbers, e.g. FIN, LOG. Cannot be changed later.")
    description = forms.CharField(label="Mandate", widget=forms.Textarea(attrs={"rows": 3}), required=False)
    head = forms.ChoiceField(label="Head of Department", required=False,
                             help_text="Pick from active employees HR has added to this department.")


class UnitForm(forms.Form):
    name = forms.CharField(label="Unit name", max_length=100)
    code = forms.CharField(label="Unit code", max_length=12, required=False, help_text="Optional. Generated from the name if empty.")
    description = forms.CharField(label="Key responsibilities", widget=forms.Textarea(attrs={"rows": 3}), required=False)
    sub_units = forms.CharField(label="Sub-units / stations", widget=forms.Textarea(attrs={"rows": 5}), required=False,
                                help_text="One per line.")


class EmployeeForm(forms.Form):
    first_name = forms.CharField(max_length=50)
    last_name = forms.CharField(max_length=50)
    personal_email = forms.EmailField(label="Personal email (to send login details)", required=False)
    phone = forms.CharField(max_length=30, required=False)
    department = forms.ChoiceField()
    position = forms.CharField(label="Job title", max_length=100)
    grade = forms.CharField(max_length=30, required=False)
    employment_type = forms.ChoiceField(choices=_choices(EMPLOYMENT_TYPES))
    contract_start = forms.DateField(label="Joining / contract start date", widget=_date())
    contract_end = forms.DateField(label="Contract end date (fixed-term only)", widget=_date(), required=False)
    shift_start = forms.ChoiceField(label="Shift start", choices=_choices(SHIFTS))
    salary = forms.DecimalField(label="Monthly salary", min_value=0, max_digits=14, decimal_places=2, required=False)
    currency = forms.ChoiceField(choices=_choices(CURRENCIES))


class OffboardForm(forms.Form):
    exit_type = forms.ChoiceField(choices=_choices(EXIT_TYPES))
    exit_date = forms.DateField(label="Last working day", widget=_date())
    reason = forms.CharField(label="Reason / reference", widget=forms.Textarea(attrs={"rows": 3}))


class RequestForm(forms.Form):
    title = forms.CharField(max_length=150)
    req_type = forms.ChoiceField(label="Request type", choices=_choices(REQUEST_TYPES))
    priority = forms.ChoiceField(choices=_choices(PRIORITIES), initial="Normal")
    due_date = forms.DateField(label="Needed by", widget=_date(), required=False)
    description = forms.CharField(widget=forms.Textarea(attrs={"rows": 6}), max_length=5000)
    route_1 = forms.ChoiceField(label="Step 1: treating unit", required=False)
    route_2 = forms.ChoiceField(label="Step 2: next unit", required=False)
    route_3 = forms.ChoiceField(label="Step 3: next unit (optional)", required=False)
    route_4 = forms.ChoiceField(label="Step 4: next unit (optional)", required=False)
    route_5 = forms.ChoiceField(label="Step 5: next unit (optional)", required=False,
                                help_text="The last unit you select finalises the request.")


class ReportForm(forms.Form):
    period = forms.CharField(label="Reporting month", widget=forms.TextInput(attrs={"type": "month"}))
    summary = forms.CharField(label="Summary of work done", widget=forms.Textarea(attrs={"rows": 5}), max_length=4000)
    challenges = forms.CharField(label="Challenges / risks", widget=forms.Textarea(attrs={"rows": 3}), required=False, max_length=3000)
    plans = forms.CharField(label="Plans for next period", widget=forms.Textarea(attrs={"rows": 3}), required=False, max_length=3000)


class CandidateForm(forms.Form):
    first_name = forms.CharField(max_length=50)
    last_name = forms.CharField(max_length=50)
    email = forms.EmailField(label="Candidate email")
    phone = forms.CharField(max_length=30, required=False)
    department = forms.ChoiceField(label="Applying to (department)")
    position = forms.CharField(label="Position applied for", max_length=100)
    qualifications = forms.CharField(label="CV summary: qualifications, work history, referees", widget=forms.Textarea(attrs={"rows": 5}), max_length=4000)
    expected_salary = forms.DecimalField(label="Expected monthly salary", min_value=0, max_digits=14, decimal_places=2)
    currency = forms.ChoiceField(choices=_choices(CURRENCIES))


class InterviewForm(forms.Form):
    date = forms.DateField(label="Interview date", widget=_date())
    approver_1 = forms.ChoiceField(label="First approver")
    approver_2 = forms.ChoiceField(label="Second approver", help_text="Must be a different person.")


class DecisionForm(forms.Form):
    decision = forms.ChoiceField(choices=_choices(("Recommended", "On hold", "Rejected")))
    score = forms.IntegerField(label="Score (1-10)", min_value=1, max_value=10)
    comment = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}), max_length=2000)
