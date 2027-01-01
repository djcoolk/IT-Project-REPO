from datetime import timedelta
import re

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    Booking,
    CounsellorAvailability,
    CounsellorProfile,
    MoodTracking,
    Role,
    User,
)


class AuthTests(TestCase):
    def setUp(self):
        self.user_role = Role.objects.get(role_id=1)
        self.counsellor_role = Role.objects.get(role_id=2)

    def _register_user(self, email='new@example.com', password='testpass123', counsellor=False):
        data = {
            'email': email,
            'password1': password,
            'password2': password,
        }
        if counsellor:
            data['role'] = 'on'
        response = self.client.post('/register/', data)
        self.assertRedirects(response, '/register/?step=2')

        response = self.client.post('/register/?step=2', {
            'first_name': 'Test',
            'last_name': 'User',
        })
        self.assertRedirects(response, '/register/?step=3')

        response = self.client.post('/register/?step=3', {
            'location': 'Testville',
            'bio': 'Hello world',
        })
        if counsellor:
            self.assertRedirects(response, '/register/?step=4')
            response = self.client.post('/register/?step=4', {
                'specialization': 'Stress',
                'qualification': 'MSc',
                'experience_years': 3,
                'bio': 'Counsellor bio',
            })
            self.assertRedirects(
                response, '/register/?step=complete', fetch_redirect_response=False
            )

        response = self.client.get('/register/?step=complete')
        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)
        return User.objects.get(email=email)

    def test_register_regular_user(self):
        user = self._register_user()
        self.assertEqual(user.role, self.user_role)
        self.assertEqual(user.location, 'Testville')
        self.assertEqual(user.bio, 'Hello world')
        self.assertEqual(user.login_streak, 1)
        self.assertNotIn('password_hash', self.client.session)
        self.assertFalse(hasattr(user, 'counsellorprofile'))

    def test_register_counsellor(self):
        user = self._register_user(email='counsellor@example.com', counsellor=True)
        self.assertEqual(user.role, self.counsellor_role)
        self.assertTrue(CounsellorProfile.objects.filter(user=user).exists())
        self.assertEqual(user.counsellorprofile.specialization, 'Stress')

    def test_login_updates_streak(self):
        user = User.objects.create_user(
            email='streak@example.com',
            password='testpass123',
            first_name='Streak',
            last_name='Tester',
            role=self.user_role,
        )
        user.login_streak = 3
        user.last_login = timezone.now() - timedelta(days=1)
        user.save()

        response = self.client.post('/login/', {
            'email': 'streak@example.com',
            'password': 'testpass123',
        })
        self.assertRedirects(response, reverse('home'))
        user.refresh_from_db()
        self.assertEqual(user.login_streak, 4)

    def test_login_same_day_keeps_streak(self):
        user = User.objects.create_user(
            email='same@example.com',
            password='testpass123',
            first_name='Same',
            last_name='Day',
            role=self.user_role,
        )
        user.login_streak = 3
        user.last_login = timezone.now()
        user.save()

        self.client.post('/login/', {
            'email': 'same@example.com',
            'password': 'testpass123',
        })
        user.refresh_from_db()
        self.assertEqual(user.login_streak, 3)

    def test_new_login_starts_streak(self):
        user = User.objects.create_user(
            email='fresh@example.com',
            password='testpass123',
            first_name='Fresh',
            last_name='User',
            role=self.user_role,
        )
        self.client.post('/login/', {
            'email': 'fresh@example.com',
            'password': 'testpass123',
        })
        user.refresh_from_db()
        self.assertEqual(user.login_streak, 1)

    def test_login_required_redirects_to_login(self):
        response = self.client.get('/home/')
        self.assertRedirects(response, reverse('login') + '?next=/home/')

    def test_role_redirects(self):
        regular = User.objects.create_user(
            email='regular@example.com',
            password='testpass123',
            first_name='Regular',
            last_name='User',
            role=self.user_role,
        )
        counsellor = User.objects.create_user(
            email='counsellor2@example.com',
            password='testpass123',
            first_name='Counsellor',
            last_name='User',
            role=self.counsellor_role,
        )
        CounsellorProfile.objects.create(
            user=counsellor,
            specialization='Stress',
            qualification='MSc',
            experience_years=3,
        )

        self.client.force_login(regular)
        response = self.client.get(reverse('counsellor_home'))
        self.assertRedirects(response, reverse('home'))

        self.client.force_login(counsellor)
        response = self.client.get(reverse('home'))
        self.assertRedirects(response, reverse('counsellor_home'))


class MoodTrackingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='mood@example.com',
            password='testpass123',
            first_name='Mood',
            last_name='User',
            role=Role.objects.get(role_id=1),
        )
        self.client.force_login(self.user)

    def test_records_mood(self):
        response = self.client.post(reverse('home'), {'mood_value': '4'})
        self.assertRedirects(response, reverse('home'))
        self.assertEqual(MoodTracking.objects.filter(user=self.user).count(), 1)
        self.assertEqual(MoodTracking.objects.get(user=self.user).mood, 4)

    def test_duplicate_mood_in_same_period_ignored(self):
        self.client.post(reverse('home'), {'mood_value': '4'})
        self.client.post(reverse('home'), {'mood_value': '2'})
        self.assertEqual(MoodTracking.objects.filter(user=self.user).count(), 1)
        self.assertEqual(MoodTracking.objects.get(user=self.user).mood, 4)

    def test_invalid_mood_rejected(self):
        self.client.post(reverse('home'), {'mood_value': '9'})
        self.client.post(reverse('home'), {'mood_value': 'abc'})
        self.assertEqual(MoodTracking.objects.filter(user=self.user).count(), 0)

    def test_home_context_contains_mood_grid(self):
        MoodTracking.objects.create(user=self.user, mood=5)
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        mood_data = response.context['mood_data']
        self.assertEqual(len(mood_data), 7)
        entries = [
            value
            for periods in mood_data.values()
            for value in periods.values()
            if value is not None
        ]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['mood'], 5)
        self.assertEqual(entries[0]['color'], '#32CD32')


class ProfileTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='profile@example.com',
            password='testpass123',
            first_name='Old',
            last_name='Name',
            role=Role.objects.get(role_id=1),
        )
        self.client.force_login(self.user)

    def test_profile_picture_is_blank_by_default(self):
        self.assertFalse(self.user.profile_picture)

    def test_details_page_loads_with_default_image(self):
        response = self.client.get(reverse('user_details'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'default-profile.png')

    def test_update_profile_details(self):
        response = self.client.post(reverse('user_details'), {
            'first_name': 'New',
            'last_name': 'Person',
            'email': 'profile@example.com',
            'location': 'Newplace',
            'bio': 'Updated bio',
        })
        self.assertRedirects(response, reverse('home'))
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'New')
        self.assertEqual(self.user.location, 'Newplace')
        self.assertEqual(self.user.bio, 'Updated bio')


