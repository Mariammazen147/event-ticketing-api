import string

from django.conf import settings
from django.db import models

ROW_LABELS = string.ascii_uppercase  # rows are labelled A, B, C, ...


class Venue(models.Model):
    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="venues"
    )
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.city})"

    def add_section(self, name, rows, seats_per_row):
        """Create a rectangular section: rows A, B, ... each with seats 1..seats_per_row."""
        section = Section.objects.create(venue=self, name=name)
        Seat.objects.bulk_create(
            Seat(section=section, row=row, number=number)
            for row in ROW_LABELS[:rows]
            for number in range(1, seats_per_row + 1)
        )
        return section


class Section(models.Model):
    """A priced area of a venue, e.g. VIP, Orchestra, Balcony."""

    venue = models.ForeignKey(Venue, on_delete=models.CASCADE, related_name="sections")
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["venue", "name"], name="unique_section_name_per_venue")
        ]

    def __str__(self):
        return f"{self.venue.name} / {self.name}"


class Seat(models.Model):
    """A physical seat, identified by section + row letter + number (e.g. VIP A-7)."""

    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="seats")
    row = models.CharField(max_length=5)
    number = models.PositiveIntegerField()

    class Meta:
        ordering = ["section_id", "row", "number"]
        constraints = [
            models.UniqueConstraint(
                fields=["section", "row", "number"], name="unique_seat_position"
            )
        ]

    @property
    def label(self):
        return f"{self.row}-{self.number}"

    def __str__(self):
        return f"{self.section.name} {self.label}"
