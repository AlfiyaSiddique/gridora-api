from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    ADMIN = "ADMIN", "Admin"
    AUDITOR = "AUDITOR", "Auditor"
    TECHNICIAN = "TECHNICIAN", "Technician"


class User(AbstractUser):
    """An application user with exactly one role.

    A single ``role`` column (rather than Django groups/permissions) keeps the
    three fixed roles of the brief explicit and easy to reason about.
    ``is_active`` doubles as "has access": removing access deactivates the
    account instead of deleting it, so pallet movements stay attributable.
    """

    role = models.CharField(max_length=16, choices=Role.choices, default=Role.TECHNICIAN)

    class Meta:
        ordering = ["username"]

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN
