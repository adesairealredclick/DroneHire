from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('', views.register, name='index'),
    path('register/', views.register, name='register'),
]
