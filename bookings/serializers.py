from rest_framework import serializers
from rest_framework.reverse import reverse

from events.models import Event

from .models import Hold, Order, Ticket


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


class CheckoutSerializer(serializers.Serializer):
    payment_token = serializers.CharField(
        default="tok_visa",
        help_text="Simulated payment. Use 'tok_declined' to test a declined card.",
    )


class TicketSerializer(serializers.ModelSerializer):
    event_title = serializers.CharField(source="event.title", read_only=True)
    section_name = serializers.CharField(source="seat.section.name", read_only=True)
    row = serializers.CharField(source="seat.row", read_only=True)
    seat_number = serializers.IntegerField(source="seat.number", read_only=True)
    qr_url = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = (
            "code", "order", "event", "event_title", "section_name", "row", "seat_number",
            "price", "checked_in_at", "qr_url",
        )
        read_only_fields = fields

    def get_qr_url(self, ticket) -> str:
        url = reverse("ticket-qr", args=[ticket.code])
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url


class OrderSerializer(serializers.ModelSerializer):
    event_title = serializers.CharField(source="event.title", read_only=True)
    tickets = TicketSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = ("id", "event", "event_title", "total", "payment_reference", "created_at", "tickets")
        read_only_fields = fields


class CheckInSerializer(serializers.Serializer):
    code = serializers.CharField(help_text="The ticket code read from the QR code.")
