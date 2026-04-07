from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("parking", "0007_useraccount_email_verified"),
    ]

    operations = [
        migrations.AddField(
            model_name="payment",
            name="transaction_reference",
            field=models.CharField(blank=True, default="", max_length=120),
        ),
    ]
