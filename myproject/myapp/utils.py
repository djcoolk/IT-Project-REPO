from datetime import timedelta

from django.utils import timezone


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
