from django.test import TestCase

from .models import City, Role


class ReferenceDataTests(TestCase):
    def test_seeded_cities_have_expected_names_and_other_option(self):
        self.assertSetEqual(
            set(City.objects.filter(is_other=False).values_list('name', flat=True)),
            {
                'Stockholm',
                'Göteborg',
                'Malmö',
                'Uppsala',
                'Linköping',
                'Västerås',
                'Örebro',
                'Helsingborg',
                'Jönköping',
                'Norrköping',
                'Lund',
                'Umeå',
                'Gävle',
                'Borås',
                'Södertälje',
                'Eskilstuna',
                'Halmstad',
            },
        )
        self.assertEqual(
            list(City.objects.filter(is_other=True).values_list('name', flat=True)),
            ['Other'],
        )

    def test_seeded_roles_have_expected_codes_and_names(self):
        self.assertDictEqual(
            dict(Role.objects.values_list('code', 'name')),
            {
                'client': 'Client',
                'creator': 'Creator (operator)',
                'administrator': 'Administrator',
            },
        )
