from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from .models import AccountProfile, City, Role


class EmailAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label='Email',
        widget=forms.EmailInput(attrs={
            'autocomplete': 'email',
            'placeholder': 'you@example.com',
        }),
    )
    remember_me = forms.BooleanField(
        required=False,
        label='Remember me',
    )
    error_messages = {
        'invalid_login': 'The email or password you entered is incorrect.',
        'inactive': 'This account is currently inactive.',
    }

    def clean_username(self):
        return self.cleaned_data['username'].strip().lower()


class AccountDetailsForm(forms.ModelForm):
    first_name = forms.CharField(
        max_length=150,
        label='Full name',
        widget=forms.TextInput(attrs={
            'autocomplete': 'name',
            'placeholder': 'Your full name',
        }),
    )
    email = forms.EmailField(
        label='Email',
        widget=forms.EmailInput(attrs={
            'autocomplete': 'email',
            'placeholder': 'you@example.com',
        }),
    )

    class Meta:
        model = get_user_model()
        fields = ('first_name', 'email')

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        user_model = self._meta.model
        username_field = user_model.USERNAME_FIELD
        identity_filter = Q(email__iexact=email) | Q(
            **{f'{username_field}__iexact': email},
        )
        if user_model.objects.filter(identity_filter).exclude(
            pk=self.instance.pk,
        ).exists():
            raise ValidationError('An account with this email already exists.')
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        username_field = user.USERNAME_FIELD
        if username_field != 'email':
            setattr(user, username_field, self.cleaned_data['email'])
        if commit:
            user.save()
        return user


class AccountProfileForm(forms.ModelForm):
    MAX_AVATAR_SIZE = 5 * 1024 * 1024

    class Meta:
        model = AccountProfile
        fields = ('city', 'bio', 'avatar')
        widgets = {
            'city': forms.Select(attrs={'autocomplete': 'address-level2'}),
            'bio': forms.Textarea(attrs={
                'rows': 4,
                'placeholder': 'Tell people a little about yourself.',
            }),
        }
        labels = {
            'city': 'City',
            'bio': 'Bio',
            'avatar': 'Profile photo',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['city'].queryset = City.objects.all()
        self.fields['city'].empty_label = 'Choose your city (optional)'

    def clean_avatar(self):
        avatar = self.cleaned_data.get('avatar')
        if avatar and avatar.size > self.MAX_AVATAR_SIZE:
            raise ValidationError('Choose an image smaller than 5 MB.')
        return avatar


class RegistrationRoleField(forms.ModelChoiceField):
    def label_from_instance(self, role):
        if role.code == 'client':
            return 'I want to hire a creator'
        return 'I am a creator'


class RegistrationForm(forms.Form):
    name = forms.CharField(max_length=150, label='Your name')
    email = forms.EmailField(max_length=150)
    city = forms.ModelChoiceField(
        queryset=City.objects.none(),
        empty_label='Choose your city',
    )
    role = RegistrationRoleField(
        queryset=Role.objects.none(),
        empty_label=None,
        widget=forms.RadioSelect,
        label='I am here to',
    )
    password1 = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput,
    )
    password2 = forms.CharField(
        label='Confirm password',
        strip=False,
        widget=forms.PasswordInput,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['city'].queryset = City.objects.all()
        self.fields['role'].queryset = Role.objects.filter(
            code__in=('client', 'creator'),
        )
        self.fields['name'].widget.attrs.update({
            'autocomplete': 'name',
            'placeholder': 'Your full name',
        })
        self.fields['city'].widget.attrs['autocomplete'] = 'address-level2'
        self.fields['email'].widget.attrs.update({
            'autocomplete': 'email',
            'placeholder': 'you@example.com',
        })
        self.fields['password1'].widget.attrs['autocomplete'] = 'new-password'
        self.fields['password2'].widget.attrs['autocomplete'] = 'new-password'

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        user_model = get_user_model()
        if user_model.objects.filter(
            Q(email__iexact=email) | Q(username__iexact=email),
        ).exists():
            raise ValidationError('An account with this email already exists.')
        return email

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')
        if password1 and password2:
            if password1 != password2:
                self.add_error('password2', 'The passwords do not match.')
            else:
                user_model = get_user_model()
                user = user_model(
                    first_name=cleaned_data.get('name', ''),
                    email=cleaned_data.get('email', ''),
                )
                try:
                    validate_password(password2, user)
                except ValidationError as error:
                    self.add_error('password2', error)
        return cleaned_data

    @transaction.atomic
    def save(self):
        user_model = get_user_model()
        email = self.cleaned_data['email']
        user = user_model.objects.create_user(
            username=email,
            email=email,
            first_name=self.cleaned_data['name'],
            password=self.cleaned_data['password1'],
        )
        AccountProfile.objects.create(
            user=user,
            city=self.cleaned_data['city'],
            role=self.cleaned_data['role'],
        )
        return user


class PasswordResetRequestForm(forms.Form):
    email = forms.EmailField(
        max_length=150,
        widget=forms.EmailInput(attrs={
            'autocomplete': 'email',
            'placeholder': 'you@example.com',
        }),
    )

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()


class OTPVerificationForm(forms.Form):
    code = forms.RegexField(
        regex=r'^\d{6}$',
        strip=True,
        error_messages={'invalid': 'Enter the six-digit code from your email.'},
        widget=forms.TextInput(attrs={
            'autocomplete': 'one-time-code',
            'inputmode': 'numeric',
        }),
    )


class SetNewPasswordForm(forms.Form):
    password1 = forms.CharField(
        label='New password',
        strip=False,
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
    )
    password2 = forms.CharField(
        label='Confirm new password',
        strip=False,
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')
        if password1 and password2:
            if password1 != password2:
                self.add_error('password2', 'The passwords do not match.')
            else:
                try:
                    validate_password(password2, self.user)
                except ValidationError as error:
                    self.add_error('password2', error)
        return cleaned_data
