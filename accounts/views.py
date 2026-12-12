import logging
import secrets
from smtplib import SMTPException
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone

from .forms import (
    LoginForm,
    OTPVerificationForm,
    PasswordResetRequestForm,
    RegistrationForm,
    SetNewPasswordForm,
)
from .models import AccountProfile, City, EmailOTP, Role

PASSWORD_RESET_OTP_SESSION_KEY = 'password_reset_otp_id'
PASSWORD_RESET_VERIFIED_SESSION_KEY = 'password_reset_verified_otp_id'
REGISTRATION_OTP_SESSION_KEY = 'registration_otp_id'
REGISTRATION_DATA_SESSION_KEY = 'registration_data'
LOGIN_OTP_SESSION_KEY = 'login_otp_id'
LOGIN_NEXT_SESSION_KEY = 'login_next'
PASSWORD_RESET_OTP_LIFETIME = timedelta(minutes=10)
PASSWORD_RESET_OTP_MAX_ATTEMPTS = 5
SMTP_UNAVAILABLE_MESSAGE = (
    'Email could not be sent. Check RESEND_API_KEY and RESEND_FROM_EMAIL, '
    'and make sure the sender domain is verified in Resend.'
)
logger = logging.getLogger(__name__)


def send_otp_email(email, purpose, code):
    email_content = {
        EmailOTP.Purpose.REGISTRATION: {
            'subject': 'Verify your Drishti account',
            'purpose_label': 'account registration',
            'heading': 'Verify your email',
            'intro': 'Use this code to finish creating your Drishti account.',
        },
        EmailOTP.Purpose.LOGIN: {
            'subject': 'Your Drishti sign-in code',
            'purpose_label': 'sign-in',
            'heading': 'Welcome back',
            'intro': 'Use this code to securely complete your sign-in.',
        },
        EmailOTP.Purpose.PASSWORD_RESET: {
            'subject': 'Your Drishti password reset code',
            'purpose_label': 'password reset',
            'heading': 'Reset your password',
            'intro': 'Use this code to continue resetting your password.',
        },
    }[purpose]
    context = {
        **email_content,
        'code': code,
        'expiry_minutes': int(PASSWORD_RESET_OTP_LIFETIME.total_seconds() // 60),
    }
    text_body = render_to_string('emails/otp.txt', context)
    html_body = render_to_string('emails/otp.html', context)
    sent_count = send_mail(
        email_content['subject'],
        text_body,
        None,
        [email],
        fail_silently=False,
        html_message=html_body,
    )
    if sent_count != 1:
        raise SMTPException('The verification email was not sent.')


def create_account_otp(email, purpose, user=None):
    code = f'{secrets.randbelow(1_000_000):06d}'
    EmailOTP.objects.filter(user=user, purpose=purpose).delete()
    otp = EmailOTP.objects.create(
        user=user,
        purpose=purpose,
        code_hash=make_password(code),
        expires_at=timezone.now() + PASSWORD_RESET_OTP_LIFETIME,
    )
    try:
        send_otp_email(email, purpose, code)
    except (OSError, SMTPException):
        otp.delete()
        raise
    return otp


def verify_account_otp(request):
    otp_id = None
    purpose = None
    if request.session.get(REGISTRATION_OTP_SESSION_KEY):
        otp_id = request.session[REGISTRATION_OTP_SESSION_KEY]
        purpose = EmailOTP.Purpose.REGISTRATION
    elif request.session.get(LOGIN_OTP_SESSION_KEY):
        otp_id = request.session[LOGIN_OTP_SESSION_KEY]
        purpose = EmailOTP.Purpose.LOGIN

    form = OTPVerificationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            otp = (
                EmailOTP.objects.select_for_update()
                .select_related('user')
                .filter(pk=otp_id, purpose=purpose)
                .first()
            )
            if (
                otp is None
                or otp.expires_at <= timezone.now()
                or otp.attempts >= PASSWORD_RESET_OTP_MAX_ATTEMPTS
                or otp.verified_at is not None
            ):
                form.add_error(None, 'This code is invalid or expired.')
            elif not check_password(form.cleaned_data['code'], otp.code_hash):
                otp.attempts += 1
                otp.save(update_fields=['attempts'])
                form.add_error(None, 'This code is invalid or expired.')
            elif purpose == EmailOTP.Purpose.REGISTRATION:
                data = request.session.get(REGISTRATION_DATA_SESSION_KEY)
                if not data:
                    form.add_error(None, 'This registration request has expired.')
                else:
                    city = City.objects.filter(pk=data['city']).first()
                    role = Role.objects.filter(pk=data['role'], code__in=('client', 'creator')).first()
                    if city is None or role is None:
                        form.add_error(None, 'This registration request has expired.')
                    else:
                        user_model = get_user_model()
                        user = user_model.objects.create_user(
                            username=data['email'],
                            email=data['email'],
                            first_name=data['name'],
                            password=data['password'],
                        )
                        AccountProfile.objects.create(user=user, city=city, role=role)
                        otp.delete()
                        request.session.pop(REGISTRATION_OTP_SESSION_KEY, None)
                        request.session.pop(REGISTRATION_DATA_SESSION_KEY, None)
                        login(request, user)
                        messages.success(request, 'Your Drishti account is ready.')
                        return redirect('panel:home')
            else:
                otp.verified_at = timezone.now()
                otp.save(update_fields=['verified_at'])
                login(request, otp.user)
                next_url = request.session.pop(LOGIN_NEXT_SESSION_KEY, '')
                request.session.pop(LOGIN_OTP_SESSION_KEY, None)
                otp.delete()
                if url_has_allowed_host_and_scheme(
                    next_url,
                    allowed_hosts={request.get_host()},
                    require_https=request.is_secure(),
                ):
                    return redirect(next_url)
                return redirect('panel:home')

    if otp_id is None:
        form.add_error(None, 'There is no verification code pending.')

    return render(request, 'accounts/verify_account.html', {'form': form})


def register(request):
    if request.method == 'POST':
        form = RegistrationForm(request.POST)
        if form.is_valid():
            cleaned = form.cleaned_data
            email = cleaned['email']
            try:
                otp = create_account_otp(email, EmailOTP.Purpose.REGISTRATION)
            except (OSError, SMTPException):
                logger.exception('Could not send registration verification email')
                form.add_error(None, SMTP_UNAVAILABLE_MESSAGE)
            else:
                request.session[REGISTRATION_OTP_SESSION_KEY] = otp.pk
                request.session[REGISTRATION_DATA_SESSION_KEY] = {
                    'name': cleaned['name'],
                    'email': email,
                    'city': cleaned['city'].pk,
                    'role': cleaned['role'].pk,
                    'password': cleaned['password1'],
                }
                return redirect('accounts:verify_account_otp')
    else:
        form = RegistrationForm()

    return render(request, 'accounts/register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect('panel:home')

    form = LoginForm(request.POST or None, request=request)
    if request.method == 'POST' and form.is_valid():
        next_url = request.POST.get('next', '')
        try:
            otp = create_account_otp(
                form.cleaned_data['email'],
                EmailOTP.Purpose.LOGIN,
                form.user,
            )
        except (OSError, SMTPException):
            logger.exception('Could not send login verification email')
            form.add_error(None, SMTP_UNAVAILABLE_MESSAGE)
        else:
            request.session[LOGIN_OTP_SESSION_KEY] = otp.pk
            request.session[LOGIN_NEXT_SESSION_KEY] = next_url
            return redirect('accounts:verify_account_otp')

    return render(
        request,
        'accounts/login.html',
        {
            'form': form,
            'next': request.POST.get('next', '') or request.GET.get('next', ''),
        },
    )


def logout_view(request):
    logout(request)
    return redirect('accounts:login')


def request_password_reset(request):
    request.session.pop(PASSWORD_RESET_OTP_SESSION_KEY, None)
    request.session.pop(PASSWORD_RESET_VERIFIED_SESSION_KEY, None)

    if request.method == 'POST':
        form = PasswordResetRequestForm(request.POST)
        if form.is_valid():
            user_model = get_user_model()
            user = user_model.objects.filter(
                email__iexact=form.cleaned_data['email'],
                is_active=True,
            ).first()
            if user:
                code = f'{secrets.randbelow(1_000_000):06d}'
                try:
                    with transaction.atomic():
                        EmailOTP.objects.filter(
                            user=user,
                            purpose=EmailOTP.Purpose.PASSWORD_RESET,
                        ).delete()
                        otp = EmailOTP.objects.create(
                            user=user,
                            purpose=EmailOTP.Purpose.PASSWORD_RESET,
                            code_hash=make_password(code),
                            expires_at=timezone.now() + PASSWORD_RESET_OTP_LIFETIME,
                        )
                        send_otp_email(
                            user.email,
                            EmailOTP.Purpose.PASSWORD_RESET,
                            code,
                        )
                except (OSError, SMTPException):
                    logger.exception('Could not send password reset email')
                    form.add_error(None, SMTP_UNAVAILABLE_MESSAGE)
                else:
                    request.session[PASSWORD_RESET_OTP_SESSION_KEY] = otp.pk
                    return redirect('accounts:verify_password_reset')
            else:
                return redirect('accounts:verify_password_reset')
    else:
        form = PasswordResetRequestForm()

    return render(request, 'accounts/password_reset_request.html', {'form': form})


def verify_password_reset(request):
    form = OTPVerificationForm(request.POST or None)
    if request.method == 'POST':
        if form.is_valid():
            otp_id = request.session.get(PASSWORD_RESET_OTP_SESSION_KEY)
            with transaction.atomic():
                otp = (
                    EmailOTP.objects.select_for_update()
                    .filter(
                        pk=otp_id,
                        purpose=EmailOTP.Purpose.PASSWORD_RESET,
                    )
                    .first()
                )
                if (
                    otp is None
                    or otp.expires_at <= timezone.now()
                    or otp.attempts >= PASSWORD_RESET_OTP_MAX_ATTEMPTS
                    or otp.verified_at is not None
                ):
                    request.session.pop(PASSWORD_RESET_OTP_SESSION_KEY, None)
                    form.add_error(None, 'This code is invalid or expired. Request a new one.')
                elif not check_password(form.cleaned_data['code'], otp.code_hash):
                    otp.attempts += 1
                    otp.save(update_fields=['attempts'])
                    if otp.attempts >= PASSWORD_RESET_OTP_MAX_ATTEMPTS:
                        request.session.pop(PASSWORD_RESET_OTP_SESSION_KEY, None)
                    form.add_error(None, 'This code is invalid or expired. Request a new one.')
                else:
                    otp.verified_at = timezone.now()
                    otp.save(update_fields=['verified_at'])
                    request.session.pop(PASSWORD_RESET_OTP_SESSION_KEY, None)
                    request.session[PASSWORD_RESET_VERIFIED_SESSION_KEY] = otp.pk
                    return redirect('accounts:set_new_password')
        else:
            form.add_error(None, 'This code is invalid or expired. Request a new one.')

    return render(request, 'accounts/password_reset_verify.html', {'form': form})


def set_new_password(request):
    otp_id = request.session.get(PASSWORD_RESET_VERIFIED_SESSION_KEY)
    otp = (
        EmailOTP.objects.select_related('user')
        .filter(
            pk=otp_id,
            purpose=EmailOTP.Purpose.PASSWORD_RESET,
            verified_at__isnull=False,
            expires_at__gt=timezone.now(),
            attempts__lt=PASSWORD_RESET_OTP_MAX_ATTEMPTS,
        )
        .first()
    )
    if otp is None:
        request.session.pop(PASSWORD_RESET_VERIFIED_SESSION_KEY, None)
        messages.error(request, 'Your reset code is invalid or expired. Request a new one.')
        return redirect('accounts:request_password_reset')

    form = SetNewPasswordForm(otp.user, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            otp = (
                EmailOTP.objects.select_for_update()
                .select_related('user')
                .filter(
                    pk=otp_id,
                    purpose=EmailOTP.Purpose.PASSWORD_RESET,
                    verified_at__isnull=False,
                    expires_at__gt=timezone.now(),
                    attempts__lt=PASSWORD_RESET_OTP_MAX_ATTEMPTS,
                )
                .first()
            )
            if otp is None:
                request.session.pop(PASSWORD_RESET_VERIFIED_SESSION_KEY, None)
                messages.error(
                    request,
                    'Your reset code is invalid or expired. Request a new one.',
                )
                return redirect('accounts:request_password_reset')
            otp.user.set_password(form.cleaned_data['password1'])
            otp.user.save(update_fields=['password'])
            otp.delete()

        request.session.pop(PASSWORD_RESET_VERIFIED_SESSION_KEY, None)
        return redirect('accounts:password_reset_complete')

    return render(
        request,
        'accounts/password_reset_set_password.html',
        {'form': form},
    )


def password_reset_complete(request):
    return render(request, 'accounts/password_reset_complete.html')
