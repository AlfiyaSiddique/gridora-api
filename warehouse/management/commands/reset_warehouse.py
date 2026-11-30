from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from warehouse.models import Pallet
from warehouse.seeding import seed_demo


class Command(BaseCommand):
    help = (
        "DESTRUCTIVE: delete all pallets and movement history, then re-seed. Only works on a SQLite "
        "database whose path is passed explicitly with --sqlite-path. User accounts are kept."
    )

    def add_arguments(self, parser):
        parser.add_argument("--sqlite-path", required=True, help="Path of the SQLite file you intend to reset.")

    def handle(self, *args, sqlite_path, **options):
        db = settings.DATABASES["default"]
        if db["ENGINE"] != "django.db.backends.sqlite3":
            raise CommandError("Refusing to reset: the configured database is not SQLite.")
        configured, requested = Path(db["NAME"]).resolve(), Path(sqlite_path).resolve()
        if configured != requested:
            raise CommandError(f"Refusing to reset: --sqlite-path {requested} is not the configured database {configured}.")

        with transaction.atomic():
            deleted, _ = Pallet.objects.all().delete()
            self.stdout.write(f"Deleted {deleted} pallet records from {configured}.")
            seed_demo(log=self.stdout.write)
        self.stdout.write(self.style.SUCCESS("Warehouse reset complete."))
