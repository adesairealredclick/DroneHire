from django.urls import path
from django.views.generic import TemplateView

app_name = 'messaging'

urlpatterns = [
    path('', TemplateView.as_view(
        template_name='modules/index.html',
        extra_context={'module_title': 'Messaging'},
    ), name='index'),
]
