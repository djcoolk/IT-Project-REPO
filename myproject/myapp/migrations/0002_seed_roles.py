from django.db import migrations


def create_roles(apps, schema_editor):
    Role = apps.get_model('myapp', 'Role')
    roles = [
        (1, 'user', 'General user with access to bookings, mood tracking, and chatbot.'),
        (2, 'counsellor', 'Counsellor who can manage availability and bookings.'),
    ]
    for role_id, role_name, description in roles:
        Role.objects.update_or_create(
            role_id=role_id,
            defaults={'role_name': role_name, 'description': description},
        )


def remove_roles(apps, schema_editor):
    Role = apps.get_model('myapp', 'Role')
    Role.objects.filter(role_id__in=[1, 2]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('myapp', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(create_roles, remove_roles),
    ]
