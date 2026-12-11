"""Booking rules: holding seats, releasing holds, checkout and check-in.

Every write that can change whether a seat is free runs inside
transaction.atomic() and first locks the Seat rows involved with
select_for_update(). A second request for the same seat therefore waits
until the first one commits, then sees the seat as taken. This is what
stops two people from holding or buying the same seat.
"""

from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from venues.models import Seat

from . import payments
from .exceptions import AlreadyCheckedIn, HoldNotActive, SeatsUnavailable
from .models import Hold, Order, Ticket
from .tasks import send_order_confirmation


def held_seat_ids(event):
    """IDs of seats reserved by an unexpired hold for this event."""
    seats = Seat.objects.filter(holds__in=Hold.objects.active().filter(event=event))
    return set(seats.values_list("id", flat=True))


def sold_seat_ids(event):
    return set(Ticket.objects.filter(event=event).values_list("seat_id", flat=True))


def taken_seat_ids(event, seat_ids=None):
    """IDs of seats that are held or sold for this event."""
    taken = held_seat_ids(event) | sold_seat_ids(event)
    return taken if seat_ids is None else taken & set(seat_ids)


def seat_map(event):
    """Every seat at the event's venue with its price and current status."""
    prices = {p.section_id: p.price for p in event.prices.all()}
    held = held_seat_ids(event)
    sold = sold_seat_ids(event)
    seats = Seat.objects.filter(section__venue_id=event.venue_id).select_related("section")

    def status_of(seat):
        if seat.section_id not in prices:
            return "not_for_sale"
        if seat.id in sold:
            return "sold"
        if seat.id in held:
            return "held"
        return "available"

    return [
        {
            "id": seat.id,
            "section": seat.section_id,
            "section_name": seat.section.name,
            "row": seat.row,
            "number": seat.number,
            "price": prices.get(seat.section_id),
            "status": status_of(seat),
        }
        for seat in seats
    ]


def create_hold(user, event, seat_ids):
    seat_ids = set(seat_ids)
    if not seat_ids:
        raise ValidationError({"seats": "Choose at least one seat."})
    if len(seat_ids) > settings.MAX_SEATS_PER_HOLD:
        raise ValidationError({"seats": f"You can hold at most {settings.MAX_SEATS_PER_HOLD} seats."})
    if not event.is_published or event.starts_at <= timezone.now():
        raise ValidationError({"event": "Tickets for this event are not on sale."})

    with transaction.atomic():
        # Lock the seat rows (ordered by id so concurrent requests lock in the
        # same order and cannot deadlock). of=("self",) locks only seats, not
        # the joined section/venue rows.
        seats = list(
            Seat.objects.select_for_update(of=("self",))
            .filter(id__in=seat_ids, section__venue_id=event.venue_id)
            .order_by("id")
        )
        if len(seats) != len(seat_ids):
            raise ValidationError({"seats": "Some seats do not exist at this event's venue."})

        priced_sections = set(event.prices.values_list("section_id", flat=True))
        if any(seat.section_id not in priced_sections for seat in seats):
            raise ValidationError({"seats": "Some seats are not for sale for this event."})

        taken = taken_seat_ids(event, seat_ids)
        if taken:
            raise SeatsUnavailable(taken)

        hold = Hold.objects.create(
            user=user,
            event=event,
            expires_at=timezone.now() + timedelta(minutes=settings.SEAT_HOLD_MINUTES),
        )
        hold.seats.set(seats)
    return hold


def checkout(hold, payment_token):
    """Pay for an active hold and turn it into an Order with one Ticket per seat."""
    try:
        with transaction.atomic():
            hold = Hold.objects.select_for_update().get(pk=hold.pk)
            # Lock the seats too, in the same order create_hold() uses.
            list(Seat.objects.select_for_update(of=("self",)).filter(holds=hold).order_by("id"))

            # Check expiry *after* taking the locks. If the hold expired while we
            # waited, someone else may already have held these seats.
            if hold.status != Hold.Status.ACTIVE or hold.is_expired:
                raise HoldNotActive("This hold has expired or was already used. Hold the seats again.")

            seats = hold.priced_seats()
            total = sum(seat.price for seat in seats)
            payment_reference = payments.charge(total, payment_token)

            order = Order.objects.create(
                user=hold.user,
                event=hold.event,
                hold=hold,
                total=total,
                payment_reference=payment_reference,
            )
            Ticket.objects.bulk_create(
                Ticket(order=order, event=hold.event, seat=seat, price=seat.price) for seat in seats
            )
            hold.status = Hold.Status.CONVERTED
            hold.save(update_fields=["status"])

            # Only queue the email once the order is really saved.
            transaction.on_commit(lambda: send_order_confirmation.delay(order.id))
    except IntegrityError as err:
        # The unique (event, seat) constraint on Ticket fired: the seat was sold.
        raise SeatsUnavailable([seat.id for seat in hold.seats.all()]) from err
    return order


def release_hold(hold):
    with transaction.atomic():
        hold = Hold.objects.select_for_update().get(pk=hold.pk)
        if hold.status != Hold.Status.ACTIVE:
            raise HoldNotActive()
        hold.status = Hold.Status.RELEASED
        hold.save(update_fields=["status"])
    return hold


def release_expired_holds():
    """Mark every hold past its expires_at as EXPIRED. Returns how many."""
    return Hold.objects.filter(
        status=Hold.Status.ACTIVE, expires_at__lte=timezone.now()
    ).update(status=Hold.Status.EXPIRED)


def check_in(code, organizer):
    """Validate a scanned ticket code at the door. Each ticket works only once."""
    with transaction.atomic():
        # Lock the ticket row so two scanners at two doors cannot both accept it.
        ticket = (
            Ticket.objects.select_for_update(of=("self",))
            .select_related("event", "seat__section")
            .filter(code=code.strip().upper())
            .first()
        )
        if ticket is None:
            raise NotFound("Unknown ticket code.")
        if ticket.event.organizer_id != organizer.id:
            raise PermissionDenied("This ticket is for an event you do not organize.")
        if ticket.checked_in_at is not None:
            raise AlreadyCheckedIn(ticket.checked_in_at)

        ticket.checked_in_at = timezone.now()
        ticket.checked_in_by = organizer
        ticket.save(update_fields=["checked_in_at", "checked_in_by"])
    return ticket
