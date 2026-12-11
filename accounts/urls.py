from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('', views.register, name='index'),
    path('register/', views.register, name='register'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('verify-email/', views.verify_account_otp, name='verify_account_otp'),
    path('password-reset/', views.request_password_reset, name='request_password_reset'),
    path(
        'password-reset/verify/',
        views.verify_password_reset,
        name='verify_password_reset',
    ),
    path(
        'password-reset/new-password/',
        views.set_new_password,
        name='set_new_password',
    ),
    path(
        'password-reset/complete/',
        views.password_reset_complete,
        name='password_reset_complete',
    ),
]
