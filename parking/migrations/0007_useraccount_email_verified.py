from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("parking", "0006_reservation_expiry_alert_sent"),
    ]

    operations = [
        migrations.AddField(
            model_name="useraccount",
            name="email_verified",
            field=models.BooleanField(default=False),
        ),
    ]
