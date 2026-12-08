from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import AccountProfile, City, Role


class RegistrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.city = City.objects.get(code='stockholm')
        cls.client_role = Role.objects.get(code='client')
        cls.creator_role = Role.objects.get(code='creator')
        cls.admin_role = Role.objects.get(code='administrator')

    def registration_data(self, **overrides):
        data = {
            'name': 'Alex Example',
            'city': self.city.pk,
            'role': self.client_role.pk,
            'email': 'alex@example.com',
            'password1': 'VeryStrongDrone!702',
            'password2': 'VeryStrongDrone!702',
        }
        data.update(overrides)
        return data

    def test_registration_page_shows_role_choices_and_city_selector(self):
        response = self.client.get(reverse('accounts:register'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'I want to hire a creator')
        self.assertContains(response, 'I am a creator')
        self.assertContains(response, 'Swedish city')
        self.assertContains(response, 'Stockholm')
        self.assertNotContains(response, 'Administrator')

    def test_client_registration_creates_profile_and_logs_user_in(self):
        response = self.client.post(
            reverse('accounts:register'),
            self.registration_data(),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        user = get_user_model().objects.get(email='alex@example.com')
        profile = AccountProfile.objects.get(user=user)
        self.assertEqual(user.first_name, 'Alex Example')
        self.assertTrue(user.check_password('VeryStrongDrone!702'))
        self.assertEqual(profile.city, self.city)
        self.assertEqual(profile.role, self.client_role)
        self.assertEqual(str(self.client.session['_auth_user_id']), str(user.pk))
        self.assertContains(response, 'Your Drishti account is ready.')

    def test_creator_registration_saves_creator_role(self):
        response = self.client.post(
            reverse('accounts:register'),
            self.registration_data(
                role=self.creator_role.pk,
                email='creator@example.com',
            ),
        )

        self.assertEqual(response.status_code, 302)
        user = get_user_model().objects.get(email='creator@example.com')
        self.assertEqual(user.account_profile.role, self.creator_role)

    def test_city_is_required(self):
        response = self.client.post(
            reverse('accounts:register'),
            self.registration_data(city=''),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This field is required.')
        self.assertFalse(get_user_model().objects.exists())

    def test_administrator_role_cannot_be_selected_for_public_registration(self):
        response = self.client.post(
            reverse('accounts:register'),
            self.registration_data(role=self.admin_role.pk),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(get_user_model().objects.exists())

    def test_duplicate_email_is_rejected(self):
        get_user_model().objects.create_user(
            username='alex@example.com',
            email='alex@example.com',
            password='AnotherStrong!702',
        )

        response = self.client.post(
            reverse('accounts:register'),
            self.registration_data(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'An account with this email already exists.')
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_password_mismatch_is_rejected(self):
        response = self.client.post(
            reverse('accounts:register'),
            self.registration_data(password2='DifferentPassword!702'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The passwords do not match.')
        self.assertFalse(get_user_model().objects.exists())
