from django.test import TestCase

from accounts.models import Role
from warehouse.seeding import seed_shuttle
from warehouse.tests.helpers import client_for, load_payload, make_user

OK = "ok"  # any 2xx

# (method, path, body) -> expected outcome per role. Mirrors the table in
# accounts/permissions.py; anonymous callers always get 401.
MATRIX = [
    ("get", "/api/warehouse/", None, {Role.ADMIN: OK, Role.AUDITOR: OK, Role.TECHNICIAN: OK}),
    ("get", "/api/shuttle/", None, {Role.ADMIN: OK, Role.AUDITOR: OK, Role.TECHNICIAN: OK}),
    ("post", "/api/pallets/", "load", {Role.ADMIN: OK, Role.AUDITOR: 403, Role.TECHNICIAN: OK}),
    ("get", "/api/dashboard/", None, {Role.ADMIN: OK, Role.AUDITOR: OK, Role.TECHNICIAN: 403}),
    ("get", "/api/movements/", None, {Role.ADMIN: OK, Role.AUDITOR: OK, Role.TECHNICIAN: 403}),
    ("get", "/api/users/", None, {Role.ADMIN: OK, Role.AUDITOR: 403, Role.TECHNICIAN: 403}),
    ("post", "/api/users/", "user", {Role.ADMIN: OK, Role.AUDITOR: 403, Role.TECHNICIAN: 403}),
]


class PermissionMatrixTests(TestCase):
    def setUp(self):
        seed_shuttle(log=lambda *_: None)
        self.users = {role: make_user(f"user_{role.lower()}", role) for role in Role}

    def _body(self, kind: str, role: str):
        if kind == "load":
            # Unique values per role so successful loads don't collide.
            index = list(Role).index(role)
            return load_payload(pallet_number=f"PLT-P{index}", barcode=f"PERM0000{index}", location=f"C{index + 2}")
        if kind == "user":
            return {"username": f"new_{role.lower()}", "role": Role.AUDITOR, "password": "Another-Strong-Pass-99"}
        return None

    def test_role_matrix(self):
        for method, path, body_kind, expected in MATRIX:
            for role, outcome in expected.items():
                with self.subTest(path=path, method=method, role=role):
                    client = client_for(self.users[role])
                    response = getattr(client, method)(path, self._body(body_kind, role), format="json")
                    if outcome == OK:
                        self.assertLess(response.status_code, 300, response.data)
                    else:
                        self.assertEqual(response.status_code, outcome)

    def test_anonymous_requests_are_rejected(self):
        client = client_for(None)
        for method, path, body_kind, _ in MATRIX:
            with self.subTest(path=path):
                response = getattr(client, method)(path, self._body(body_kind, Role.ADMIN), format="json")
                self.assertEqual(response.status_code, 401)

    def test_auditor_cannot_unload(self):
        pallet_id = client_for(self.users[Role.TECHNICIAN]).post("/api/pallets/", load_payload(), format="json").data["id"]
        response = client_for(self.users[Role.AUDITOR]).post(f"/api/pallets/{pallet_id}/unload/")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "permission_denied")

    def test_health_needs_no_auth(self):
        response = client_for(None).get("/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"status": "ok"})
