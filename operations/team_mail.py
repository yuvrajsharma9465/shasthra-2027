"""Email a generated first-use credential only after the account transaction commits."""

from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from .models import Team


def mail_enabled(event):
    return settings.TEAM_EMAIL_ENABLED and not event.is_demo


def set_invitation(team, enabled):
    team.temporary_until = timezone.now() + timedelta(hours=24) if enabled else None
    team.mail_status = Team.MailStatus.PENDING if enabled else Team.MailStatus.NONE
    team.save(update_fields=["mail_status", "temporary_until"])


@sensitive_variables()
def send_invitation(team, password):
    """Only accept a fresh, generated password. Never put credentials in URLs or logs."""
    if team.mail_status != Team.MailStatus.PENDING or not mail_enabled(team.event):
        return False
    url = settings.PUBLIC_PORTAL_URL
    entry = (
        f"{url}{reverse('sign_in', args=['team'])}"
        if url
        else "Open the event portal and select Already a participant?"
    )
    body = (
        "Your Shasthra 2027 team account is ready.\n\n"
        f"Username (team name): {team.name}\n"
        f"Temporary password: {password}\n"
        f"Valid until {timezone.localtime(team.temporary_until):%d %b %Y, %H:%M} IST (24 hours).\n\n"
        f"{entry}\n"
        "Sign in with these details and choose a private Team ID as your new password. "
        "After activation the temporary password stops working.\n\n"
        "Do not forward this email. If you did not request access, contact the organiser."
    )
    try:
        accepted = (
            send_mail(
                "Shasthra 2027 | Your team login",
                body,
                settings.DEFAULT_FROM_EMAIL,
                [team.login_user.email],
                fail_silently=False,
            )
            == 1
        )
    except (OSError, ValueError, UnicodeError):
        accepted = False
    status = Team.MailStatus.SENT if accepted else Team.MailStatus.FAILED
    # A delayed SMTP response must not change a newer invitation or activation.
    updated = Team.objects.filter(
        pk=team.pk, mail_status=Team.MailStatus.PENDING, temporary_until=team.temporary_until
    ).update(mail_status=status)
    return bool(accepted and updated)
