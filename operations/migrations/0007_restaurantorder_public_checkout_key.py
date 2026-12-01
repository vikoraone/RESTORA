from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("operations", "0006_payrollrun_payrollentry_and_more")]

    operations = [
        migrations.AddField(
            model_name="restaurantorder",
            name="public_checkout_key",
            field=models.CharField(blank=True, editable=False, max_length=64, null=True, unique=True),
        ),
    ]
