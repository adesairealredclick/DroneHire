import hashlib
import hmac
import logging
import math
import secrets
from datetime import timedelta
from smtplib import SMTPException

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import (
    get_user_model,
    login,
    logout,
    update_session_auth_hash,
)
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    AccountDetailsForm,
    AccountProfileForm,
    EmailAuthenticationForm,
    OTPVerificationForm,
    PasswordResetRequestForm,
    RegistrationForm,
    SetNewPasswordForm,
)
from .models import AccountProfile, PasswordResetOTP, PasswordResetRateLimit

PASSWORD_RESET_OTP_SESSION_KEY = 'password_reset_otp_id'
PASSWORD_RESET_VERIFIED_SESSION_KEY = 'password_reset_verified_otp_id'
PASSWORD_RESET_OTP_LIFETIME = timedelta(minutes=10)
PASSWORD_RESET_OTP_MAX_ATTEMPTS = 5
PASSWORD_RESET_RATE_WINDOW = timedelta(hours=1)
PASSWORD_RESET_EMAIL_LIMIT = 5
PASSWORD_RESET_IP_LIMIT = 20
PASSWORD_RESET_NOTICE = (
    'If an account exists for that email, a reset code will be sent. '
    'If you have requested a code recently, wait before trying again.'
)
logger = logging.getLogger(__name__)


def _rate_limit_subject_hash(scope, subject):
    value = subject.strip().lower() if scope == PasswordResetRateLimit.Scope.EMAIL else subject
    message = f'password-reset:{scope}:{value}'.encode('utf-8')
    return hmac.new(
        settings.SECRET_KEY.encode('utf-8'),
        message,
        hashlib.sha256,
    ).hexdigest()


def allow_password_reset_request(email, ip_address, now=None):
    now = now or timezone.now()
    window_start = now.replace(minute=0, second=0, microsecond=0)
    window_end = window_start + PASSWORD_RESET_RATE_WINDOW
    cache_timeout = max(1, math.ceil((window_end - now).total_seconds()))
    subjects = (
        (PasswordResetRateLimit.Scope.EMAIL, email, PASSWORD_RESET_EMAIL_LIMIT),
        (PasswordResetRateLimit.Scope.IP, ip_address, PASSWORD_RESET_IP_LIMIT),
    )
    buckets = []
    cached_limits = {}
    for scope, subject, limit in subjects:
        subject_hash = _rate_limit_subject_hash(scope, subject)
        cache_key = (
            f'password-reset-limit:{scope}:{window_start:%Y%m%d%H}:{subject_hash}'
        )
        buckets.append((scope, subject_hash, limit, cache_key))
        cached_limits[scope] = cache.get(cache_key, False)

    cleanup_key = f'password-reset-limit-cleanup:{window_start:%Y%m%d%H}'
    if cache.add(cleanup_key, True, timeout=cache_timeout):
        PasswordResetRateLimit.objects.filter(window_start__lt=window_start).delete()

    rate_limited = False
    cache_keys_to_set = []
    with transaction.atomic():
        for scope, subject_hash, limit, cache_key in buckets:
            if cached_limits[scope]:
                rate_limited = True
                continue

            bucket, _ = (
                PasswordResetRateLimit.objects.select_for_update().get_or_create(
                    scope=scope,
                    subject_hash=subject_hash,
                    defaults={
                        'window_start': window_start,
                        'count': 0,
                    },
                )
            )
            if bucket.window_start != window_start:
                bucket.window_start = window_start
                bucket.count = 0

            if bucket.count >= limit:
                rate_limited = True
            else:
                bucket.count += 1
            bucket.save(update_fields=['window_start', 'count'])

            if bucket.count >= limit:
                cache_keys_to_set.append(cache_key)

    for cache_key in cache_keys_to_set:
        cache.set(cache_key, True, timeout=cache_timeout)

    return not rate_limited


