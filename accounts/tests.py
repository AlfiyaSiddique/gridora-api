from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import Role, User
from warehouse.tests.helpers import client_for, make_user

PASSWORD = "Sturdy-Pass-2026!"


class AuthTests(TestCase):
    def setUp(self):
        self.user = make_user("tech", Role.TECHNICIAN, PASSWORD)
        self.client = APIClient()

    def login(self, username="tech", password=PASSWORD):
        return self.client.post("/api/auth/login/", {"username": username, "password": password}, format="json")

    def test_login_returns_token_and_profile(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["role"], Role.TECHNICIAN)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {response.data['token']}")
        self.assertEqual(self.client.get("/api/auth/me/").data["username"], "tech")

    def test_bad_credentials_and_inactive_users_get_same_generic_error(self):
        wrong = self.login(password="nope")
        self.user.is_active = False
        self.user.save()
        inactive = self.login()
        for response in (wrong, inactive):
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data["detail"], "Invalid username or password.")

    def test_logout_revokes_token(self):
        token = self.login().data["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_expired_token_is_rejected_and_replaced_on_login(self):
        token = self.login().data["token"]
        Token.objects.filter(key=token).update(created=timezone.now() - timedelta(hours=13))
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        response = self.client.get("/api/auth/me/")
        self.assertEqual(response.status_code, 401)
        self.assertIn("expired", response.data["detail"])
        self.assertNotEqual(self.login().data["token"], token)


class PasswordHashingTests(TestCase):
    def test_production_hasher_is_argon2id_with_owasp_parameters(self):
        # The test settings swap in a fast hasher, so exercise the class directly.
        from accounts.hashers import OwaspArgon2PasswordHasher

        hasher = OwaspArgon2PasswordHasher()
        encoded = hasher.encode("Sturdy-Pass-2026!", hasher.salt())
        self.assertTrue(encoded.startswith("argon2$argon2id$v=19$m=19456,t=2,p=1$"))
        self.assertTrue(hasher.verify("Sturdy-Pass-2026!", encoded))
        self.assertFalse(hasher.verify("wrong", encoded))


class UserAdministrationTests(TestCase):
    def setUp(self):
        self.admin = make_user("boss", Role.ADMIN)
        self.client = client_for(self.admin)

    def create(self, **overrides):
        body = {"username": "newbie", "role": Role.TECHNICIAN, "password": "Fresh-Password-2026"}
        body.update(overrides)
        return self.client.post("/api/users/", body, format="json")

    def test_admin_creates_user_who_can_log_in(self):
        response = self.create(first_name="Asha")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn("password", response.data)
        login = APIClient().post("/api/auth/login/", {"username": "newbie", "password": "Fresh-Password-2026"},
                                 format="json")
        self.assertEqual(login.status_code, 200)

    def test_admin_role_cannot_be_assigned_via_api(self):
        self.assertEqual(self.create(role=Role.ADMIN).status_code, 400)
        target = make_user("worker")
        response = self.client.patch(f"/api/users/{target.pk}/", {"role": Role.ADMIN}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_weak_password_and_case_insensitive_duplicate_rejected(self):
        weak = self.create(password="short")
        self.assertEqual(weak.status_code, 400)
        self.assertIn("password", weak.data["errors"])
        self.create()
        duplicate = self.create(username="NEWBIE")
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("username", duplicate.data["errors"])

    def test_role_change_takes_effect_immediately(self):
        worker = make_user("worker", Role.TECHNICIAN)
        worker_client = client_for(worker)
        self.assertEqual(worker_client.get("/api/dashboard/").status_code, 403)
        self.client.patch(f"/api/users/{worker.pk}/", {"role": Role.AUDITOR}, format="json")
        self.assertEqual(worker_client.get("/api/dashboard/").status_code, 200)

    def test_deactivation_revokes_sessions(self):
        worker = make_user("worker")
        worker_client = client_for(worker)
        response = self.client.patch(f"/api/users/{worker.pk}/", {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Token.objects.filter(user=worker).exists())
        self.assertEqual(worker_client.get("/api/warehouse/").status_code, 401)

    def test_password_reset_revokes_sessions_and_changes_password(self):
        worker = make_user("worker")
        worker_client = client_for(worker)
        response = self.client.post(f"/api/users/{worker.pk}/set-password/", {"password": "Brand-New-Pass-77"},
                                    format="json")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(worker_client.get("/api/warehouse/").status_code, 401)
        worker.refresh_from_db()
        self.assertTrue(worker.check_password("Brand-New-Pass-77"))

    def test_admin_accounts_cannot_be_modified_in_app(self):
        other_admin = make_user("other_admin", Role.ADMIN)
        for target in (self.admin, other_admin):
            with self.subTest(target=target.username):
                self.assertEqual(
                    self.client.patch(f"/api/users/{target.pk}/", {"is_active": False}, format="json").status_code, 403
                )
                self.assertEqual(
                    self.client.post(f"/api/users/{target.pk}/set-password/", {"password": "Whatever-Pass-123"},
                                     format="json").status_code,
                    403,
                )
        self.assertTrue(User.objects.get(pk=self.admin.pk).is_active)

    def test_users_cannot_be_deleted(self):
        worker = make_user("worker")
        self.assertEqual(self.client.delete(f"/api/users/{worker.pk}/").status_code, 405)
