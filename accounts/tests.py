import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import AccountProfile, City, EmailOTP, Role


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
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

    def code_from_email(self):
        match = re.search(r'verification code is (\d{6})', mail.outbox[-1].body)
        self.assertIsNotNone(match)
        return match.group(1)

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
        )

        self.assertRedirects(
            response,
            reverse('accounts:verify_account_otp'),
            fetch_redirect_response=False,
        )
        self.assertEqual(get_user_model().objects.count(), 0)
        code = self.code_from_email()
        email = mail.outbox[-1]
        self.assertIn(code, email.body)
        self.assertEqual(len(email.alternatives), 1)
        html_body, content_type = email.alternatives[0]
        self.assertEqual(content_type, 'text/html')
        self.assertIn(code, html_body)
        self.assertIn('#fffaf5', html_body)
        self.assertIn('drishti', html_body)
        response = self.client.post(
            reverse('accounts:verify_account_otp'),
            {'code': code},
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
        self.client.post(
            reverse('accounts:verify_account_otp'),
            {'code': self.code_from_email()},
        )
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

    def test_registration_shows_smtp_setup_when_email_cannot_be_sent(self):
        with patch(
            'accounts.views.send_mail',
            side_effect=ConnectionRefusedError,
        ):
            response = self.client.post(
                reverse('accounts:register'),
                self.registration_data(),
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'RESEND_API_KEY')
        self.assertFalse(get_user_model().objects.exists())
        self.assertFalse(EmailOTP.objects.exists())


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class LoginTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username='login@example.com',
            email='login@example.com',
            password='LoginStrongPassword!702',
        )

    def test_login_page_is_available(self):
        response = self.client.get(reverse('accounts:login'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Welcome')
        self.assertContains(response, 'Sign in')

    def code_from_email(self):
        match = re.search(r'verification code is (\d{6})', mail.outbox[-1].body)
        self.assertIsNotNone(match)
        return match.group(1)

    def test_valid_email_and_password_logs_user_in(self):
        response = self.client.post(
            reverse('accounts:login'),
            {
                'email': 'LOGIN@example.com',
                'password': 'LoginStrongPassword!702',
            },
        )

        self.assertRedirects(
            response,
            reverse('accounts:verify_account_otp'),
            fetch_redirect_response=False,
        )
        self.assertNotIn('_auth_user_id', self.client.session)
        response = self.client.post(
            reverse('accounts:verify_account_otp'),
            {'code': self.code_from_email()},
        )
        self.assertRedirects(
            response,
            reverse('panel:home'),
            fetch_redirect_response=False,
        )
        self.assertEqual(
            str(self.client.session['_auth_user_id']),
            str(self.user.pk),
        )

    def test_invalid_credentials_do_not_log_user_in(self):
        response = self.client.post(
            reverse('accounts:login'),
            {
                'email': 'login@example.com',
                'password': 'WrongPassword!702',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Email or password is incorrect.')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_login_shows_smtp_setup_when_email_cannot_be_sent(self):
        with patch(
            'accounts.views.send_mail',
            side_effect=ConnectionRefusedError,
        ):
            response = self.client.post(
                reverse('accounts:login'),
                {
                    'email': 'login@example.com',
                    'password': 'LoginStrongPassword!702',
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'RESEND_API_KEY')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertFalse(EmailOTP.objects.exists())

    def test_logout_logs_user_out(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('accounts:logout'))

        self.assertRedirects(
            response,
            reverse('accounts:login'),
            fetch_redirect_response=False,
        )
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_login_honors_safe_next_url(self):
        response = self.client.post(
            reverse('accounts:login'),
            {
                'email': 'login@example.com',
                'password': 'LoginStrongPassword!702',
                'next': '/accounts/register/',
            },
        )

        self.assertRedirects(
            response,
            reverse('accounts:verify_account_otp'),
            fetch_redirect_response=False,
        )
        response = self.client.post(
            reverse('accounts:verify_account_otp'),
            {'code': self.code_from_email()},
        )
        self.assertRedirects(
            response,
            reverse('accounts:register'),
            fetch_redirect_response=False,
        )

    def test_login_rejects_external_next_url(self):
        response = self.client.post(
            reverse('accounts:login'),
            {
                'email': 'login@example.com',
                'password': 'LoginStrongPassword!702',
                'next': 'https://example.com/',
            },
        )

        self.assertRedirects(
            response,
            reverse('accounts:verify_account_otp'),
            fetch_redirect_response=False,
        )
        response = self.client.post(
            reverse('accounts:verify_account_otp'),
            {'code': self.code_from_email()},
        )
        self.assertRedirects(
            response,
            reverse('panel:home'),
            fetch_redirect_response=False,
        )


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class PasswordResetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username='reset@example.com',
            email='reset@example.com',
            password='OriginalStrongPassword!702',
        )

    def request_code(self, email='reset@example.com'):
        return self.client.post(
            reverse('accounts:request_password_reset'),
            {'email': email},
        )

    def code_from_email(self):
        match = re.search(r'code is (\d{6})', mail.outbox[-1].body)
        self.assertIsNotNone(match)
        return match.group(1)

    def test_request_emails_six_digit_hashed_code_with_ten_minute_expiry(self):
        before_request = timezone.now()
        response = self.request_code()

        self.assertRedirects(
            response,
            reverse('accounts:verify_password_reset'),
            fetch_redirect_response=False,
        )
        self.assertEqual(len(mail.outbox), 1)
        otp = EmailOTP.objects.get(user=self.user)
        code = self.code_from_email()
        self.assertEqual(len(code), 6)
        self.assertNotEqual(otp.code_hash, code)
        self.assertTrue(check_password(code, otp.code_hash))
        self.assertGreaterEqual(
            otp.expires_at,
            before_request + timedelta(minutes=10) - timedelta(seconds=2),
        )
        self.assertLessEqual(
            otp.expires_at,
            timezone.now() + timedelta(minutes=10),
        )

    def test_unknown_email_gets_same_redirect_without_email_or_otp(self):
        response = self.request_code('nobody@example.com')

        self.assertRedirects(
            response,
            reverse('accounts:verify_password_reset'),
            fetch_redirect_response=False,
        )
        self.assertEqual(mail.outbox, [])
        self.assertFalse(EmailOTP.objects.exists())

    def test_password_reset_shows_smtp_setup_when_email_cannot_be_sent(self):
        with patch(
            'accounts.views.send_mail',
            side_effect=ConnectionRefusedError,
        ):
            response = self.request_code()

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'RESEND_API_KEY')
        self.assertFalse(EmailOTP.objects.exists())

    def test_five_wrong_codes_exhaust_the_otp(self):
        self.request_code()
        otp = EmailOTP.objects.get(user=self.user)
        code = self.code_from_email()
        wrong_code = '000000' if code != '000000' else '000001'

        for attempt in range(1, 6):
            response = self.client.post(
                reverse('accounts:verify_password_reset'),
                {'code': wrong_code},
            )
            self.assertEqual(response.status_code, 200)
            otp.refresh_from_db()
            self.assertEqual(otp.attempts, attempt)

        self.assertNotIn(
            'password_reset_otp_id',
            self.client.session,
        )
        response = self.client.post(
            reverse('accounts:verify_password_reset'),
            {'code': code},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.client.session.get('password_reset_verified_otp_id'))
        self.assertTrue(self.user.check_password('OriginalStrongPassword!702'))

    def test_verified_code_sets_new_password_without_authenticating_user(self):
        self.request_code()
        code = self.code_from_email()
        response = self.client.post(
            reverse('accounts:verify_password_reset'),
            {'code': code},
        )

        self.assertRedirects(
            response,
            reverse('accounts:set_new_password'),
            fetch_redirect_response=False,
        )
        self.assertNotIn('_auth_user_id', self.client.session)

        response = self.client.post(
            reverse('accounts:set_new_password'),
            {
                'password1': 'ResetSecurePassword!789',
                'password2': 'ResetSecurePassword!789',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Your password has been changed successfully.')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('ResetSecurePassword!789'))
        self.assertFalse(EmailOTP.objects.exists())
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_expired_code_cannot_be_verified(self):
        self.request_code()
        otp = EmailOTP.objects.get(user=self.user)
        otp.expires_at = timezone.now() - timedelta(seconds=1)
        otp.save(update_fields=['expires_at'])

        response = self.client.post(
            reverse('accounts:verify_password_reset'),
            {'code': self.code_from_email()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This code is invalid or expired.')
        self.assertIsNone(self.client.session.get('password_reset_verified_otp_id'))

    def test_password_mismatch_does_not_change_password_or_consume_code(self):
        self.request_code()
        self.client.post(
            reverse('accounts:verify_password_reset'),
            {'code': self.code_from_email()},
        )

        response = self.client.post(
            reverse('accounts:set_new_password'),
            {
                'password1': 'ResetSecurePassword!789',
                'password2': 'DifferentSecurePassword!789',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The passwords do not match.')
        self.assertTrue(self.user.check_password('OriginalStrongPassword!702'))
        self.assertTrue(EmailOTP.objects.filter(user=self.user).exists())
