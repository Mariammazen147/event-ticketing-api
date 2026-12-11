from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from bookings import services
from events.models import EventPrice

from .factories import EventFactory, EventPriceFactory, SeatFactory, SectionFactory, VenueFactory

pytestmark = pytest.mark.django_db


def future(days=10):
    return (timezone.now() + timedelta(days=days)).isoformat()


@pytest.fixture
def venue(organizer):
    venue = VenueFactory(organizer=organizer)
    SectionFactory(venue=venue, name="VIP")
    SectionFactory(venue=venue, name="Balcony")
    return venue


def event_payload(venue, **overrides):
    vip, balcony = venue.sections.all()
    payload = {
        "title": "Jazz Night",
        "category": "concert",
        "venue": venue.id,
        "starts_at": future(),
        "is_published": True,
        "prices": [
            {"section": vip.id, "price": "500.00"},
            {"section": balcony.id, "price": "150.00"},
        ],
    }
    payload.update(overrides)
    return payload


def test_organizer_creates_event_with_section_prices(organizer_client, venue):
    response = organizer_client.post(reverse("event-list"), event_payload(venue), format="json")

    assert response.status_code == 201, response.data
    assert {p["section_name"] for p in response.data["prices"]} == {"VIP", "Balcony"}
    assert EventPrice.objects.filter(event_id=response.data["id"]).count() == 2


def test_attendee_cannot_create_event(attendee_client, venue):
    response = attendee_client.post(reverse("event-list"), event_payload(venue), format="json")
    assert response.status_code == 403


def test_event_must_start_in_the_future(organizer_client, venue):
    payload = event_payload(venue, starts_at=(timezone.now() - timedelta(hours=1)).isoformat())
    response = organizer_client.post(reverse("event-list"), payload, format="json")
    assert response.status_code == 400
    assert "starts_at" in response.data


def test_event_end_must_be_after_start(organizer_client, venue):
    payload = event_payload(venue, starts_at=future(10), ends_at=future(9))
    response = organizer_client.post(reverse("event-list"), payload, format="json")
    assert response.status_code == 400
    assert "ends_at" in response.data


def test_price_section_must_belong_to_event_venue(organizer_client, venue):
    other_section = SectionFactory()
    payload = event_payload(venue, prices=[{"section": other_section.id, "price": "10.00"}])
    response = organizer_client.post(reverse("event-list"), payload, format="json")
    assert response.status_code == 400
    assert "prices" in response.data


def test_event_needs_at_least_one_price(organizer_client, venue):
    response = organizer_client.post(reverse("event-list"), event_payload(venue, prices=[]), format="json")
    assert response.status_code == 400


def test_organizer_cannot_edit_someone_elses_event(organizer_client):
    other_event = EventFactory()
    url = reverse("event-detail", args=[other_event.id])
    assert organizer_client.patch(url, {"title": "Hijacked"}, format="json").status_code == 403
    assert organizer_client.delete(url).status_code == 403


def test_organizer_updates_own_event_and_prices(organizer_client, organizer):
    price = EventPriceFactory(event__venue__organizer=organizer)
    url = reverse("event-detail", args=[price.event.id])
    payload = {"title": "Renamed", "prices": [{"section": price.section.id, "price": "75.50"}]}

    response = organizer_client.patch(url, payload, format="json")

    assert response.status_code == 200, response.data
    assert response.data["title"] == "Renamed"
    price.refresh_from_db()
    assert price.price == Decimal("75.50")


def test_drafts_are_only_visible_to_their_organizer(api_client, organizer_client, organizer):
    EventFactory(is_published=True)
    EventFactory(venue__organizer=organizer, is_published=False)

    assert api_client.get(reverse("event-list")).data["count"] == 1
    assert organizer_client.get(reverse("event-list")).data["count"] == 2


def test_event_filters_search_and_pagination(api_client):
    EventFactory(title="Cairo Jazz", category="concert", venue__city="Cairo")
    EventFactory(title="Alex Derby", category="sports", venue__city="Alexandria")
    late = EventFactory(title="New Year Gala", starts_at=timezone.now() + timedelta(days=300))
    EventPriceFactory(event=late, price=Decimal("50.00"))
    url = reverse("event-list")

    assert api_client.get(url, {"category": "sports"}).data["results"][0]["title"] == "Alex Derby"
    assert api_client.get(url, {"city": "cairo"}).data["count"] == 2
    assert api_client.get(url, {"search": "jazz"}).data["count"] == 1
    after = (timezone.now() + timedelta(days=100)).isoformat()
    assert api_client.get(url, {"starts_after": after}).data["count"] == 1
    assert api_client.get(url, {"max_price": "60"}).data["count"] == 1

    page = api_client.get(url, {"page_size": 2})
    assert page.data["count"] == 3 and len(page.data["results"]) == 2 and page.data["next"]


def test_events_ordered_by_start_time_by_default(api_client):
    later = EventFactory(starts_at=timezone.now() + timedelta(days=60))
    sooner = EventFactory(starts_at=timezone.now() + timedelta(days=5))
    ids = [e["id"] for e in api_client.get(reverse("event-list")).data["results"]]
    assert ids == [sooner.id, later.id]


def test_venue_cannot_be_changed_after_creation(organizer_client, organizer):
    event = EventFactory(venue__organizer=organizer)
    other_venue = VenueFactory(organizer=organizer)
    url = reverse("event-detail", args=[event.id])
    organizer_client.patch(url, {"venue": other_venue.id}, format="json")
    event.refresh_from_db()
    assert event.venue_id != other_venue.id


def test_event_with_sold_tickets_cannot_be_deleted(organizer_client, organizer, attendee):
    price = EventPriceFactory(event__venue__organizer=organizer)
    seat = SeatFactory(section=price.section)
    empty_event = EventFactory(venue=price.event.venue)
    services.checkout(services.create_hold(attendee, price.event, [seat.id]), "tok_visa")

    assert organizer_client.delete(reverse("event-detail", args=[empty_event.id])).status_code == 204
    response = organizer_client.delete(reverse("event-detail", args=[price.event.id]))
    assert response.status_code == 400
    assert "unpublish" in response.data[0]