class BookingTests(TestCase):
    def setUp(self):
        self.user_role = Role.objects.get(role_id=1)
        self.counsellor_role = Role.objects.get(role_id=2)
        self.user = User.objects.create_user(
            email='client@example.com',
            password='testpass123',
            first_name='Client',
            last_name='One',
            role=self.user_role,
        )
        self.other_user = User.objects.create_user(
            email='client2@example.com',
            password='testpass123',
            first_name='Client',
            last_name='Two',
            role=self.user_role,
        )
        counsellor_user = User.objects.create_user(
            email='counsellor@example.com',
            password='testpass123',
            first_name='Counsel',
            last_name='One',
            role=self.counsellor_role,
        )
        self.counsellor = CounsellorProfile.objects.create(
            user=counsellor_user,
            specialization='Stress',
            qualification='MSc',
            experience_years=5,
            bio='Counsellor bio',
        )
        slot_date = timezone.localdate() + timedelta(days=7)
        self.slot1 = CounsellorAvailability.objects.create(
            counsellor=self.counsellor,
            date=slot_date,
            start_time='09:00',
            duration=timedelta(hours=1),
        )
        self.slot2 = CounsellorAvailability.objects.create(
            counsellor=self.counsellor,
            date=slot_date + timedelta(days=1),
            start_time='12:00',
            duration=timedelta(hours=1),
        )

    def _book(self, user, slot):
        self.client.force_login(user)
        return self.client.post(
            reverse('book_session', args=[self.counsellor.counsellor_id]),
            {'session_id': slot.availability},
        )

    def test_professionals_lists_counsellor_and_books_by_profile_id(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('professionals'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Counsel One')
        self.assertContains(
            response,
            reverse('book_session', args=[self.counsellor.counsellor_id]),
        )

    def test_counsellor_sets_availability_and_duplicate_is_rejected(self):
        self.client.force_login(self.counsellor.user)
        data = {
            'date': (timezone.localdate() + timedelta(days=10)).isoformat(),
            'start_time': '15:00',
            'duration': '01:00:00',
        }
        response = self.client.post(reverse('set_availability'), data)
        self.assertRedirects(response, reverse('set_availability'))
        self.assertTrue(
            CounsellorAvailability.objects.filter(
                counsellor=self.counsellor,
                start_time='15:00',
            ).exists()
        )
        count_before = CounsellorAvailability.objects.filter(
            counsellor=self.counsellor
        ).count()
        self.client.post(reverse('set_availability'), data)
        self.assertEqual(
            CounsellorAvailability.objects.filter(counsellor=self.counsellor).count(),
            count_before,
        )

    def test_book_slot_creates_booking_and_blocks_slot(self):
        response = self._book(self.user, self.slot1)
        self.assertRedirects(response, reverse('view_bookings'))
        booking = Booking.objects.get()
        self.assertEqual(booking.user, self.user)
        self.assertEqual(booking.availability, self.slot1)
        self.assertEqual(booking.date, self.slot1.date)
        self.assertEqual(booking.status, 'pending')
        self.slot1.refresh_from_db()
        self.assertFalse(self.slot1.is_available)

    def test_double_booking_is_rejected(self):
        self._book(self.user, self.slot1)
        response = self._book(self.other_user, self.slot1)
        self.assertRedirects(
            response,
            reverse('book_session', args=[self.counsellor.counsellor_id]),
        )
        self.assertEqual(Booking.objects.count(), 1)
        self.slot1.refresh_from_db()
        self.assertFalse(self.slot1.is_available)

    def test_cancel_booking_releases_slot(self):
        self._book(self.user, self.slot1)
        booking = Booking.objects.get()
        response = self.client.post(
            reverse('view_bookings'), {'booking_id': booking.booking_id}
        )
        self.assertRedirects(response, reverse('view_bookings'))
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'canceled')
        self.slot1.refresh_from_db()
        self.assertTrue(self.slot1.is_available)

    def test_user_rebook_swaps_slots(self):
        self._book(self.user, self.slot1)
        booking = Booking.objects.get()
        response = self.client.post(
            reverse('user_rebook', args=[booking.booking_id]),
            {'new_availability': self.slot2.availability},
        )
        self.assertRedirects(response, reverse('view_bookings'))
        booking.refresh_from_db()
        self.assertEqual(booking.availability, self.slot2)
        self.assertEqual(booking.date, self.slot2.date)
        self.slot1.refresh_from_db()
        self.slot2.refresh_from_db()
        self.assertTrue(self.slot1.is_available)
        self.assertFalse(self.slot2.is_available)

    def test_user_rebook_rejects_other_counsellors_slot(self):
        other_counsellor_user = User.objects.create_user(
            email='othercounsellor@example.com',
            password='testpass123',
            first_name='Other',
            last_name='Counsellor',
            role=self.counsellor_role,
        )
        other_profile = CounsellorProfile.objects.create(
            user=other_counsellor_user,
            specialization='Career',
            qualification='MSc',
            experience_years=2,
        )
        other_slot = CounsellorAvailability.objects.create(
            counsellor=other_profile,
            date=timezone.localdate() + timedelta(days=12),
            start_time='09:00',
            duration=timedelta(hours=1),
        )
        self._book(self.user, self.slot1)
        booking = Booking.objects.get()
        response = self.client.post(
            reverse('user_rebook', args=[booking.booking_id]),
            {'new_availability': other_slot.availability},
        )
        self.assertRedirects(response, reverse('user_rebook', args=[booking.booking_id]))
        booking.refresh_from_db()
        self.assertEqual(booking.availability, self.slot1)
        other_slot.refresh_from_db()
        self.assertTrue(other_slot.is_available)

    def test_counsellor_rebook_and_cancel(self):
        self._book(self.user, self.slot1)
        booking = Booking.objects.get()
        self.client.force_login(self.counsellor.user)

        response = self.client.post(
            reverse('counsellor_rebook', args=[booking.booking_id]),
            {'new_availability': self.slot2.availability},
        )
        self.assertRedirects(response, reverse('counsellor_home'))
        booking.refresh_from_db()
        self.assertEqual(booking.availability, self.slot2)
        self.slot1.refresh_from_db()
        self.slot2.refresh_from_db()
        self.assertTrue(self.slot1.is_available)
        self.assertFalse(self.slot2.is_available)

        response = self.client.post(
            reverse('counsellor_cancel_booking', args=[booking.booking_id])
        )
        self.assertRedirects(response, reverse('counsellor_home'))
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'canceled')
        self.slot2.refresh_from_db()
        self.assertTrue(self.slot2.is_available)

    def test_regular_user_blocked_from_counsellor_routes(self):
        self._book(self.user, self.slot1)
        booking = Booking.objects.get()
        self.client.force_login(self.user)
        response = self.client.get(reverse('set_availability'))
        self.assertRedirects(response, reverse('home'))
        response = self.client.post(
            reverse('counsellor_cancel_booking', args=[booking.booking_id])
        )
        self.assertRedirects(response, reverse('home'))
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'pending')

    def test_editing_booked_slot_is_blocked(self):
        self._book(self.user, self.slot1)
        self.client.force_login(self.counsellor.user)
        response = self.client.get(
            reverse('edit_availability', args=[self.slot1.availability])
        )
        self.assertRedirects(response, reverse('counsellor_home'))
        response = self.client.get(
            reverse('edit_availability', args=[self.slot2.availability])
        )
        self.assertEqual(response.status_code, 200)


