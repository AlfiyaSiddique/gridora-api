"""Stock operations: the only code paths that change warehouse occupancy.

Views validate input *format*; these functions enforce warehouse *state*
rules and keep every change atomic. They take an optional ``at`` timestamp
so the seed command can replay realistic history through exactly the same
rules the API uses.

Concurrency model
-----------------
* Load: friendly pre-checks inside a transaction, backed by partial unique
  constraints. If two technicians race for the same location, the loser's
  INSERT fails with IntegrityError and receives a 409, on SQLite and
  Postgres alike, without any explicit locking.
* Unload: a single conditional UPDATE ("set unloaded_at where it is still
  NULL") is an atomic compare-and-set. Exactly one of several concurrent
  unloads can succeed; the others see 0 updated rows and receive a 409.
"""
from datetime import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from accounts.models import User
from config.exceptions import Conflict
from warehouse.history import warehouse_tz
from warehouse.models import TRANSFER_POINT, Location, Pallet


def _ensure_can_store(location: Location, pallet_number: str, barcode: str) -> None:
    """Raise a specific 409 if the load would break a one-in-stock rule."""
    in_stock = Pallet.objects.in_stock()

    occupant = in_stock.filter(location=location).first()
    if occupant:
        raise Conflict(f"{location.code} is already occupied by pallet {occupant.pallet_number}.", field="location")

    duplicate = in_stock.filter(pallet_number=pallet_number).select_related("location").first()
    if duplicate:
        raise Conflict(
            f"Pallet {pallet_number} is already in stock at {duplicate.location.code}.", field="pallet_number"
        )

    duplicate = in_stock.filter(barcode=barcode).select_related("location").first()
    if duplicate:
        raise Conflict(
            f"Barcode {barcode} already belongs to pallet {duplicate.pallet_number} "
            f"at {duplicate.location.code}.",
            field="barcode",
        )


def load_pallet(
    *,
    user: User,
    pallet_number: str,
    barcode: str,
    product_name: str,
    quantity: int,
    location_code: str,
    at: datetime | None = None,
) -> Pallet:
    """Palletise at A1 and move the pallet to a free storage location."""
    location = Location.objects.filter(code=location_code).first()
    if location is None:
        raise ValidationError({"location": [f"{location_code} is not a location on this floor."]})
    if not location.is_storage:
        raise ValidationError(
            {"location": [f"{TRANSFER_POINT} is the transfer point. Choose a storage location."]}
        )

    try:
        with transaction.atomic():
            _ensure_can_store(location, pallet_number, barcode)
            pallet = Pallet.objects.create(
                pallet_number=pallet_number,
                barcode=barcode,
                product_name=product_name,
                quantity=quantity,
                location=location,
                loaded_at=at or timezone.now(),
                loaded_by=user,
            )
    except IntegrityError:
        # Another request committed between our check and our INSERT. Re-run
        # the checks to report exactly what was taken, or fall back to a
        # generic conflict if the competing change has already disappeared.
        _ensure_can_store(location, pallet_number, barcode)
        raise Conflict("The warehouse changed while saving. Refresh and try again.") from None
    return pallet


def unload_pallet(*, user: User, pallet_id: int, at: datetime | None = None) -> Pallet:
    """Return an in-stock pallet to A1, removing it from stock.

    The target is the pallet id, not a location: a technician looking at a
    stale screen can never unload a *different* pallet that has since been
    placed in the same location.
    """
    updated = Pallet.objects.in_stock().filter(pk=pallet_id).update(
        unloaded_at=at or timezone.now(), unloaded_by=user
    )
    pallet = Pallet.objects.select_related("location", "loaded_by", "unloaded_by").filter(pk=pallet_id).first()
    if pallet is None:
        raise NotFound("Pallet not found.")
    if not updated:
        when = timezone.localtime(pallet.unloaded_at, warehouse_tz()).strftime("%d %b %H:%M")
        raise Conflict(
            f"Pallet {pallet.pallet_number} was already unloaded from {pallet.location.code} "
            f"by {pallet.unloaded_by.username} ({when})."
        )
    return pallet
