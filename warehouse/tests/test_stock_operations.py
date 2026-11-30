from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import Role
from warehouse.models import Location, Pallet
from warehouse.tests.helpers import client_for, load_payload, make_user


class LoadTests(TestCase):
    def setUp(self):
        self.tech = make_user("tech", Role.TECHNICIAN)
        self.client = client_for(self.tech)

    def test_load_stores_pallet_and_normalises_input(self):
        response = self.client.post(
            "/api/pallets/",
            load_payload(pallet_number=" plt-77 ", barcode="abc12345", product_name="  Blue   boxes ", location="c3"),
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["pallet_number"], "PLT-77")
        self.assertEqual(response.data["barcode"], "ABC12345")
        self.assertEqual(response.data["product_name"], "Blue boxes")
        self.assertEqual(response.data["location"], "C3")
        self.assertEqual(response.data["loaded_by"], "tech")

        snapshot = self.client.get("/api/warehouse/").data
        cell = next(loc for loc in snapshot["locations"] if loc["code"] == "C3")
        self.assertEqual(cell["pallet"]["pallet_number"], "PLT-77")
        self.assertEqual(snapshot["summary"]["occupied"], 1)
        self.assertEqual(snapshot["summary"]["free"], 23)

    def test_transfer_point_is_not_a_destination(self):
        response = self.client.post("/api/pallets/", load_payload(location="A1"), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("location", response.data["errors"])

    def test_unknown_location_rejected(self):
        response = self.client.post("/api/pallets/", load_payload(location="F9"), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("location", response.data["errors"])

    def test_occupied_location_is_a_conflict(self):
        self.client.post("/api/pallets/", load_payload(), format="json")
        response = self.client.post(
            "/api/pallets/", load_payload(pallet_number="PLT-2", barcode="8901000000002"), format="json"
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "conflict")
        self.assertIn("location", response.data["errors"])

    def test_duplicate_in_stock_pallet_number_and_barcode(self):
        self.client.post("/api/pallets/", load_payload(), format="json")
        dup_number = self.client.post("/api/pallets/", load_payload(location="B3", barcode="OTHER123"), format="json")
        self.assertEqual(dup_number.status_code, 409)
        self.assertIn("pallet_number", dup_number.data["errors"])
        dup_barcode = self.client.post("/api/pallets/", load_payload(location="B3", pallet_number="PLT-X"), format="json")
        self.assertEqual(dup_barcode.status_code, 409)
        self.assertIn("barcode", dup_barcode.data["errors"])

    def test_field_validation(self):
        cases = {
            "quantity": [0, -5, 100_001, 1.5, "ten"],
            "pallet_number": ["", "a", "PLT 1", "-PLT1"],
            "barcode": ["12345", "has space1", "x" * 33],
            "product_name": ["", "a"],
        }
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    response = self.client.post("/api/pallets/", load_payload(**{field: value}), format="json")
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(field, response.data["errors"])
        self.assertFalse(Pallet.objects.exists())

    def test_database_rejects_second_pallet_in_location(self):
        """The race-condition safety net: bypass the service and hit the constraint."""
        location = Location.objects.get(code="D4")
        common = {"product_name": "x", "quantity": 1, "location": location, "loaded_at": timezone.now(),
                  "loaded_by": self.tech}
        Pallet.objects.create(pallet_number="P1", barcode="B1", **common)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Pallet.objects.create(pallet_number="P2", barcode="B2", **common)


class UnloadTests(TestCase):
    def setUp(self):
        self.tech = make_user("tech", Role.TECHNICIAN)
        self.client = client_for(self.tech)
        self.pallet_id = self.client.post("/api/pallets/", load_payload(), format="json").data["id"]

    def test_unload_frees_location_and_keeps_history(self):
        response = self.client.post(f"/api/pallets/{self.pallet_id}/unload/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["unloaded_by"], "tech")
        self.assertIsNotNone(response.data["unloaded_at"])

        snapshot = self.client.get("/api/warehouse/").data
        self.assertIsNone(next(loc for loc in snapshot["locations"] if loc["code"] == "B2")["pallet"])
        self.assertEqual(Pallet.objects.count(), 1)  # row kept as history

    def test_second_unload_is_a_conflict(self):
        self.client.post(f"/api/pallets/{self.pallet_id}/unload/")
        response = self.client.post(f"/api/pallets/{self.pallet_id}/unload/")
        self.assertEqual(response.status_code, 409)
        self.assertIn("already unloaded", response.data["detail"])

    def test_unknown_pallet(self):
        self.assertEqual(self.client.post("/api/pallets/999999/unload/").status_code, 404)

    def test_same_pallet_number_can_be_loaded_again_after_unload(self):
        self.client.post(f"/api/pallets/{self.pallet_id}/unload/")
        response = self.client.post("/api/pallets/", load_payload(location="E5"), format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Pallet.objects.filter(pallet_number="PLT-9001").count(), 2)