class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='reset@example.com',
            password='oldpass123',
            first_name='Reset',
            last_name='User',
            role=Role.objects.get(role_id=1),
        )

    def _get_reset_link(self):
        self.client.post(reverse('password_reset'), {'email': self.user.email})
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r'/reset/[^\s]+', mail.outbox[0].body)
        self.assertIsNotNone(match)
        return match.group(0).rstrip('.')

    def test_reset_request_unknown_email_sends_nothing(self):
        response = self.client.post(
            reverse('password_reset'), {'email': 'nobody@example.com'}
        )
        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 0)

    def _get_set_password_url(self):
        link = self._get_reset_link()
        response = self.client.get(link, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'new_password1')
        if response.redirect_chain:
            return response.redirect_chain[-1][0]
        return link

    def test_full_password_reset_flow(self):
        set_url = self._get_set_password_url()
        response = self.client.post(set_url, {
            'new_password1': 'newpass456',
            'new_password2': 'newpass456',
        }, follow=True)
        self.assertRedirects(response, reverse('password_reset_complete'))

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('newpass456'))
        self.assertFalse(
            self.client.login(email=self.user.email, password='oldpass123')
        )
        self.assertTrue(
            self.client.login(email=self.user.email, password='newpass456')
        )

    def test_mismatched_passwords_show_error(self):
        set_url = self._get_set_password_url()
        response = self.client.post(set_url, {
            'new_password1': 'newpass456',
            'new_password2': 'different789',
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('oldpass123'))
