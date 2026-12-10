from django.db import models

class RuntimeConfig(models.Model):
    """Publicly readable feature/demo switches controlled by platform staff in Django admin."""
    demo_mode_enabled = models.BooleanField(default=False)
    demo_diner_enabled = models.BooleanField(default=False)
    demo_restaurant_enabled = models.BooleanField(default=False)
    demo_discovery_enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def current(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
