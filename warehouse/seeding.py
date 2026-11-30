"""Reproducible demo data: demo accounts, the shuttle and 8 days of stock history.

Idempotency rules (the evaluator may run setup more than once):

* Demo accounts are created *or updated* from the ``EVAL_*`` variables, so a
  re-run fixes their role, re-activates them and applies the current password.
* The shuttle is created once.
* History is generated only while the pallet table is empty. Once any pallet
  exists (seeded or real), seeding never touches stock again.
"""
import os
import random
from datetime import datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from accounts.models import Role, User
from warehouse import services
from warehouse.history import warehouse_tz
from warehouse.models import Location, Pallet, Shuttle

DEMO_ACCOUNTS = [
    (Role.ADMIN, "ADMIN", "demo_admin"),
    (Role.AUDITOR, "AUDITOR", "demo_auditor"),
    (Role.TECHNICIAN, "TECHNICIAN", "demo_technician"),
]

PRODUCTS = [
    "Hydraulic pump HX-200", "Bearing kit 6205-2RS", "Copper cable 4mm (500 m)", "LED panel 60x60",
    "Packaging film 23 µm", "Servo motor SM-90", "Steel bolts M12 (box)", "Coolant concentrate 20 L",
    "Circuit breaker 32 A", "Conveyor belt segment", "Safety helmets (case)", "Paint primer grey 10 L",
    "Lithium cells 18650", "Air filter cartridge",
]
QUANTITIES = [12, 24, 36, 48, 60, 80, 96, 120, 150, 200]

# Target end-of-day occupancy for the 8 simulated days (oldest first). The
# last value is "now". The resulting floor is about two thirds full: busy,
# but leaves free locations for loading.
OCCUPANCY_TARGETS = [7, 11, 14, 12, 16, 18, 15, 16]
RNG_SEED = 2026


def seed_demo_accounts(log=print) -> dict[str, User]:
    users = {}
    for role, env_prefix, default_username in DEMO_ACCOUNTS:
        username = os.environ.get(f"EVAL_{env_prefix}_USERNAME") or default_username
        password = os.environ.get(f"EVAL_{env_prefix}_PASSWORD")
        user, created = User.objects.get_or_create(username=username, defaults={"role": role})
        user.role = role
        user.is_active = True
        if password:
            user.set_password(password)
        elif created:
            user.set_unusable_password()
            log(f"WARNING: EVAL_{env_prefix}_PASSWORD is not set; {username} cannot log in until it is.")
        user.save()
        users[role] = user
        log(f"{'Created' if created else 'Updated'} {role.label.lower()} account '{username}'.")
    return users


def seed_shuttle(log=print) -> Shuttle:
    shuttle, created = Shuttle.objects.get_or_create(
        identifier="SHT-01", defaults={"status": Shuttle.Status.IDLE, "battery_percent": 87}
    )
    log(f"{'Created' if created else 'Kept'} shuttle {shuttle.identifier}.")
    return shuttle


def _event_times(day, now: datetime, count: int, rng: random.Random) -> list[datetime]:
    """``count`` sorted working-hours timestamps on ``day``, never in the future."""
    start = datetime.combine(day, time(7, 30), tzinfo=warehouse_tz())
    times = sorted(start + timedelta(minutes=rng.randint(0, 11 * 60)) for _ in range(count))
    return [t for t in times if t < now - timedelta(minutes=1)]


def seed_history(technician: User, admin: User, now: datetime | None = None, log=print) -> int:
    """Replay a deterministic week of loads/unloads through the real services.

    Using ``services.load_pallet``/``unload_pallet`` means seeded history obeys
    the same constraints as live operations, and the final simulated state is
    exactly the warehouse's current stock.
    """
    if Pallet.objects.exists():
        log("Pallets already exist; leaving warehouse stock untouched.")
        return 0

    rng = random.Random(RNG_SEED)
    now = now or timezone.now()
    today = timezone.localtime(now, warehouse_tz()).date()
    storage = list(Location.objects.filter(kind=Location.Kind.STORAGE).order_by("code"))
    in_stock: dict[str, Pallet] = {}  # location code -> pallet
    serial = 0

    for offset, target in zip(range(len(OCCUPANCY_TARGETS) - 1, -1, -1), OCCUPANCY_TARGETS):
        day = today - timedelta(days=offset)
        unload_count = min(len(in_stock), rng.randint(1, 4))
        load_count = max(0, target - len(in_stock) + unload_count)
        operations = ["unload"] * unload_count + ["load"] * load_count
        rng.shuffle(operations)

        for op, at in zip(operations, _event_times(day, now, len(operations), rng)):
            actor = admin if rng.random() < 0.15 else technician
            candidates = [p for p in in_stock.values() if p.loaded_at < at]
            if op == "unload" and candidates:
                pallet = rng.choice(candidates)
                services.unload_pallet(user=actor, pallet_id=pallet.pk, at=at)
                del in_stock[pallet.location.code]
            elif len(in_stock) < len(storage):
                serial += 1
                free = [loc for loc in storage if loc.code not in in_stock]
                location = rng.choice(free)
                in_stock[location.code] = services.load_pallet(
                    user=actor,
                    pallet_number=f"PLT-{1000 + serial}",
                    barcode=f"8901{serial:09d}",
                    product_name=rng.choice(PRODUCTS),
                    quantity=rng.choice(QUANTITIES),
                    location_code=location.code,
                    at=at,
                )
    log(f"Generated {serial} pallet stays; {len(in_stock)} pallets currently in stock.")
    return serial


@transaction.atomic
def seed_demo(log=print) -> None:
    users = seed_demo_accounts(log)
    seed_shuttle(log)
    seed_history(technician=users[Role.TECHNICIAN], admin=users[Role.ADMIN], log=log)
