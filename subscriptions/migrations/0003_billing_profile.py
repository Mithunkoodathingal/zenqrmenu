from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [("subscriptions", "0002_subscriptioninvoice"), ("restaurants", "0001_initial")]
    operations = [
        migrations.AddField(model_name="plan", name="entitlements", field=models.JSONField(blank=True, default=dict)),
        migrations.AddField(model_name="subscriptioninvoice", name="billing_cycle", field=models.CharField(choices=[("monthly", "Monthly"), ("annual", "Annual")], default="monthly", max_length=10)),
        migrations.AlterField(model_name="subscription", name="status", field=models.CharField(choices=[("active", "Active"), ("cancelled", "Cancelled"), ("past_due", "Past due"), ("trialing", "Trialing")], default="active", max_length=12)),
        migrations.CreateModel(name="SubscriptionBillingProfile", fields=[("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")), ("trial_used", models.BooleanField(default=False)), ("trial_started_at", models.DateTimeField(blank=True, null=True)), ("trial_ends_at", models.DateTimeField(blank=True, null=True)), ("billing_cycle", models.CharField(choices=[("monthly", "Monthly"), ("annual", "Annual")], default="monthly", max_length=10)), ("auto_renew", models.BooleanField(default=False)), ("renewal_authorized", models.BooleanField(default=False)), ("renewal_failed", models.BooleanField(default=False)), ("scheduled_cycle", models.CharField(blank=True, choices=[("monthly", "Monthly"), ("annual", "Annual")], max_length=10)), ("updated_at", models.DateTimeField(auto_now=True)), ("restaurant", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="billing_profile", to="restaurants.restaurant")), ("scheduled_plan", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="scheduled_for_restaurants", to="subscriptions.plan"))]),
    ]
