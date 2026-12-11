import string

from django.db import transaction
from rest_framework import serializers

from .models import Seat, Section, Venue

ROW_LABELS = string.ascii_uppercase  # rows are labelled A, B, C, ...


class SectionLayoutSerializer(serializers.Serializer):
    """Input shape for one section: a rectangle of rows x seats_per_row."""

    name = serializers.CharField(max_length=100)
    rows = serializers.IntegerField(min_value=1, max_value=len(ROW_LABELS))
    seats_per_row = serializers.IntegerField(min_value=1, max_value=100)


class SectionSerializer(serializers.ModelSerializer):
    rows = serializers.SerializerMethodField()
    seat_count = serializers.IntegerField(source="seats.count", read_only=True)

    class Meta:
        model = Section
        fields = ("id", "name", "rows", "seat_count")

    def get_rows(self, section) -> list[str]:
        return sorted({seat.row for seat in section.seats.all()})


class VenueSerializer(serializers.ModelSerializer):
    organizer = serializers.StringRelatedField()
    sections = SectionSerializer(many=True, read_only=True)
    layout = SectionLayoutSerializer(
        many=True,
        write_only=True,
        help_text="Seat map, e.g. [{'name': 'VIP', 'rows': 2, 'seats_per_row': 10}]",
    )

    class Meta:
        model = Venue
        fields = ("id", "name", "address", "city", "organizer", "sections", "layout", "created_at")
        read_only_fields = ("id", "organizer", "created_at")

    def get_fields(self):
        fields = super().get_fields()
        # The seat map is fixed once the venue exists: tickets point at its seats.
        if self.instance is not None:
            fields.pop("layout")
        return fields

    def validate_layout(self, layout):
        if not layout:
            raise serializers.ValidationError("A venue needs at least one section.")
        names = [section["name"] for section in layout]
        if len(names) != len(set(names)):
            raise serializers.ValidationError("Section names must be unique.")
        return layout

    @transaction.atomic
    def create(self, validated_data):
        layout = validated_data.pop("layout")
        venue = Venue.objects.create(**validated_data)
        for spec in layout:
            section = Section.objects.create(venue=venue, name=spec["name"])
            Seat.objects.bulk_create(
                Seat(section=section, row=row, number=number)
                for row in ROW_LABELS[: spec["rows"]]
                for number in range(1, spec["seats_per_row"] + 1)
            )
        return venue