def send_password_reset_email(email, code):
    context = {
        'code': code,
        'expiry_minutes': int(PASSWORD_RESET_OTP_LIFETIME.total_seconds() // 60),
    }
    sent_count = send_mail(
        'Your Drishti password reset code',
        render_to_string('emails/password_reset_otp.txt', context),
        None,
        [email],
        fail_silently=False,
        html_message=render_to_string(
            'emails/password_reset_otp.html',
            context,
        ),
    )
    if sent_count != 1:
        raise SMTPException('The password reset email was not sent.')


def register(request):
    if request.method == 'POST':
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            request.session.set_expiry(0)
            messages.success(request, 'Your Drishti account is ready.')
            return redirect('panel:home')
    else:
        form = RegistrationForm()

    return render(request, 'accounts/register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect('panel:home')

    form = EmailAuthenticationForm(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        login(request, form.get_user())
        if form.cleaned_data['remember_me']:
            request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        else:
            request.session.set_expiry(0)
        messages.success(request, 'You are now signed in.')
        return redirect('panel:home')

    return render(request, 'accounts/login.html', {'form': form})


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, 'You have been signed out.')
    return redirect('accounts:login')


@login_required
def profile_view(request):
    profile, _ = AccountProfile.objects.get_or_create(user=request.user)
    if request.method == 'POST':
        account_form = AccountDetailsForm(
            request.POST,
            instance=request.user,
        )
        profile_form = AccountProfileForm(
            request.POST,
            request.FILES,
            instance=profile,
        )
        account_valid = account_form.is_valid()
        profile_valid = profile_form.is_valid()
        if account_valid and profile_valid:
            with transaction.atomic():
                account_form.save()
                profile_form.save()
            messages.success(request, 'Your profile has been updated.')
            return redirect('accounts:profile')
    else:
        account_form = AccountDetailsForm(instance=request.user)
        profile_form = AccountProfileForm(instance=profile)

    return render(
        request,
        'accounts/profile.html',
        {
            'account_form': account_form,
            'profile_form': profile_form,
            'profile': profile,
        },
    )


@login_required
def change_password(request):
    data = request.POST if request.method == 'POST' else None
    form = PasswordChangeForm(request.user, data=data)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, 'Your password has been changed.')
        return redirect('accounts:profile')

    return render(
        request,
        'accounts/change_password.html',
        {'form': form},
    )


def request_password_reset(request):
    form = PasswordResetRequestForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        email = form.cleaned_data['email']
        ip_address = request.META.get('REMOTE_ADDR') or 'unknown'

        if allow_password_reset_request(email, ip_address):
            user = get_user_model().objects.filter(
                email__iexact=email,
                is_active=True,
            ).first()
            if user:
                code = f'{secrets.randbelow(1_000_000):06d}'
                try:
                    with transaction.atomic():
                        PasswordResetOTP.objects.filter(user=user).delete()
                        otp = PasswordResetOTP.objects.create(
                            user=user,
                            code_hash=make_password(code),
                            expires_at=(
                                timezone.now() + PASSWORD_RESET_OTP_LIFETIME
                            ),
                        )
                        send_password_reset_email(user.email, code)
                except (OSError, SMTPException):
                    logger.exception('Could not send password reset email')
                else:
                    request.session.pop(
                        PASSWORD_RESET_VERIFIED_SESSION_KEY,
                        None,
                    )
                    request.session[PASSWORD_RESET_OTP_SESSION_KEY] = otp.pk

        messages.info(request, PASSWORD_RESET_NOTICE)
        return redirect('accounts:verify_password_reset')

    return render(
        request,
        'accounts/password_reset_request.html',
        {'form': form},
    )


def verify_password_reset(request):
    form = OTPVerificationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        otp_id = request.session.get(PASSWORD_RESET_OTP_SESSION_KEY)
        with transaction.atomic():
            otp = (
                PasswordResetOTP.objects.select_for_update()
                .filter(
                    pk=otp_id,
                    expires_at__gt=timezone.now(),
                    attempts__lt=PASSWORD_RESET_OTP_MAX_ATTEMPTS,
                    verified_at__isnull=True,
                    user__is_active=True,
                )
                .first()
            )
            if otp is None:
                request.session.pop(PASSWORD_RESET_OTP_SESSION_KEY, None)
                form.add_error(None, 'This code is invalid or expired.')
            elif not check_password(
                form.cleaned_data['code'],
                otp.code_hash,
            ):
                otp.attempts += 1
                otp.save(update_fields=['attempts'])
                if otp.attempts >= PASSWORD_RESET_OTP_MAX_ATTEMPTS:
                    request.session.pop(PASSWORD_RESET_OTP_SESSION_KEY, None)
                form.add_error(None, 'This code is invalid or expired.')
            else:
                otp.verified_at = timezone.now()
                otp.save(update_fields=['verified_at'])
                request.session.pop(PASSWORD_RESET_OTP_SESSION_KEY, None)
                request.session[PASSWORD_RESET_VERIFIED_SESSION_KEY] = otp.pk
                return redirect('accounts:set_new_password')

    return render(
        request,
        'accounts/password_reset_verify.html',
        {'form': form},
    )


def set_new_password(request):
    otp_id = request.session.get(PASSWORD_RESET_VERIFIED_SESSION_KEY)
    otp = (
        PasswordResetOTP.objects.select_related('user')
        .filter(
            pk=otp_id,
            verified_at__isnull=False,
            expires_at__gt=timezone.now(),
            attempts__lt=PASSWORD_RESET_OTP_MAX_ATTEMPTS,
            user__is_active=True,
        )
        .first()
    )
    if otp is None:
        request.session.pop(PASSWORD_RESET_VERIFIED_SESSION_KEY, None)
        messages.error(request, 'Your reset code is invalid or expired.')
        return redirect('accounts:request_password_reset')

    form = SetNewPasswordForm(otp.user, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            otp = (
                PasswordResetOTP.objects.select_for_update()
                .select_related('user')
                .filter(
                    pk=otp_id,
                    verified_at__isnull=False,
                    expires_at__gt=timezone.now(),
                    attempts__lt=PASSWORD_RESET_OTP_MAX_ATTEMPTS,
                    user__is_active=True,
                )
                .first()
            )
            if otp is None:
                request.session.pop(
                    PASSWORD_RESET_VERIFIED_SESSION_KEY,
                    None,
                )
                messages.error(request, 'Your reset code is invalid or expired.')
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
