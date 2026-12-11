import secrets
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class HoldQuerySet(models.QuerySet):
    def active(self):
        """Holds that still reserve their seats.

        A hold whose expires_at has passed is treated as free right away, even
        if the Celery beat task has not marked it EXPIRED yet.
        """
        return self.filter(status=Hold.Status.ACTIVE, expires_at__gt=timezone.now())


class Hold(models.Model):
    """Seats reserved by one attendee for a short time while they check out."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        CONVERTED = "converted", "Converted to order"
        RELEASED = "released", "Released by user"
        EXPIRED = "expired", "Expired"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="holds")
    event = models.ForeignKey("events.Event", on_delete=models.CASCADE, related_name="holds")
    seats = models.ManyToManyField("venues.Seat", related_name="holds")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    objects = HoldQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "expires_at"])]

    def __str__(self):
        return f"Hold #{self.pk} by {self.user} ({self.current_status})"

    @property
    def is_expired(self):
        return self.expires_at <= timezone.now()

    @property
    def current_status(self):
        """Status as the user should see it right now."""
        if self.status == self.Status.ACTIVE and self.is_expired:
            return self.Status.EXPIRED
        return self.status

    def priced_seats(self):
        """The held seats, each with a `price` attribute from the event's section prices."""
        prices = {p.section_id: p.price for p in self.event.prices.all()}
        seats = list(self.seats.all())
        for seat in seats:
            seat.price = prices[seat.section_id]
        return seats

    @property
    def total(self):
        return sum((seat.price for seat in self.priced_seats()), start=Decimal("0.00"))


class Order(models.Model):
    """A paid purchase. Created from exactly one hold at checkout."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")
    event = models.ForeignKey("events.Event", on_delete=models.PROTECT, related_name="orders")
    # One-to-one: the database itself refuses a second order for the same hold.
    hold = models.OneToOneField(Hold, on_delete=models.PROTECT, related_name="order")
    total = models.DecimalField(max_digits=10, decimal_places=2)
    payment_reference = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Order #{self.pk} ({self.user})"


def generate_ticket_code():
    return secrets.token_hex(8).upper()  # 16 hex characters, e.g. 9F86D081884C7D65


class Ticket(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="tickets")
    event = models.ForeignKey("events.Event", on_delete=models.PROTECT, related_name="tickets")
    seat = models.ForeignKey("venues.Seat", on_delete=models.PROTECT, related_name="tickets")
    price = models.DecimalField(max_digits=10, decimal_places=2)
    code = models.CharField(max_length=32, unique=True, default=generate_ticket_code, editable=False)
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_in_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["id"]
        constraints = [
            # Last line of defence against double booking: whatever happens in
            # the application code, the database allows one ticket per seat per event.
            models.UniqueConstraint(fields=["event", "seat"], name="one_ticket_per_seat_per_event")
        ]

    def __str__(self):
        return f"Ticket {self.code} ({self.seat})"
