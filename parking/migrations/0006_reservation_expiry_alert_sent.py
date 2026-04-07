from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("parking", "0005_reservation_vehicle_model_reservation_vehicle_number"),
    ]

    operations = [
        migrations.AddField(
            model_name="reservation",
            name="expiry_alert_sent",
            field=models.BooleanField(default=False),
        ),
    ]
