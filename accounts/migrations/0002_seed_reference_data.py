from django.db import migrations


CITIES = (
    ('stockholm', 'Stockholm'),
    ('goteborg', 'Göteborg'),
    ('malmo', 'Malmö'),
    ('uppsala', 'Uppsala'),
    ('linkoping', 'Linköping'),
    ('vasteras', 'Västerås'),
    ('orebro', 'Örebro'),
    ('helsingborg', 'Helsingborg'),
    ('jonkoping', 'Jönköping'),
    ('norrkoping', 'Norrköping'),
    ('lund', 'Lund'),
    ('umea', 'Umeå'),
    ('gavle', 'Gävle'),
    ('boras', 'Borås'),
    ('sodertalje', 'Södertälje'),
    ('eskilstuna', 'Eskilstuna'),
    ('halmstad', 'Halmstad'),
)

ROLES = (
    ('client', 'Client'),
    ('creator', 'Creator (operator)'),
    ('administrator', 'Administrator'),
)


def seed_reference_data(apps, schema_editor):
    database = schema_editor.connection.alias
    City = apps.get_model('accounts', 'City')
    Role = apps.get_model('accounts', 'Role')

    for sort_order, (code, name) in enumerate(CITIES):
        City.objects.using(database).get_or_create(
            code=code,
            defaults={
                'name': name,
                'is_other': False,
                'sort_order': sort_order,
            },
        )

    City.objects.using(database).get_or_create(
        code='other',
        defaults={
            'name': 'Other',
            'is_other': True,
            'sort_order': len(CITIES),
        },
    )

    for sort_order, (code, name) in enumerate(ROLES):
        Role.objects.using(database).get_or_create(
            code=code,
            defaults={'name': name, 'sort_order': sort_order},
        )


def remove_reference_data(apps, schema_editor):
    database = schema_editor.connection.alias
    City = apps.get_model('accounts', 'City')
    Role = apps.get_model('accounts', 'Role')
    City.objects.using(database).filter(
        code__in=[code for code, _ in CITIES] + ['other'],
    ).delete()
    Role.objects.using(database).filter(
        code__in=[code for code, _ in ROLES],
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_reference_data, remove_reference_data),
    ]
