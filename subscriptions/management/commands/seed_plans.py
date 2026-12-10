from django.core.management.base import BaseCommand
from subscriptions.services import ensure_modern_plans, free_plan


class Command(BaseCommand):
    help = "Create the current Starter, Growth and Pro catalog without overwriting admin-edited prices."

    def handle(self, *args, **options):
        free_plan()
        ensure_modern_plans()
        self.stdout.write(self.style.SUCCESS("OrbitDine plans seeded. Review prices and limits in Django admin."))
