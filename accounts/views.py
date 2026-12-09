import secrets
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone

from .forms import (
    OTPVerificationForm,
    PasswordResetRequestForm,
    RegistrationForm,
    SetNewPasswordForm,
)
from .models import EmailOTP

PASSWORD_RESET_OTP_SESSION_KEY = 'password_reset_otp_id'
PASSWORD_RESET_VERIFIED_SESSION_KEY = 'password_reset_verified_otp_id'
PASSWORD_RESET_OTP_LIFETIME = timedelta(minutes=10)
PASSWORD_RESET_OTP_MAX_ATTEMPTS = 5


def register(request):
    if request.method == 'POST':
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Your Drishti account is ready.')
            return redirect('panel:home')
    else:
        form = RegistrationForm()

    return render(request, 'accounts/register.html', {'form': form})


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
                    sent_count = send_mail(
                        'Your Drishti password reset code',
                        (
                            f'Your password reset code is {code}. '
                            'It expires in 10 minutes. If you did not request '
                            'this code, you can ignore this email.'
                        ),
                        None,
                        [user.email],
                        fail_silently=False,
                    )
                    if sent_count != 1:
                        raise RuntimeError('The password reset email was not sent.')
                request.session[PASSWORD_RESET_OTP_SESSION_KEY] = otp.pk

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
