from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import Role, User


def make_user(username: str, role: str = Role.TECHNICIAN, password: str = "Sturdy-Pass-2026!") -> User:
    user = User(username=username, role=role)
    user.set_password(password)
    user.save()
    return user


def client_for(user: User | None) -> APIClient:
    client = APIClient()
    if user is not None:
        token, _ = Token.objects.get_or_create(user=user)
        client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    return client


def load_payload(**overrides) -> dict:
    payload = {
        "pallet_number": "PLT-9001",
        "barcode": "8901000009001",
        "product_name": "Test widgets",
        "quantity": 40,
        "location": "B2",
    }
    payload.update(overrides)
    return payload
