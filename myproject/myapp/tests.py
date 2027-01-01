from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import CounsellorProfile, MoodTracking, Role, User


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
