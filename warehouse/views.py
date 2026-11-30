from django.conf import settings
from django.db.models import CharField, F, Sum, Value
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from accounts.permissions import CanAudit, CanOperateStock
from warehouse import services
from warehouse.history import HISTORY_DEFINITION, occupancy_history
from warehouse.models import STORAGE_CAPACITY, TRANSFER_POINT, Location, Pallet, Shuttle
from warehouse.serializers import (
    LoadPalletSerializer,
    LocationSerializer,
    MovementSerializer,
    PalletSerializer,
    ShuttleSerializer,
)


def _summary(occupied: int) -> dict:
    return {
        "capacity": STORAGE_CAPACITY,
        "occupied": occupied,
        "free": STORAGE_CAPACITY - occupied,
        "utilization_percent": round(occupied * 100 / STORAGE_CAPACITY),
    }


@api_view(["GET"])
def warehouse_snapshot(request):
    """The whole floor in one response: polled by every client every few seconds.

    Two queries regardless of state (locations + in-stock pallets), and the
    payload stays small because the floor has at most 24 pallets.
    """
    pallets = Pallet.objects.in_stock().select_related("location", "loaded_by")
    by_location = {pallet.location_id: pallet for pallet in pallets}
    locations = LocationSerializer(
        Location.objects.all(), many=True, context={"pallets_by_location": by_location}
    ).data
    return Response(
        {
            "transfer_point": TRANSFER_POINT,
            "locations": locations,
            "summary": _summary(len(by_location)),
            "generated_at": timezone.now(),
        }
    )


@api_view(["POST"])
@permission_classes([CanOperateStock])
def load(request):
    serializer = LoadPalletSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    pallet = services.load_pallet(
        user=request.user,
        pallet_number=data["pallet_number"],
        barcode=data["barcode"],
        product_name=data["product_name"],
        quantity=data["quantity"],
        location_code=data["location"],
    )
    return Response(PalletSerializer(pallet).data, status=status.HTTP_201_CREATED)


@api_view(["GET"])
def pallet_detail(request, pk: int):
    pallet = Pallet.objects.select_related("location", "loaded_by", "unloaded_by").filter(pk=pk).first()
    if pallet is None:
        raise NotFound("Pallet not found.")
    return Response(PalletSerializer(pallet).data)


@api_view(["POST"])
@permission_classes([CanOperateStock])
def unload(request, pk: int):
    pallet = services.unload_pallet(user=request.user, pallet_id=pk)
    return Response(PalletSerializer(pallet).data)


@api_view(["GET"])
@permission_classes([CanAudit])
def dashboard(request):
    in_stock = Pallet.objects.in_stock()
    oldest = in_stock.select_related("location", "loaded_by").order_by("loaded_at").first()
    return Response(
        {
            **_summary(in_stock.count()),
            "units_in_stock": in_stock.aggregate(total=Sum("quantity"))["total"] or 0,
            "oldest_pallet": PalletSerializer(oldest).data if oldest else None,
            "history": occupancy_history(days=7),
            "history_definition": HISTORY_DEFINITION,
            "time_zone": settings.WAREHOUSE_TIME_ZONE,
        }
    )


def _movement_rows(kind: str, at_field: str, actor_field: str, queryset):
    # order_by() clears Pallet's default ordering: SQL forbids ORDER BY inside
    # the parts of a UNION; the combined query is ordered instead.
    return queryset.order_by().annotate(
        kind=Value(kind, output_field=CharField()),
        at=F(at_field),
        actor=F(actor_field),
        location_code=F("location__code"),
    ).values("id", "pallet_number", "product_name", "quantity", "kind", "at", "actor", "location_code")


@api_view(["GET"])
@permission_classes([CanAudit])
def movements(request):
    """Most recent loads and unloads, newest first (the audit ledger).

    Each pallet row yields up to two movements, so the feed is a UNION of a
    "loads" projection and an "unloads" projection of the same table.
    """
    try:
        limit = max(1, min(int(request.query_params.get("limit", 25)), 100))
    except ValueError:
        limit = 25
    loads = _movement_rows("LOAD", "loaded_at", "loaded_by__username", Pallet.objects.all())
    unloads = _movement_rows(
        "UNLOAD", "unloaded_at", "unloaded_by__username", Pallet.objects.filter(unloaded_at__isnull=False)
    )
    rows = loads.union(unloads, all=True).order_by("-at")[:limit]
    return Response(MovementSerializer(rows, many=True).data)


@api_view(["GET"])
def shuttle(request):
    record = Shuttle.objects.order_by("pk").first()
    if record is None:
        raise NotFound("No shuttle is registered yet. Run the seed command.")
    return Response(ShuttleSerializer(record).data)
