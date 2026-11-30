from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

COLUMNS = "ABCDE"
ROWS = range(1, 6)
TRANSFER_POINT = "A1"
STORAGE_CAPACITY = len(COLUMNS) * len(ROWS) - 1  # 24: every cell except A1.


class Location(models.Model):
    """One cell of the fixed 5x5 floor.

    The 25 rows are created by a data migration because the floor layout is
    structural, not demo data: a fresh database always has a complete grid.
    """

    class Kind(models.TextChoices):
        TRANSFER = "TRANSFER", "Transfer point"
        STORAGE = "STORAGE", "Storage"

    code = models.CharField(max_length=2, unique=True)
    column = models.CharField(max_length=1)
    row = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=8, choices=Kind.choices)

    class Meta:
        ordering = ["row", "column"]
        constraints = [models.UniqueConstraint(fields=["column", "row"], name="unique_grid_cell")]

    def __str__(self) -> str:
        return self.code

    @property
    def is_storage(self) -> bool:
        return self.kind == self.Kind.STORAGE


class PalletQuerySet(models.QuerySet):
    def in_stock(self):
        return self.filter(unloaded_at__isnull=True)


IN_STOCK = Q(unloaded_at__isnull=True)


class Pallet(models.Model):
    """One stay of a pallet in the warehouse: created by Load, closed by Unload.

    A row is never deleted. Unloading stamps ``unloaded_at``/``unloaded_by``,
    so the table doubles as the movement ledger from which the occupancy
    history is derived. The same physical pallet number can be loaded again
    later; that creates a new row.

    The partial unique constraints are the real concurrency guarantee: even if
    two requests race past the application checks, the database refuses a
    second in-stock pallet in the same location, or a duplicate in-stock
    pallet number or barcode.
    """

    pallet_number = models.CharField(max_length=20)
    barcode = models.CharField(max_length=32)
    product_name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1), MaxValueValidator(100_000)])
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="pallets")

    loaded_at = models.DateTimeField(db_index=True)
    loaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    unloaded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    unloaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    objects = PalletQuerySet.as_manager()

    class Meta:
        ordering = ["-loaded_at"]
        constraints = [
            models.UniqueConstraint(fields=["location"], condition=IN_STOCK, name="one_pallet_per_location"),
            models.UniqueConstraint(fields=["pallet_number"], condition=IN_STOCK, name="unique_in_stock_pallet_number"),
            models.UniqueConstraint(fields=["barcode"], condition=IN_STOCK, name="unique_in_stock_barcode"),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="pallet_quantity_positive"),
            models.CheckConstraint(
                condition=Q(unloaded_at__isnull=True) | Q(unloaded_at__gte=F("loaded_at")),
                name="unload_after_load",
            ),
            models.CheckConstraint(
                condition=Q(unloaded_at__isnull=True, unloaded_by__isnull=True)
                | Q(unloaded_at__isnull=False, unloaded_by__isnull=False),
                name="unload_fields_together",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.pallet_number} @ {self.location_id}"

    @property
    def in_stock(self) -> bool:
        return self.unloaded_at is None


class Shuttle(models.Model):
    """The single shuttle serving the floor. Values are stored, not simulated."""

    class Status(models.TextChoices):
        IDLE = "IDLE", "Idle"
        BUSY = "BUSY", "Busy"
        CHARGING = "CHARGING", "Charging"
        MAINTENANCE = "MAINTENANCE", "Maintenance"
        OFFLINE = "OFFLINE", "Offline"

    identifier = models.CharField(max_length=32, unique=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.IDLE)
    battery_percent = models.PositiveSmallIntegerField(validators=[MaxValueValidator(100)])
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(battery_percent__lte=100), name="battery_at_most_100")]

    def __str__(self) -> str:
        return self.identifier
