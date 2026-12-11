from datetime import timedelta
from decimal import Decimal

import pytest
from django.core import mail
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from bookings import services
from bookings.exceptions import SeatsUnavailable
from bookings.models import Hold, Order, Ticket

from .factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def hold(attendee, priced_event, seats):
    return services.create_hold(attendee, priced_event, [seats[0].id, seats[1].id])


def checkout(client, hold, token="tok_visa"):
    return client.post(reverse("hold-checkout", args=[hold.id]), {"payment_token": token}, format="json")


def test_checkout_creates_order_and_tickets(
    attendee_client, attendee, hold, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        response = checkout(attendee_client, hold)

    assert response.status_code == 201, response.data
    assert Decimal(response.data["total"]) == Decimal("200.00")
    assert response.data["payment_reference"].startswith("pay_")
    assert len(response.data["tickets"]) == 2
    assert all(len(t["code"]) == 16 for t in response.data["tickets"])

    hold.refresh_from_db()
    assert hold.status == Hold.Status.CONVERTED
    assert Order.objects.get().user == attendee

    # Confirmation email was queued after commit and lists the ticket codes.
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [attendee.email]
    for ticket in response.data["tickets"]:
        assert ticket["code"] in mail.outbox[0].body


def test_sold_seats_show_as_sold_and_cannot_be_held(attendee_client, hold, priced_event, seats):
    checkout(attendee_client, hold)

    seat_map = attendee_client.get(reverse("event-seats", args=[priced_event.id])).data
    statuses = {s["id"]: s["status"] for s in seat_map}
    assert statuses[seats[0].id] == "sold"

    with pytest.raises(SeatsUnavailable):
        services.create_hold(UserFactory(), priced_event, [seats[0].id])


def test_declined_payment_keeps_the_hold(attendee_client, hold):
    response = checkout(attendee_client, hold, token="tok_declined")

    assert response.status_code == 402
    hold.refresh_from_db()
    assert hold.status == Hold.Status.ACTIVE
    assert not Order.objects.exists()
    # The user can retry with another card.
    assert checkout(attendee_client, hold).status_code == 201


def test_expired_hold_cannot_be_checked_out(attendee_client, hold):
    Hold.objects.filter(pk=hold.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    response = checkout(attendee_client, hold)
    assert response.status_code == 409
    assert not Ticket.objects.exists()


def test_hold_cannot_be_checked_out_twice(attendee_client, hold):
    assert checkout(attendee_client, hold).status_code == 201
    assert checkout(attendee_client, hold).status_code == 409
    assert Ticket.objects.count() == 2


def test_cannot_checkout_someone_elses_hold(api_client, hold):
    api_client.force_authenticate(UserFactory())
    assert checkout(api_client, hold).status_code == 404


def test_database_refuses_two_tickets_for_the_same_seat(attendee_client, hold, seats):
    checkout(attendee_client, hold)
    ticket = Ticket.objects.first()
    with pytest.raises(IntegrityError):
        Ticket.objects.create(order=ticket.order, event=ticket.event, seat=ticket.seat, price=1)


def test_unique_constraint_is_turned_into_409(attendee, hold, seats):
    # Simulate a seat that got sold behind the hold's back (e.g. via the admin).
    other_hold = Hold.objects.create(
        user=UserFactory(), event=hold.event, expires_at=timezone.now(), status=Hold.Status.CONVERTED
    )
    order = Order.objects.create(
        user=other_hold.user, event=hold.event, hold=other_hold, total=1, payment_reference="x"
    )
    Ticket.objects.create(order=order, event=hold.event, seat=seats[0], price=1)

    with pytest.raises(SeatsUnavailable):
        services.checkout(hold, "tok_visa")
    assert Ticket.objects.count() == 1


def test_orders_and_tickets_are_private(attendee_client, hold):
    checkout(attendee_client, hold)
    stranger = UserFactory()
    other_client = APIClient()
    other_client.force_authenticate(stranger)

    assert attendee_client.get(reverse("order-list")).data["count"] == 1
    assert other_client.get(reverse("order-list")).data["count"] == 0
    code = Ticket.objects.first().code
    assert attendee_client.get(reverse("ticket-detail", args=[code])).status_code == 200
    assert other_client.get(reverse("ticket-detail", args=[code])).status_code == 404


def test_organizer_sees_tickets_for_their_event(api_client, attendee_client, hold):
    checkout(attendee_client, hold)
    api_client.force_authenticate(hold.event.organizer)
    assert api_client.get(reverse("ticket-list")).data["count"] == 2


def test_ticket_qr_code_is_a_png(attendee_client, hold):
    checkout(attendee_client, hold)
    ticket = attendee_client.get(reverse("ticket-list")).data["results"][0]

    response = attendee_client.get(ticket["qr_url"])

    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")
