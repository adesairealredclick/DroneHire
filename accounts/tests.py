import re
import tempfile
from datetime import timedelta
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .models import (
    AccountProfile,
    City,
    PasswordResetOTP,
    PasswordResetRateLimit,
    Role,
)
from .views import (
    PASSWORD_RESET_OTP_SESSION_KEY,
    allow_password_reset_request,
)


class LoginAndSessionTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='alex@example.com',
            email='alex@example.com',
            password='OriginalStrong!702',
            is_active=True,
        )

    def login(self, **overrides):
        data = {
            'username': 'alex@example.com',
            'password': 'OriginalStrong!702',
        }
        data.update(overrides)
        return self.client.post(reverse('accounts:login'), data)

    def test_login_page_has_recovery_and_registration_links(self):
        response = self.client.get(reverse('accounts:login'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Forgot your password?')
        self.assertContains(response, 'Create an account')
        self.assertContains(response, 'Remember me')

    def test_email_login_is_case_insensitive_and_session_expires_on_close(self):
        response = self.login(username='Alex@Example.com')

        self.assertRedirects(response, reverse('panel:home'))
        self.assertEqual(
            str(self.client.session['_auth_user_id']),
            str(self.user.pk),
        )
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_remember_me_uses_configured_session_cookie_age(self):
        response = self.login(remember_me='on')

        self.assertRedirects(response, reverse('panel:home'))
        session = self.client.session
        self.assertFalse(session.get_expire_at_browser_close())
        self.assertGreater(session.get_expiry_age(), 0)

    def test_invalid_credentials_show_friendly_error(self):
        response = self.login(password='incorrect')

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'The email or password you entered is incorrect.',
        )
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_logout_requires_post_and_clears_session(self):
        self.login()

        get_response = self.client.get(reverse('accounts:logout'))
        self.assertEqual(get_response.status_code, 405)

        response = self.client.post(reverse('accounts:logout'))

        self.assertRedirects(response, reverse('accounts:login'))
        self.assertNotIn('_auth_user_id', self.client.session)


class ProfileManagementTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='alex@example.com',
            email='alex@example.com',
            first_name='Alex Example',
            password='OriginalStrong!702',
        )
        self.city = City.objects.get(code='stockholm')
        self.role = Role.objects.get(code='client')
        AccountProfile.objects.create(
            user=self.user,
            city=self.city,
            role=self.role,
        )
        self.client.force_login(self.user)

    def profile_data(self, **overrides):
        data = {
            'first_name': 'Alex Updated',
            'email': 'alex.updated@example.com',
            'city': self.city.pk,
            'bio': 'Drone operator and aerial photographer.',
        }
        data.update(overrides)
        return data

    def test_header_dropdown_shows_account_actions(self):
        response = self.client.get(reverse('accounts:profile'))

        self.assertContains(response, 'Alex Example')
        self.assertContains(response, 'Edit profile')
        self.assertContains(response, 'Change password')
        self.assertContains(response, 'Sign out')

    def test_header_uses_uploaded_profile_avatar(self):
        profile = self.user.account_profile
        profile.avatar = 'avatars/alex.png'
        profile.save(update_fields=['avatar'])

        response = self.client.get(reverse('accounts:profile'))

        self.assertContains(response, 'media/avatars/alex.png')

    def test_profile_requires_authentication(self):
        self.client.logout()

        response = self.client.get(reverse('accounts:profile'))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response.url)

    def test_profile_updates_account_details_and_bio(self):
        response = self.client.post(
            reverse('accounts:profile'),
            self.profile_data(),
        )

        self.assertRedirects(response, reverse('accounts:profile'))
        self.user.refresh_from_db()
        self.user.account_profile.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Alex Updated')
        self.assertEqual(self.user.email, 'alex.updated@example.com')
        self.assertEqual(self.user.username, 'alex.updated@example.com')
        self.assertEqual(self.user.account_profile.city, self.city)
        self.assertEqual(
            self.user.account_profile.bio,
            'Drone operator and aerial photographer.',
        )

    def test_profile_rejects_an_email_used_by_another_account(self):
        get_user_model().objects.create_user(
            username='other@example.com',
            email='other@example.com',
            password='AnotherStrong!702',
        )

        response = self.client.post(
            reverse('accounts:profile'),
            self.profile_data(email='other@example.com'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'An account with this email already exists.')
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'alex@example.com')

    def test_profile_requires_email(self):
        response = self.client.post(
            reverse('accounts:profile'),
            self.profile_data(email=''),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This field is required.')
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'alex@example.com')

    def test_profile_accepts_valid_avatar_upload(self):
        media_dir = tempfile.TemporaryDirectory()
        self.addCleanup(media_dir.cleanup)
        media_override = override_settings(MEDIA_ROOT=media_dir.name)
        media_override.enable()
        self.addCleanup(media_override.disable)
        image_buffer = BytesIO()
        Image.new('RGB', (32, 32), color='orange').save(
            image_buffer,
            format='PNG',
        )
        image_buffer.seek(0)
        data = self.profile_data()
        data['avatar'] = SimpleUploadedFile(
            'avatar.png',
            image_buffer.read(),
            content_type='image/png',
        )

        response = self.client.post(reverse('accounts:profile'), data)

        self.assertRedirects(response, reverse('accounts:profile'))
        self.user.account_profile.refresh_from_db()
        self.assertTrue(self.user.account_profile.avatar)
        self.assertTrue(self.user.account_profile.avatar.storage.exists(
            self.user.account_profile.avatar.name,
        ))

    def test_change_password_keeps_user_signed_in(self):
        response = self.client.post(
            reverse('accounts:change_password'),
            {
                'old_password': 'OriginalStrong!702',
                'new_password1': 'NewSecurePassword!835',
                'new_password2': 'NewSecurePassword!835',
            },
        )

        self.assertRedirects(response, reverse('accounts:profile'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('NewSecurePassword!835'))
        self.assertEqual(
            str(self.client.session['_auth_user_id']),
            str(self.user.pk),
        )
        self.assertEqual(
            self.client.get(reverse('accounts:profile')).status_code,
            200,
        )

    def test_change_password_rejects_wrong_current_password(self):
        response = self.client.post(
            reverse('accounts:change_password'),
            {
                'old_password': 'incorrect',
                'new_password1': 'NewSecurePassword!835',
                'new_password2': 'NewSecurePassword!835',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Your old password was entered incorrectly.')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('OriginalStrong!702'))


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
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        self.assertContains(response, 'Your Drishti account is ready.')

        self.client.logout()
        login_response = self.client.post(
            reverse('accounts:login'),
            {
                'username': 'alex@example.com',
                'password': 'VeryStrongDrone!702',
            },
        )

        self.assertRedirects(login_response, reverse('panel:home'))
        self.assertEqual(str(self.client.session['_auth_user_id']), str(user.pk))
        self.assertEqual(user.account_profile.role.code, 'client')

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
        self.assertEqual(user.account_profile.role.code, 'creator')
        self.assertEqual(str(self.client.session['_auth_user_id']), str(user.pk))
        self.assertTrue(self.client.session.get_expire_at_browser_close())

        self.client.logout()
        login_response = self.client.post(
            reverse('accounts:login'),
            {
                'username': 'creator@example.com',
                'password': 'VeryStrongDrone!702',
            },
        )

        self.assertRedirects(login_response, reverse('panel:home'))
        self.assertEqual(str(self.client.session['_auth_user_id']), str(user.pk))
        self.assertEqual(user.account_profile.role.code, 'creator')

    def test_city_is_required(self):
        response = self.client.post(
            reverse('accounts:register'),
            self.registration_data(city=''),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This field is required.')
        self.assertFalse(get_user_model().objects.exists())

    def test_city_must_be_in_the_available_city_list(self):
        response = self.client.post(
            reverse('accounts:register'),
            self.registration_data(city='999999'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Select a valid choice.')
        self.assertFalse(get_user_model().objects.exists())

    def test_every_registration_field_is_required(self):
        for field in (
            'name',
            'email',
            'city',
            'role',
            'password1',
            'password2',
        ):
            with self.subTest(field=field):
                response = self.client.post(
                    reverse('accounts:register'),
                    self.registration_data(**{field: ''}),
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
            email='Alex@Example.com',
            password='AnotherStrong!702',
        )

        response = self.client.post(
            reverse('accounts:register'),
            self.registration_data(email='aLeX@example.com'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'An account with this email already exists.')
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_password_policy_rejects_common_numeric_and_personal_passwords(self):
        invalid_passwords = (
            ('password', 'This password is too common.'),
            ('12345678', 'This password is entirely numeric.'),
            (
                'alex@example.com',
                'The password is too similar to the first name.',
            ),
        )
        for password, error in invalid_passwords:
            with self.subTest(password=password):
                response = self.client.post(
                    reverse('accounts:register'),
                    self.registration_data(
                        password1=password,
                        password2=password,
                    ),
                )

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, error)
                self.assertFalse(get_user_model().objects.exists())

    def test_password_mismatch_is_rejected(self):
        response = self.client.post(
            reverse('accounts:register'),
            self.registration_data(password2='DifferentPassword!702'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The passwords do not match.')
        self.assertFalse(get_user_model().objects.exists())


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class PasswordResetTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(
            username='alex@example.com',
            email='alex@example.com',
            password='OriginalStrong!702',
            is_active=True,
        )

    def request_code(self, email='alex@example.com'):
        return self.client.post(
            reverse('accounts:request_password_reset'),
            {'email': email},
        )

    def sent_code(self):
        match = re.search(r'\b(\d{6})\b', mail.outbox[0].body)
        self.assertIsNotNone(match)
        return match.group(1)

    def test_reset_flow_verifies_code_and_updates_password(self):
        response = self.request_code()

        self.assertRedirects(response, reverse('accounts:verify_password_reset'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(PasswordResetOTP.objects.filter(user=self.user).count(), 1)

        response = self.client.post(
            reverse('accounts:verify_password_reset'),
            {'code': self.sent_code()},
        )
        self.assertRedirects(response, reverse('accounts:set_new_password'))

        response = self.client.post(
            reverse('accounts:set_new_password'),
            {
                'password1': 'NewStrongPassword!835',
                'password2': 'NewStrongPassword!835',
            },
        )

        self.assertRedirects(
            response,
            reverse('accounts:password_reset_complete'),
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('NewStrongPassword!835'))
        self.assertFalse(PasswordResetOTP.objects.filter(user=self.user).exists())

    def test_unknown_email_gets_same_confirmation_without_sending_email(self):
        unknown_response = self.request_code('missing@example.com')

        self.assertRedirects(
            unknown_response,
            reverse('accounts:verify_password_reset'),
        )
        self.assertEqual(PasswordResetOTP.objects.count(), 0)
        self.assertEqual(mail.outbox, [])

        known_response = self.request_code()
        self.assertEqual(known_response.status_code, unknown_response.status_code)
        self.assertEqual(known_response.url, unknown_response.url)
        self.assertEqual(
            list(known_response.wsgi_request._messages)[0].message,
            list(unknown_response.wsgi_request._messages)[0].message,
        )

    def test_expired_code_is_rejected(self):
        self.request_code()
        otp = PasswordResetOTP.objects.get(user=self.user)
        PasswordResetOTP.objects.filter(pk=otp.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        response = self.client.post(
            reverse('accounts:verify_password_reset'),
            {'code': self.sent_code()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This code is invalid or expired.')

    def test_five_invalid_codes_exhaust_the_otp(self):
        self.request_code()

        for _ in range(5):
            response = self.client.post(
                reverse('accounts:verify_password_reset'),
                {'code': '000000'},
            )
            self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse('accounts:verify_password_reset'),
            {'code': self.sent_code()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This code is invalid or expired.')
        self.assertNotIn(PASSWORD_RESET_OTP_SESSION_KEY, self.client.session)

    def test_email_limit_is_five_and_database_still_blocks_after_cache_clear(self):
        now = timezone.now()
        for _ in range(5):
            self.assertTrue(
                allow_password_reset_request('alex@example.com', '192.0.2.1', now),
            )

        cache.clear()

        self.assertFalse(
            allow_password_reset_request(' alex@EXAMPLE.com ', '192.0.2.1', now),
        )
        self.assertEqual(
            PasswordResetRateLimit.objects.get(scope='email').count,
            5,
        )

    def test_ip_limit_is_twenty_per_hour(self):
        now = timezone.now()
        for index in range(20):
            self.assertTrue(
                allow_password_reset_request(
                    f'user{index}@example.com',
                    '192.0.2.2',
                    now,
                ),
            )

        self.assertFalse(
            allow_password_reset_request('last@example.com', '192.0.2.2', now),
        )
