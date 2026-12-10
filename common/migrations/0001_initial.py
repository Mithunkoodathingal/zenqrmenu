from django.db import migrations, models
class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [migrations.CreateModel(name="RuntimeConfig", fields=[("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")), ("demo_mode_enabled", models.BooleanField(default=False)), ("demo_diner_enabled", models.BooleanField(default=False)), ("demo_restaurant_enabled", models.BooleanField(default=False)), ("demo_discovery_enabled", models.BooleanField(default=False)), ("updated_at", models.DateTimeField(auto_now=True))])]
