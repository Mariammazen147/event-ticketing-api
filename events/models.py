from django.conf import settings
from django.db import models


class Event(models.Model):
    class Category(models.TextChoices):
        CONCERT = "concert", "Concert"
        THEATRE = "theatre", "Theatre"
        SPORTS = "sports", "Sports"
        CONFERENCE = "conference", "Conference"
        COMEDY = "comedy", "Comedy"
        OTHER = "other", "Other"

    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="events"
    )
    venue = models.ForeignKey("venues.Venue", on_delete=models.PROTECT, related_name="events")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    # Drafts are only visible to their organizer.
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at"]
        indexes = [models.Index(fields=["is_published", "starts_at"])]

    def __str__(self):
        return self.title


class EventPrice(models.Model):
    """Ticket price for one section of the venue at one event."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="prices")
    section = models.ForeignKey("venues.Section", on_delete=models.CASCADE, related_name="+")
    price = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["price"]
        constraints = [
            models.UniqueConstraint(fields=["event", "section"], name="one_price_per_section"),
            models.CheckConstraint(condition=models.Q(price__gte=0), name="price_not_negative"),
        ]

    def __str__(self):
        return f"{self.event} / {self.section.name}: {self.price}"
