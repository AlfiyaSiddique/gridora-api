import re

from rest_framework import serializers

from warehouse.models import Location, Pallet, Shuttle

PALLET_NUMBER_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,19}$")
BARCODE_RE = re.compile(r"^[A-Z0-9]{6,32}$")


class PalletSerializer(serializers.ModelSerializer):
    location = serializers.CharField(source="location.code")
    loaded_by = serializers.CharField(source="loaded_by.username")
    unloaded_by = serializers.CharField(source="unloaded_by.username", default=None)

    class Meta:
        model = Pallet
        fields = [
            "id", "pallet_number", "barcode", "product_name", "quantity", "location",
            "loaded_at", "loaded_by", "unloaded_at", "unloaded_by",
        ]
        read_only_fields = fields


class LoadPalletSerializer(serializers.Serializer):
    """Input format rules for Load. State rules (free location, duplicates) live in services."""

    pallet_number = serializers.CharField(max_length=20)
    barcode = serializers.CharField(max_length=32)
    product_name = serializers.CharField(min_length=2, max_length=120)
    quantity = serializers.IntegerField(min_value=1, max_value=100_000)
    location = serializers.CharField(max_length=2)

    def validate_pallet_number(self, value: str) -> str:
        value = value.strip().upper()
        if not PALLET_NUMBER_RE.match(value):
            raise serializers.ValidationError(
                "Use 3-20 letters, digits or hyphens, starting with a letter or digit (e.g. PLT-1042)."
            )
        return value

    def validate_barcode(self, value: str) -> str:
        value = value.strip().upper()
        if not BARCODE_RE.match(value):
            raise serializers.ValidationError("Use 6-32 letters or digits, without spaces.")
        return value

    def validate_product_name(self, value: str) -> str:
        return " ".join(value.split())  # trim and collapse inner whitespace

    def validate_location(self, value: str) -> str:
        return value.strip().upper()


class LocationSerializer(serializers.ModelSerializer):
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = ["code", "column", "row", "kind", "pallet"]

    def get_pallet(self, location: Location):
        pallet = self.context["pallets_by_location"].get(location.pk)
        return PalletSerializer(pallet).data if pallet else None


class MovementSerializer(serializers.Serializer):
    pallet_id = serializers.IntegerField(source="id")
    kind = serializers.CharField()
    at = serializers.DateTimeField()
    actor = serializers.CharField()
    location = serializers.CharField(source="location_code")
    pallet_number = serializers.CharField()
    product_name = serializers.CharField()
    quantity = serializers.IntegerField()


class ShuttleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "battery_percent", "updated_at"]
