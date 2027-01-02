from datetime import timedelta

from django import template

register = template.Library()


@register.filter
def add_class(field, css_class):
    return field.as_widget(attrs={'class': css_class})


@register.filter
def format_duration(value):
    """Render a timedelta as a friendly duration, e.g. '1 hour 30 minutes'."""
    if not isinstance(value, timedelta):
        return value
    total_minutes = int(value.total_seconds()) // 60
    hours, minutes = divmod(total_minutes, 60)
    parts = []
    if hours:
        parts.append(f"{hours} hour" + ("" if hours == 1 else "s"))
    if minutes:
        parts.append(f"{minutes} minute" + ("" if minutes == 1 else "s"))
    return " ".join(parts) if parts else "0 minutes"
