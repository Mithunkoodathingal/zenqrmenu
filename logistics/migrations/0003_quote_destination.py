from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("logistics", "0002_settlements")]

    operations = [
        migrations.AddField(
            model_name="deliveryquote",
            name="destination_latitude",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=9, null=True),
        ),
        migrations.AddField(
            model_name="deliveryquote",
            name="destination_longitude",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=9, null=True),
        ),
    ]
