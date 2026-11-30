from django.core.management.base import BaseCommand

from warehouse.seeding import seed_demo


class Command(BaseCommand):
    help = (
        "Create/update the demo accounts from EVAL_* variables, the shuttle, and (on an empty "
        "warehouse only) a reproducible week of stock history. Safe to run repeatedly."
    )

    def handle(self, *args, **options):
        seed_demo(log=self.stdout.write)
        self.stdout.write(self.style.SUCCESS("Demo data is ready."))
