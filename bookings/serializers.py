from rest_framework import serializers

from events.models import Event

from .models import Hold


class SeatStatusSerializer(serializers.Serializer):
    """One seat in an event's seat map."""

    id = serializers.IntegerField()
    section = serializers.IntegerField()
    section_name = serializers.CharField()
    row = serializers.CharField()
    number = serializers.IntegerField()
    price = serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True)
    status = serializers.ChoiceField(choices=["available", "held", "sold", "not_for_sale"])


class HeldSeatSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    section_name = serializers.CharField(source="section.name")
    row = serializers.CharField()
    number = serializers.IntegerField()
    price = serializers.DecimalField(max_digits=10, decimal_places=2)


class HoldSerializer(serializers.ModelSerializer):
    event = serializers.PrimaryKeyRelatedField(queryset=Event.objects.all())
    seat_ids = serializers.ListField(
        child=serializers.IntegerField(), write_only=True, help_text="IDs of the seats to hold."
    )
    seats = HeldSeatSerializer(source="priced_seats", many=True, read_only=True)
    status = serializers.CharField(source="current_status", read_only=True)
    total = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Hold
        fields = ("id", "event", "seat_ids", "seats", "status", "total", "expires_at", "created_at")
        read_only_fields = ("id", "expires_at", "created_at")
