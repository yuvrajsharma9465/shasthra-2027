import re
from ipaddress import ip_address
from urllib.parse import urlsplit

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.password_validation import (
    MinimumLengthValidator, get_default_password_validators, validate_password,
)
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from .models import Checkpoint, Event, Membership, Team
from .staff_google import ROLES

User = get_user_model()


def validate_team_password(password, user=None):
    if not 7 <= len(password) <= 12:
        raise ValidationError("Use 7–12 characters for the team password.")
    validators = [v for v in get_default_password_validators()
                  if not isinstance(v, MinimumLengthValidator)]
    validate_password(password, user, password_validators=validators)


class TeamPasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].help_text = "Use 7–12 characters, including letters."
        for name in ("new_password1", "new_password2"):
            self.fields[name].widget.attrs.update(minlength=7, maxlength=12)

    def validate_password_for_user(self, user, password_field_name="new_password2"):
        value = self.cleaned_data.get(password_field_name)
        if value:
            try:
                validate_team_password(value, user)
            except ValidationError as error:
                self.add_error(password_field_name, error)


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
            self.fields["username"].label = "Team username"
            self.fields["password"].label = "Team password"
        else:
            self.fields["username"].label = "Staff username"


class JoinForm(forms.Form):
    name = forms.CharField(label="Team name", max_length=80)
    track = forms.CharField(
        max_length=60, widget=forms.TextInput(attrs={"placeholder": "e.g. Sustainability"})
    )
    captain = forms.CharField(label="Team lead’s full name", max_length=90)
    members = forms.CharField(
        required=False,
        label="Other members (up to 4)",
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "One full name per line"}),
    )

    username = forms.RegexField(
        label="Team username",
        min_length=3,
        max_length=40,
        regex=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*\Z",
        widget=forms.TextInput(
            attrs={
                "autocomplete": "username",
                "autocapitalize": "none",
                "placeholder": "e.g. orbit_27",
            }
        ),
        help_text="3–40 characters. Use letters, numbers, periods, underscores or hyphens. Saved in lowercase.",
        error_messages={
            "invalid": "Start with a letter or number and use only letters, digits, dots, underscores or hyphens."
        },
    )
    password = forms.CharField(
        label="Team password",
        min_length=7,
        max_length=12,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Use 7–12 characters. Choose a new password just for this team.",
    )
    password_confirm = forms.CharField(
        label="Confirm team password",
        min_length=7,
        max_length=12,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, leader_email, **kwargs):
        super().__init__(*args, **kwargs)
        self.leader_email = leader_email

    def clean_username(self):
        return self.cleaned_data["username"].lower()

    def clean(self):
        data = super().clean()
        password = data.get("password")
        if password and data.get("password_confirm"):
            if password != data["password_confirm"]:
                self.add_error("password_confirm", "Passwords do not match.")
            elif not password.strip():
                self.add_error("password", "Enter a team password.")
            else:
                try:
                    validate_team_password(
                        password,
                        User(
                            username=data.get("username", ""),
                            email=self.leader_email,
                            first_name=data.get("captain", ""),
                            last_name=data.get("name", ""),
                        ),
                    )
                except ValidationError as exc:
                    self.add_error("password", exc)
        return data

    def clean_name(self):
        name = self.cleaned_data["name"]
        if any(c in name for c in "\r\n") or "://" in name or "www." in name.lower():
            raise ValidationError("Use a single line without web links for your team name.")
        return name

    def clean_members(self):
        names = [n.strip() for n in self.cleaned_data["members"].splitlines() if n.strip()]
        if len(names) > 4:
            raise ValidationError("A team can have up to 5 people including the lead.")
        if "team_size" in self.data and self.data["team_size"] != str(len(names) + 1):
            raise ValidationError("Enter one full name for every team member, including the lead above.")
        if any(len(n) > 90 for n in names):
            raise ValidationError("Keep each name within 90 characters.")
        return names


