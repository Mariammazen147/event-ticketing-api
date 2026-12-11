import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from bookings import services

from .factories import OrganizerFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def ticket(attendee, priced_event, seats):
    hold = services.create_hold(attendee, priced_event, [seats[0].id])
    return services.checkout(hold, "tok_visa").tickets.get()


@pytest.fixture
def door_client(ticket):
    """API client logged in as the organizer of the ticket's event."""
    client = APIClient()
    client.force_authenticate(ticket.event.organizer)
    return client


def scan(client, code):
    return client.post(reverse("ticket-check-in"), {"code": code}, format="json")


def test_first_scan_checks_in_second_scan_is_rejected(door_client, ticket):
    first = scan(door_client, ticket.code)
    assert first.status_code == 200
    assert first.data["checked_in_at"] is not None

    second = scan(door_client, ticket.code)
    assert second.status_code == 409
    assert "already checked in" in second.data["detail"]

    ticket.refresh_from_db()
    assert ticket.checked_in_by == ticket.event.organizer


def test_scan_ignores_case_and_whitespace(door_client, ticket):
    assert scan(door_client, f"  {ticket.code.lower()} ").status_code == 200


def test_unknown_code_is_404(door_client):
    assert scan(door_client, "NOT-A-REAL-CODE").status_code == 404


def test_other_organizer_cannot_check_in(ticket):
    client = APIClient()
    client.force_authenticate(OrganizerFactory())
    assert scan(client, ticket.code).status_code == 403
    ticket.refresh_from_db()
    assert ticket.checked_in_at is None


def test_attendee_cannot_check_in_their_own_ticket(attendee_client, ticket):
    assert scan(attendee_client, ticket.code).status_code == 403


def test_check_in_requires_authentication(api_client, ticket):
    assert scan(api_client, ticket.code).status_code == 401
