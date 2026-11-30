import os
from datetime import datetime, timedelta
from unittest import mock

from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import Role, User
from warehouse import services
from warehouse.history import occupancy_history
from warehouse.models import Pallet, Shuttle
from warehouse.seeding import seed_demo
from warehouse.tests.helpers import client_for, make_user

TZ = ZoneInfo("Asia/Kolkata")


def at(day_offset: int, hour: int, now: datetime) -> datetime:
    base = now.astimezone(TZ).replace(hour=hour, minute=0, second=0, microsecond=0)
    return base + timedelta(days=day_offset)


@override_settings(WAREHOUSE_TIME_ZONE="Asia/Kolkata")
class HistoryTests(TestCase):
    def setUp(self):
        self.tech = make_user("tech")

    def _load(self, n: int, location: str, when: datetime) -> Pallet:
        return services.load_pallet(user=self.tech, pallet_number=f"PLT-{n}", barcode=f"HIST{n:05d}",
                                    product_name="Item", quantity=5, location_code=location, at=when)

    def test_end_of_day_occupancy_and_daily_movements(self):
        now = datetime(2026, 11, 30, 15, 0, tzinfo=TZ)
        a = self._load(1, "B1", at(-3, 9, now))   # loaded 3 days ago, still in stock
        b = self._load(2, "B2", at(-2, 10, now))  # loaded 2 days ago...
        services.unload_pallet(user=self.tech, pallet_id=b.pk, at=at(-1, 11, now))  # ...unloaded yesterday
        self._load(3, "B3", at(0, 9, now))        # loaded today

        history = occupancy_history(days=7, now=now)
        by_date = {entry["date"]: entry for entry in history}

        self.assertEqual(len(history), 7)
        self.assertEqual(history[-1]["date"], "2026-11-30")
        self.assertTrue(history[-1]["is_today"])
        self.assertEqual(by_date["2026-11-26"]["occupied"], 0)
        self.assertEqual(by_date["2026-11-27"]["occupied"], 1)
        self.assertEqual(by_date["2026-11-28"]["occupied"], 2)
        self.assertEqual(by_date["2026-11-29"]["occupied"], 1)
        self.assertEqual(by_date["2026-11-29"]["unloads"], 1)
        self.assertEqual(by_date["2026-11-30"]["occupied"], 2)  # live: a and pallet 3
        self.assertEqual(by_date["2026-11-30"]["loads"], 1)
        self.assertEqual(by_date["2026-11-28"]["free"], 22)
        self.assertTrue(a.in_stock)

    def test_today_matches_live_dashboard_counts(self):
        seed_demo(log=lambda *_: None)
        data = client_for(User.objects.get(role=Role.ADMIN)).get("/api/dashboard/").data
        self.assertEqual(data["history"][-1]["occupied"], data["occupied"])
        self.assertEqual(data["occupied"], Pallet.objects.in_stock().count())
        self.assertEqual(data["occupied"] + data["free"], 24)


ENV = {
    "EVAL_ADMIN_USERNAME": "eval_admin", "EVAL_ADMIN_PASSWORD": "Admin-Password-111",
    "EVAL_AUDITOR_USERNAME": "eval_auditor", "EVAL_AUDITOR_PASSWORD": "Auditor-Password-222",
    "EVAL_TECHNICIAN_USERNAME": "eval_tech", "EVAL_TECHNICIAN_PASSWORD": "Tech-Password-333",
}


class SeedTests(TestCase):
    quiet = staticmethod(lambda *_: None)

    @mock.patch.dict(os.environ, ENV)
    def test_seed_is_idempotent_and_reads_eval_credentials(self):
        seed_demo(log=self.quiet)
        pallets, in_stock = Pallet.objects.count(), Pallet.objects.in_stock().count()
        self.assertGreater(in_stock, 0)
        self.assertLess(in_stock, 24, "demo floor must leave room to load")

        with mock.patch.dict(os.environ, {"EVAL_TECHNICIAN_PASSWORD": "Rotated-Password-444"}):
            seed_demo(log=self.quiet)

        self.assertEqual(User.objects.count(), 3)
        self.assertEqual(Shuttle.objects.count(), 1)
        self.assertEqual(Pallet.objects.count(), pallets)  # history not duplicated
        self.assertEqual(Pallet.objects.in_stock().count(), in_stock)
        self.assertTrue(User.objects.get(username="eval_admin").check_password("Admin-Password-111"))
        self.assertTrue(User.objects.get(username="eval_tech").check_password("Rotated-Password-444"))
        self.assertEqual(User.objects.get(username="eval_auditor").role, Role.AUDITOR)

    @mock.patch.dict(os.environ, ENV)
    def test_seed_reactivates_demo_account_but_keeps_real_data(self):
        seed_demo(log=self.quiet)
        auditor = User.objects.get(username="eval_auditor")
        auditor.is_active = False
        auditor.save()
        make_user("real_person", Role.TECHNICIAN)

        seed_demo(log=self.quiet)
        self.assertTrue(User.objects.get(username="eval_auditor").is_active)
        self.assertTrue(User.objects.filter(username="real_person").exists())

    def test_seeded_history_is_never_in_the_future(self):
        seed_demo(log=self.quiet)
        now = timezone.now()
        self.assertFalse(Pallet.objects.filter(loaded_at__gt=now).exists())
        self.assertFalse(Pallet.objects.filter(unloaded_at__gt=now).exists())
