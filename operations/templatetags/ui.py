from django import template
from django.templatetags.static import static
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def icon(name, size=18):
    return format_html(
        '<svg class="icon" width="{}" height="{}" aria-hidden="true"><use href="{}#{}"></use></svg>',
        size,
        size,
        static("icons.svg"),
        name,
    )


@register.filter
def initials(name):
    return "".join(w[0].upper() for w in name.split()[:2])


@register.filter
def shade(name):
    return sum(ord(x) for x in name) % 5


@register.filter
def console_groups(app_list):
    """Organise only entries Django has authorised for this user."""
    items = {m["object_name"]: m for app in app_list for m in app["models"]}
    for heading, names in [
        ("Registration", ("Event", "Team", "Participant")),
        ("Attendance", ("Checkpoint", "Attendance")),
        ("Judging & mentoring", ("Assignment", "MentorNote", "Evaluation")),
        ("Access control", ("Membership", "User", "Group")),
    ]:
        models = [items.pop(name) for name in names if name in items]
        if models:
            yield heading, models
    if items:
        yield "Other records", items.values()
