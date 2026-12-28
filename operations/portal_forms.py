import zipfile
from pathlib import Path

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from .models import Checkpoint, Event, Membership, Team

User = get_user_model()


class LoginForm(forms.Form):
    username = forms.CharField(
        max_length=150, widget=forms.TextInput(attrs={"autocomplete": "username"})
    )
    password = forms.CharField(
        max_length=256,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def __init__(self, kind, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if kind == "team":
            self.fields["username"].label = "Team name"
            self.fields["password"].label = "Private Team ID or temporary password"
        else:
            self.fields["username"].label = "Staff username"


class JoinForm(forms.Form):
    name = forms.CharField(label="Team name", max_length=80)
    track = forms.CharField(
        max_length=60, widget=forms.TextInput(attrs={"placeholder": "e.g. Sustainability"})
    )
    captain = forms.CharField(label="Team lead’s full name", max_length=90)
    email = forms.EmailField(
        label="Team lead’s email",
        max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )
    members = forms.CharField(
        required=False,
        label="Other members (optional)",
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "One full name per line"}),
    )

    def clean_name(self):
        name = self.cleaned_data["name"]
        if any(c in name for c in "\r\n") or "://" in name or "www." in name.lower():
            raise ValidationError("Use a single line without web links for your team name.")
        return name

    def clean_members(self):
        names = [n.strip() for n in self.cleaned_data["members"].splitlines() if n.strip()]
        if any(len(n) > 90 for n in names):
            raise ValidationError("Keep each name within 90 characters.")
        return names


def validate_project(upload):
    if not upload or not hasattr(upload, "content_type"):
        return
    if upload.size > 15 * 1024 * 1024:
        raise ValidationError("Upload a file up to 15 MB.")
    suffix = Path(upload.name).suffix.lower()
    try:
        if suffix == ".pdf" and upload.read(5) == b"%PDF-":
            return
        if suffix == ".zip" and zipfile.is_zipfile(upload):
            return
    finally:
        upload.seek(0)
    raise ValidationError("Choose a PDF or ZIP with a matching file extension.")


class ProjectForm(forms.ModelForm):
    submission = forms.URLField(
        label="Repository or demo URL",
        required=False,
        assume_scheme="https",
        validators=[URLValidator(schemes=["http", "https"])],
    )
    project = forms.CharField(label="Project title", max_length=120)
    summary = forms.CharField(
        label="What did you build?", max_length=3000, widget=forms.Textarea(attrs={"rows": 4})
    )
    project_file = forms.FileField(
        label="Project file (PDF or ZIP, up to 15 MB)",
        required=False,
        validators=[validate_project],
        widget=forms.FileInput(attrs={"accept": ".zip,.pdf"}),
    )

    class Meta:
        model = Team
        fields = ["project", "summary", "submission", "project_file"]

    def clean(self):
        data = super().clean()
        if not self.errors and not (
            data.get("project_file") or data.get("submission") or self.instance.project_file
        ):
            raise ValidationError("Include a project file or a public repository or demo URL.")
        return data


class StaffForm(forms.Form):
    username = forms.CharField(max_length=150, validators=[UnicodeUsernameValidator()])
    first_name = forms.CharField(label="First name", max_length=150)
    last_name = forms.CharField(label="Last name", max_length=150, required=False)
    email = forms.EmailField(required=False, max_length=254)
    role = forms.ChoiceField(choices=Membership.Role.choices)
    active = forms.BooleanField(label="Allow sign-in", required=False, initial=True)
    password = forms.CharField(
        label="Password",
        max_length=256,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    unlink = forms.BooleanField(label="Disconnect Google account", required=False)

    def __init__(self, actor, member, *args, **kwargs):
        self.actor, self.member = actor, member
        person = member.user if member else User()
        initial = {
            key: getattr(person, key) for key in ("username", "email", "first_name", "last_name")
        }
        initial.update(role=member.role if member else "coordinator", active=person.is_active)
        super().__init__(*args, initial=initial, **kwargs)
        if member:
            self.fields["password"].required = False
            self.fields["password"].label = "New password (leave blank to keep current)"
            if person == actor.user or person.is_superuser:
                self.fields["role"].disabled = self.fields["active"].disabled = True
        if not member or not hasattr(person, "google_identity"):
            self.fields.pop("unlink")

    def clean_username(self):
        name = User.normalize_username(self.cleaned_data["username"])
        existing = User.objects.filter(username__iexact=name)
        if self.member:
            existing = existing.exclude(pk=self.member.user_id)
        if existing.exists():
            raise ValidationError("That username is already in use.")
        return name

    def clean(self):
        data = super().clean()
        if data.get("password"):
            validate_password(
                data["password"],
                User(
                    **{k: data.get(k, "") for k in ("username", "first_name", "last_name", "email")}
                ),
            )
        return data


class TeamAccessForm(forms.Form):
    send_email = forms.BooleanField(
        label="Email a new temporary password (expires in 24 hours)", required=False
    )
    email = forms.EmailField(label="Team contact email", max_length=254, required=False)
    active = forms.BooleanField(label="Allow sign-in", required=False, initial=True)
    issue = forms.BooleanField(label="Generate a new private Team ID", required=False)
    team_id = forms.CharField(
        label="Or set a private Team ID (optional)",
        required=False,
        max_length=256,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Use at least 12 characters. Never use a public team number.",
    )
    unlink = forms.BooleanField(label="Disconnect Google account", required=False)

    def __init__(self, team, *args, email_enabled=False, **kwargs):
        account = team.login_user
        super().__init__(
            *args,
            initial={
                "email": account.email if account else "",
                "active": account.is_active if account else True,
            },
            **kwargs,
        )
        if not email_enabled:
            self.fields.pop("send_email")
        else:
            self.order_fields(["email", "active", "send_email", "issue", "team_id", "unlink"])
        if not account:
            self.fields.pop("issue")
        if not account or not hasattr(account, "google_identity"):
            self.fields.pop("unlink")

    def clean(self):
        data = super().clean()
        secret = data.get("team_id")
        if data.get("send_email"):
            if not data.get("email") or not data.get("active"):
                raise ValidationError(
                    "Enter the team lead’s email and allow sign-in before sending."
                )
            if secret:
                raise ValidationError(
                    "Only a new, automatically generated password can be emailed."
                )
            data["issue"] = True
        if data.get("issue") and secret:
            raise ValidationError("Choose either a generated ID or a custom ID.")
        if secret:
            if len(secret) < 12:
                raise ValidationError("The private Team ID needs at least 12 characters.")
            validate_password(secret)
        return data


class EventForm(forms.ModelForm):
    google_client_id = forms.RegexField(
        label="Google Web client ID",
        required=False,
        max_length=250,
        regex=r"^[a-zA-Z0-9_-]+\.apps\.googleusercontent\.com$",
        help_text="Enter the public client ID only. Never enter a client secret.",
    )

    class Meta:
        model = Event
        fields = ["registration_open", "submissions_open", "google_client_id"]


class GateForm(forms.ModelForm):
    class Meta:
        model = Checkpoint
        fields = ["name", "opens", "closes"]
        labels = {
            "name": "Checkpoint name",
            "opens": "Check-in opens (IST)",
            "closes": "Check-in closes (IST)",
        }
        widgets = {
            k: forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"})
            for k in ("opens", "closes")
        }
