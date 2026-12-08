from django.test import TestCase
from django.urls import reverse


class ApplicationRoutesTests(TestCase):
    def test_homepage_renders_module_links(self):
        response = self.client.get(reverse('panel:home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'drishti')
        self.assertContains(response, reverse('accounts:index'))
        self.assertContains(response, 'css/main.css')
        self.assertContains(response, 'Find work')
        self.assertTemplateUsed(response, 'panel/home.html')

    def test_module_routes_render_shared_template(self):
        for app in (
            'operators',
            'jobs',
            'bookings',
            'reviews',
            'messaging',
            'clients',
        ):
            with self.subTest(app=app):
                response = self.client.get(reverse(f'{app}:index'))

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, 'modules/index.html')

    def test_account_route_renders_registration_template(self):
        response = self.client.get(reverse('accounts:index'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'accounts/register.html')
