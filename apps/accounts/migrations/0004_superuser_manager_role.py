from django.db import migrations

import apps.accounts.models


def superusers_to_manager(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    User.objects.filter(is_superuser=True, role="customer").update(role="manager", is_staff=True)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_refreshtoken"),
    ]

    operations = [
        migrations.AlterModelManagers(
            name="user",
            managers=[
                ("objects", apps.accounts.models.TicketDeskUserManager()),
            ],
        ),
        migrations.RunPython(superusers_to_manager, migrations.RunPython.noop),
    ]