class ProjectForm(forms.ModelForm):
    submission = forms.URLField(
        label="GitHub repository URL",
        required=True,
        assume_scheme="https",
        validators=[URLValidator(schemes=["http", "https"])],
    )
    website = forms.URLField(
        label="Live website URL",
        assume_scheme="https",
        max_length=2048,
        widget=forms.URLInput(attrs={"placeholder": "https://your-project.example.org"}),
    )

    class Meta:
        model = Team
        fields = ["submission", "website"]

    def clean_website(self):
        link = self.cleaned_data["website"]
        url = urlsplit(link)
        host = (url.hostname or "").lower().rstrip(".")
        try:
            public = ip_address(host).is_global
        except ValueError:
            public = "." in host and not host.endswith((".local", ".localhost", ".internal"))
        if (
            url.scheme != "https" or not public or "@" in url.netloc or "\\" in link
            or host in ("github.com", "www.github.com", "gist.github.com")
        ):
            raise ValidationError("Enter the public HTTPS address of your deployed website.")
        return link

    def clean_submission(self):
        link = self.cleaned_data["submission"]
        if not link:
            raise ValidationError("Add your GitHub repository link.")
        url = urlsplit(link)
        if url.scheme != "https" or url.username or url.password:
            raise ValidationError("Enter an HTTPS project link without embedded credentials.")
        try:
            port = url.port
        except ValueError:
            raise ValidationError("Enter a valid HTTPS GitHub repository URL.") from None
        if (
            url.hostname != "github.com"
            or not re.fullmatch(r"/[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,104}/?", url.path)
            or url.path.rstrip("/").split("/")[-1] in (".", "..", ".git")
            or "@" in url.netloc or url.query or url.fragment
            or port not in (None, 443)
        ):
            raise ValidationError(
                "Enter a GitHub repository URL, such as https://github.com/organisation/repository."
            )
        return link.rstrip("/").removesuffix(".git")


class GoogleStaffForm(forms.Form):
    email = forms.EmailField(
        label="Google email",
        max_length=254,
        widget=forms.EmailInput(
            attrs={"placeholder": "name@gmail.com", "autocomplete": "off", "autocapitalize": "none"}
        ),
        help_text="Use the exact Gmail or Google Workspace address they will sign in with.",
    )
    role = forms.ChoiceField(choices=[("", "Choose a role")] + [(r.value, r.label) for r in ROLES])

    def __init__(self, item, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if item is not None:
            user = item.user
            self.initial.update(email=user.email, role=item.role)
            self.fields["first_name"] = forms.CharField(
                label="Display name",
                max_length=150,
                initial=user.first_name or user.email.split("@")[0],
            )
            self.fields["active"] = forms.BooleanField(
                label="Allow sign-in", required=False, initial=user.is_active
            )
            if user.has_usable_password() or hasattr(user, "google_identity"):
                self.fields["email"].disabled = True
                self.fields[
                    "email"
                ].help_text = "This address is locked. Disable access to revoke this login."
            if user.has_usable_password():
                self.fields["password_only"] = forms.BooleanField(
                    label="Disconnect Google and return to password sign-in", required=False
                )

    def clean_email(self):
        return self.cleaned_data["email"].lower()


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
        if (
            member
            and member.role in ROLES
            and not person.is_superuser
            and not person.is_staff
            and not hasattr(person, "google_identity")
        ):
            self.fields["direct_google"] = forms.BooleanField(
                label="Approve direct Google sign-in for this email",
                help_text="Verify the address first. Your staff member can then use Google on their first visit.",
                required=False,
            )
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
        if data.get("direct_google"):
            if data.get("role") not in ROLES:
                self.add_error(
                    "role", "Direct Google access is limited to judges, mentors and coordinators."
                )
            if not data.get("email"):
                self.add_error("email", "Enter the Google address to approve.")
            if data.get("password"):
                self.add_error(
                    "password", "Save a password change separately before approving Google access."
                )
        if data.get("password"):
            validate_password(
                data["password"],
                User(
                    **{k: data.get(k, "") for k in ("username", "first_name", "last_name", "email")}
                ),
            )
        return data


class TeamAccessForm(forms.Form):
    email = forms.EmailField(label="Team contact email", max_length=254, required=False)
    active = forms.BooleanField(label="Allow sign-in", required=False, initial=True)
    issue = forms.BooleanField(label="Generate a password to show once on screen", required=False)
    team_id = forms.CharField(
        label="Or set a custom password (optional)",
        required=False,
        min_length=7,
        max_length=12,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Use 7–12 characters. Never use a public team number.",
    )
    unlink = forms.BooleanField(label="Disconnect Google account", required=False)

    def __init__(self, team, *args, **kwargs):
        account = team.login_user
        super().__init__(
            *args,
            initial={
                "email": account.email if account else "",
                "active": account.is_active if account else True,
            },
            **kwargs,
        )
        if not account:
            self.fields.pop("issue")
        if not account or not hasattr(account, "google_identity"):
            self.fields.pop("unlink")
        else:
            self.fields["email"].disabled = True

    def clean(self):
        data = super().clean()
        secret = data.get("team_id")
        if data.get("issue") and secret:
            raise ValidationError("Choose either a generated password or a custom password.")
        if secret:
            validate_team_password(secret)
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
        fields = ["registration_open", "submissions_open", "announcement", "google_client_id"]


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
