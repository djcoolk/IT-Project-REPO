from datetime import timedelta

from django.utils import timezone

MOOD_PERIODS = (
    ('morning', 0, 12),
    ('afternoon', 12, 17),
    ('evening', 17, 24),
)


def mood_period_for_hour(hour):
    """Return 'morning', 'afternoon' or 'evening' for an hour (0-23)."""
    for name, start, end in MOOD_PERIODS:
        if start <= hour < end:
            return name
    return None


def mood_period_bounds(now):
    """Return (period_name, start, end) aware datetimes for the local day."""
    local_now = timezone.localtime(now)
    period = mood_period_for_hour(local_now.hour)
    if period is None:
        return None, None, None

    bounds = {name: (start, end) for name, start, end in MOOD_PERIODS}
    start_hour, end_hour = bounds[period]
    day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        period,
        day_start + timedelta(hours=start_hour),
        day_start + timedelta(hours=end_hour),
    )


def streak_counter(user):
    """Update the user's daily login streak.

    Must be called before Django updates ``last_login`` (i.e. before
    ``auth_login``) so it compares against the previous login date.
    """
    today = timezone.localdate()

    if user.last_login is None:
        user.login_streak = 1
    else:
        if timezone.is_aware(user.last_login):
            last_login_date = timezone.localtime(user.last_login).date()
        else:
            last_login_date = user.last_login.date()

        if last_login_date == today:
            if not user.login_streak:
                user.login_streak = 1
        elif last_login_date == today - timedelta(days=1):
            user.login_streak = (user.login_streak or 0) + 1
        else:
            user.login_streak = 1

    user.save(update_fields=['login_streak'])
