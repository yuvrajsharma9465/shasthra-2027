import secrets

from django import forms
from django.core.validators import URLValidator

from .models import CRITERIA, Evaluation, Participant, Team


class TeamForm(forms.ModelForm):
    class Meta:
        model = Team
        fields = ["name", "track", "project", "submission"]
        labels = {"project": "Project title", "submission": "Project link"}

    submission = forms.URLField(
        label="Project link",
        required=False,
        assume_scheme="https",
        validators=[URLValidator(schemes=["https", "http"])],
    )

    def clean_name(self):
        name = self.cleaned_data["name"]
        if (
            Team.objects.filter(event=self.instance.event, name__iexact=name)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError("That team name already exists.")
        if (
            Team.objects.filter(
                event=self.instance.event,
                login_user__username=Team.login_key(self.instance.event_id, name),
            )
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError("A team already uses that sign-in name.")
        return name


class PersonForm(forms.ModelForm):
    class Meta:
        model = Participant
        fields = ["name", "registration", "team"]

    def __init__(self, event, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.fields["registration"].required = False
            self.fields["registration"].help_text = "Leave blank to generate a registration ID."
            self.fields[
                "team"
            ].help_text = "Team members share one login. This adds a person to the roster."
        self.fields["team"].queryset = Team.objects.filter(event=event).order_by("name")

    def clean_registration(self):
        value = self.cleaned_data["registration"].upper() or "SH-" + secrets.token_hex(6).upper()
        if Participant.all_objects.filter(
            event_id=self.instance.event_id, registration=value, deleted_at__isnull=False
        ).exists():
            raise forms.ValidationError(
                "This ID is in Deleted participants. Restore the entry or choose a different ID."
            )
        return value


class ScoreForm(forms.ModelForm):
    version = forms.IntegerField(widget=forms.HiddenInput, min_value=0, initial=0)

    class Meta:
        model = Evaluation
        fields = [*CRITERIA, "feedback"]
        widgets = {"feedback": forms.Textarea(attrs={"rows": 3})}


class ManualForm(forms.Form):
    reason = forms.CharField(
        max_length=180, required=False, label="Note (optional for live attendance)"
    )
    arrived_at = forms.DateTimeField(
        required=False,
        label="Arrival time (IST, optional)",
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
    )

    def clean(self):
        data = super().clean()
        if not data.get("reason"):
            if data.get("arrived_at"):
                self.add_error("reason", "Add a reason when recording a previous arrival.")
            else:
                data["reason"] = "In-person roll call"
        return data
