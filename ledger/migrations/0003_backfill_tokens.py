import secrets
from django.db import migrations


def fill_tokens(apps, schema_editor):
    Customer = apps.get_model('ledger', 'Customer')
    for c in Customer.objects.filter(token__isnull=True):
        c.token = secrets.token_urlsafe(16)
        c.save(update_fields=['token'])


class Migration(migrations.Migration):

    dependencies = [ ('ledger', '0002_customer_language_customer_token_and_more'),
                    ]

    operations = [migrations.RunPython(fill_tokens, migrations.RunPython.noop)]