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

    def __init__(self, *args, invite=False, **kwargs):
        super().__init__(*args, **kwargs)
        if invite and not self.instance.pk:
            self.fields["lead_email"] = forms.EmailField(
                label="Team lead’s email (optional)",
                max_length=254,
                required=False,
                help_text="Enter an address to email the team login immediately. Leave blank for a roster entry only.",
            )
            self.order_fields(["name", "track", "lead_email", "project", "submission"])

    def clean_name(self):
        name = self.cleaned_data["name"]
        if (
            Team.objects.filter(event=self.instance.event, name__iexact=name)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError("That team name already exists.")
        return name


class PersonForm(forms.ModelForm):
    class Meta:
        model = Participant
        fields = ["name", "registration", "team"]

    def __init__(self, event, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.fields[
                "team"
            ].help_text = "Attendance records use one account per team. Send login details from Accounts & roles → Participant teams."
        self.fields["team"].queryset = Team.objects.filter(event=event).order_by("name")

    def clean_registration(self):
        return self.cleaned_data["registration"].upper()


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
