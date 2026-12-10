from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("logistics", "0003_quote_destination")]

    operations = [
        migrations.AddField(
            model_name="centralprovideraccount",
            name="variance_tolerance_pct",
            field=models.PositiveSmallIntegerField(default=0),
        ),
    ]
