from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from venues.models import Venue

from .models import Event, EventPrice


class EventPriceSerializer(serializers.ModelSerializer):
    section_name = serializers.CharField(source="section.name", read_only=True)

    class Meta:
        model = EventPrice
        fields = ("section", "section_name", "price")
        extra_kwargs = {"price": {"min_value": 0}}


class EventSerializer(serializers.ModelSerializer):
    organizer = serializers.StringRelatedField()
    venue = serializers.PrimaryKeyRelatedField(queryset=Venue.objects.all())
    venue_name = serializers.CharField(source="venue.name", read_only=True)
    city = serializers.CharField(source="venue.city", read_only=True)
    prices = EventPriceSerializer(many=True)
    min_price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Event
        fields = (
            "id", "title", "description", "category", "starts_at", "ends_at",
            "is_published", "organizer", "venue", "venue_name", "city",
            "prices", "min_price", "created_at",
        )
        read_only_fields = ("id", "organizer", "created_at")

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None and not isinstance(self.instance, list):
            # Moving an event to another venue would break its seat holds and tickets.
            fields["venue"].read_only = True
            fields["prices"].required = False
        return fields

    def validate_starts_at(self, value):
        if value <= timezone.now():
            raise serializers.ValidationError("The event must start in the future.")
        return value

    def validate(self, attrs):
        starts_at = attrs.get("starts_at", getattr(self.instance, "starts_at", None))
        ends_at = attrs.get("ends_at", getattr(self.instance, "ends_at", None))
        if ends_at and starts_at and ends_at <= starts_at:
            raise serializers.ValidationError({"ends_at": "Must be after starts_at."})

        venue = attrs.get("venue") or self.instance.venue
        prices = attrs.get("prices")
        if prices is not None:
            if not prices and self.instance is None:
                raise serializers.ValidationError({"prices": "Give at least one section price."})
            sections = [p["section"] for p in prices]
            if any(section.venue_id != venue.id for section in sections):
                raise serializers.ValidationError(
                    {"prices": "Every section must belong to the event's venue."}
                )
            if len(sections) != len(set(sections)):
                raise serializers.ValidationError({"prices": "Each section can only have one price."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        prices = validated_data.pop("prices")
        event = Event.objects.create(**validated_data)
        EventPrice.objects.bulk_create(EventPrice(event=event, **p) for p in prices)
        return event

    @transaction.atomic
    def update(self, instance, validated_data):
        prices = validated_data.pop("prices", [])
        instance = super().update(instance, validated_data)
        # Sent prices are added or changed; sections not mentioned keep their price.
        for p in prices:
            EventPrice.objects.update_or_create(
                event=instance, section=p["section"], defaults={"price": p["price"]}
            )
        return instance
