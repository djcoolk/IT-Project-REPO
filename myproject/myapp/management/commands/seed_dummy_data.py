from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from myapp.models import (
    Booking,
    CounsellorAvailability,
    CounsellorProfile,
    MoodTracking,
    Role,
    User,
)

PASSWORD = 'password123'

USERS = [
    {
        'email': 'alice@example.com',
        'first_name': 'Alice',
        'last_name': 'Mensah',
        'location': 'Accra',
        'bio': 'Student learning to manage exam stress.',
    },
    {
        'email': 'bob@example.com',
        'first_name': 'Bob',
        'last_name': 'Osei',
        'location': 'Kumasi',
        'bio': 'Works full time and wants better work-life balance.',
    },
    {
        'email': 'chloe@example.com',
        'first_name': 'Chloe',
        'last_name': 'Boateng',
        'location': 'Takoradi',
        'bio': 'Enjoys journalling and mindfulness.',
    },
    {
        'email': 'daniel@example.com',
        'first_name': 'Daniel',
        'last_name': 'Asante',
        'location': 'Tamale',
        'bio': 'New to therapy and looking for support with anxiety.',
    },
    {
        'email': 'esi@example.com',
        'first_name': 'Esi',
        'last_name': 'Appiah',
        'location': 'Cape Coast',
        'bio': 'Values regular self-care and mood tracking.',
    },
]

COUNSELLORS = [
    {
        'email': 'ama@example.com',
        'first_name': 'Ama',
        'last_name': 'Owusu',
        'location': 'Accra',
        'bio': 'Clinical psychologist supporting stress and anxiety.',
        'specialization': 'Stress and Anxiety',
        'qualification': 'MSc Clinical Psychology',
        'experience_years': 8,
    },
    {
        'email': 'kofi@example.com',
        'first_name': 'Kofi',
        'last_name': 'Adjei',
        'location': 'Kumasi',
        'bio': 'Counsellor focused on career and academic challenges.',
        'specialization': 'Career and Academic',
        'qualification': 'MPhil Counselling',
        'experience_years': 5,
    },
    {
        'email': 'yaa@example.com',
        'first_name': 'Yaa',
        'last_name': 'Darko',
        'location': 'Accra',
        'bio': 'Experienced therapist helping with relationships and grief.',
        'specialization': 'Relationships and Grief',
        'qualification': 'PhD Psychology',
        'experience_years': 12,
    },
]

# (days from today, start time) for each counsellor's demo slots.
SLOT_PLAN = [
    (2, '09:00'),
    (3, '12:00'),
    (5, '15:00'),
    (7, '18:00'),
]

# (user email, counsellor email, days from today, start time)
BOOKING_PLAN = [
    ('alice@example.com', 'ama@example.com', 2, '09:00'),
    ('bob@example.com', 'ama@example.com', 3, '12:00'),
    ('chloe@example.com', 'kofi@example.com', 2, '09:00'),
    ('daniel@example.com', 'kofi@example.com', 5, '15:00'),
    ('esi@example.com', 'yaa@example.com', 3, '12:00'),
]


class Command(BaseCommand):
    help = 'Create demo accounts, availability slots, bookings and mood history.'

    @transaction.atomic
    def handle(self, *args, **options):
        user_role, _ = Role.objects.get_or_create(
            role_id=1, defaults={'role_name': 'user'}
        )
        counsellor_role, _ = Role.objects.get_or_create(
            role_id=2, defaults={'role_name': 'counsellor'}
        )

        users = {}
        for data in USERS:
            user, _ = User.objects.update_or_create(
                email=data['email'],
                defaults={
                    'first_name': data['first_name'],
                    'last_name': data['last_name'],
                    'location': data['location'],
                    'bio': data['bio'],
                    'role': user_role,
                    'is_active': True,
                },
            )
            user.set_password(PASSWORD)
            user.save(update_fields=['password'])
            users[data['email']] = user

        counsellor_profiles = {}
        for data in COUNSELLORS:
            user, _ = User.objects.update_or_create(
                email=data['email'],
                defaults={
                    'first_name': data['first_name'],
                    'last_name': data['last_name'],
                    'location': data['location'],
                    'bio': data['bio'],
                    'role': counsellor_role,
                    'is_active': True,
                },
            )
            user.set_password(PASSWORD)
            user.save(update_fields=['password'])
            users[data['email']] = user

            profile, _ = CounsellorProfile.objects.update_or_create(
                user=user,
                defaults={
                    'specialization': data['specialization'],
                    'qualification': data['qualification'],
                    'experience_years': data['experience_years'],
                    'bio': data['bio'],
                },
            )
            counsellor_profiles[data['email']] = profile

        today = timezone.localdate()
        slots = {}
        for counsellor_email, profile in counsellor_profiles.items():
            for day_offset, start_time in SLOT_PLAN:
                slot, _ = CounsellorAvailability.objects.update_or_create(
                    counsellor=profile,
                    date=today + timedelta(days=day_offset),
                    start_time=time.fromisoformat(start_time),
                    defaults={
                        'duration': timedelta(hours=1),
                        'is_available': True,
                    },
                )
                slots[(counsellor_email, day_offset, start_time)] = slot

        for user_email, counsellor_email, day_offset, start_time in BOOKING_PLAN:
            slot = slots[(counsellor_email, day_offset, start_time)]
            Booking.objects.update_or_create(
                availability=slot,
                defaults={
                    'user': users[user_email],
                    'date': slot.date,
                    'status': 'pending',
                },
            )
            slot.is_available = False
            slot.save(update_fields=['is_available'])

        # Seed deterministic mood entries for the last five days (yesterday back)
        # for regular users, leaving today open so mood tracking can be tested.
        # `timestamp` uses auto_now_add, so it is set with a follow-up update.
        tz = timezone.get_current_timezone()
        mood_count = 0
        for user_index, data in enumerate(USERS):
            user = users[data['email']]
            for day_offset in range(1, 6):
                day = today - timedelta(days=day_offset)
                for period_index, hour in ((0, 9), (1, 15), (2, 19)):
                    if (user_index + day_offset + period_index) % 3 == 0:
                        continue
                    mood = ((user_index + day_offset + period_index) % 5) + 1
                    timestamp = timezone.make_aware(
                        datetime.combine(day, time(hour, 0)), tz
                    )
                    entry = MoodTracking.objects.filter(
                        user=user, timestamp=timestamp
                    ).first()
                    if entry is None:
                        entry = MoodTracking.objects.create(user=user, mood=mood)
                        MoodTracking.objects.filter(pk=entry.pk).update(
                            timestamp=timestamp
                        )
                    elif entry.mood != mood:
                        entry.mood = mood
                        entry.save(update_fields=['mood'])
                    mood_count += 1

        self.stdout.write(self.style.SUCCESS('Demo data seeded successfully.'))
        self.stdout.write(
            f'Accounts: {len(USERS)} users, {len(COUNSELLORS)} counsellors '
            f'(password: {PASSWORD})'
        )
        self.stdout.write(f'Availability slots: {len(slots)}')
        self.stdout.write(f'Pending bookings: {len(BOOKING_PLAN)}')
        self.stdout.write(f'Mood entries: {mood_count}')
        for account in USERS + COUNSELLORS:
            self.stdout.write(f"  - {account['email']} ({account['first_name']} {account['last_name']})")
