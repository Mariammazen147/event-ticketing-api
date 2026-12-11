import pytest
from django.db import IntegrityError
from django.urls import reverse

from venues.models import Seat

from .factories import EventFactory, SeatFactory, VenueFactory

pytestmark = pytest.mark.django_db

LAYOUT = [
    {"name": "VIP", "rows": 2, "seats_per_row": 5},
    {"name": "Balcony", "rows": 3, "seats_per_row": 4},
]


def test_organizer_creates_venue_with_seat_map(organizer_client, organizer):
    payload = {"name": "Opera Hall", "city": "Cairo", "layout": LAYOUT}
    response = organizer_client.post(reverse("venue-list"), payload, format="json")

    assert response.status_code == 201, response.data
    sections = {s["name"]: s for s in response.data["sections"]}
    assert sections["VIP"]["rows"] == ["A", "B"]
    assert sections["VIP"]["seat_count"] == 10
    assert sections["Balcony"]["seat_count"] == 12
    assert Seat.objects.filter(section__venue_id=response.data["id"]).count() == 22
    assert response.data["organizer"] == organizer.username


def test_attendee_cannot_create_venue(attendee_client):
    payload = {"name": "Nope", "city": "Cairo", "layout": LAYOUT}
    assert attendee_client.post(reverse("venue-list"), payload, format="json").status_code == 403


def test_venue_layout_rejects_duplicate_section_names(organizer_client):
    layout = [{"name": "VIP", "rows": 1, "seats_per_row": 1}] * 2
    payload = {"name": "Dup", "city": "Cairo", "layout": layout}
    response = organizer_client.post(reverse("venue-list"), payload, format="json")
    assert response.status_code == 400
    assert "layout" in response.data


def test_anyone_can_list_venues(api_client):
    VenueFactory.create_batch(2)
    response = api_client.get(reverse("venue-list"))
    assert response.status_code == 200
    assert response.data["count"] == 2


def test_only_owner_can_update_venue(organizer_client, organizer):
    mine = VenueFactory(organizer=organizer)
    theirs = VenueFactory()

    ok = organizer_client.patch(reverse("venue-detail", args=[mine.id]), {"name": "New"}, format="json")
    denied = organizer_client.patch(reverse("venue-detail", args=[theirs.id]), {"name": "X"}, format="json")

    assert ok.status_code == 200 and ok.data["name"] == "New"
    assert denied.status_code == 403


def test_seat_position_is_unique():
    seat = SeatFactory(row="A", number=1)
    with pytest.raises(IntegrityError):
        Seat.objects.create(section=seat.section, row="A", number=1)


def test_owner_can_delete_unused_venue_but_not_one_with_events(organizer_client, organizer):
    unused = VenueFactory(organizer=organizer)
    busy = VenueFactory(organizer=organizer)
    EventFactory(venue=busy)

    assert organizer_client.delete(reverse("venue-detail", args=[unused.id])).status_code == 204
    response = organizer_client.delete(reverse("venue-detail", args=[busy.id]))
    assert response.status_code == 400
    assert "events" in response.data[0]
