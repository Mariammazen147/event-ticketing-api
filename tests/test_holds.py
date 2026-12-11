from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from bookings import services, tasks
from bookings.exceptions import SeatsUnavailable
from bookings.models import Hold

from .factories import SeatFactory, SectionFactory, UserFactory

pytestmark = pytest.mark.django_db


def hold_seats(client, event, seats):
    return client.post(
        reverse("hold-list"), {"event": event.id, "seat_ids": [s.id for s in seats]}, format="json"
    )


def test_attendee_holds_seats_for_ten_minutes(attendee_client, priced_event, seats):
    response = hold_seats(attendee_client, priced_event, seats[:2])

    assert response.status_code == 201, response.data
    assert response.data["status"] == "active"
    assert Decimal(response.data["total"]) == Decimal("200.00")
    assert [s["number"] for s in response.data["seats"]] == [1, 2]
    hold = Hold.objects.get(pk=response.data["id"])
    remaining = hold.expires_at - timezone.now()
    assert timedelta(minutes=9) < remaining <= timedelta(minutes=10)


def test_seat_held_by_someone_else_cannot_be_held(attendee_client, priced_event, seats):
    services.create_hold(UserFactory(), priced_event, [seats[0].id])

    response = hold_seats(attendee_client, priced_event, seats[:2])

    assert response.status_code == 409
    assert response.data["unavailable_seats"] == [seats[0].id]


def test_expired_hold_counts_as_free_before_cleanup_task_runs(priced_event, seats):
    old = services.create_hold(UserFactory(), priced_event, [seats[0].id])
    Hold.objects.filter(pk=old.pk).update(expires_at=timezone.now() - timedelta(seconds=1))

    new = services.create_hold(UserFactory(), priced_event, [seats[0].id])

    assert new.status == Hold.Status.ACTIVE
    old.refresh_from_db()
    assert old.status == Hold.Status.ACTIVE  # still not cleaned up...
    assert old.current_status == Hold.Status.EXPIRED  # ...but shown and treated as expired


def test_beat_task_marks_expired_holds(priced_event, seats):
    expired = services.create_hold(UserFactory(), priced_event, [seats[0].id])
    fresh = services.create_hold(UserFactory(), priced_event, [seats[1].id])
    Hold.objects.filter(pk=expired.pk).update(expires_at=timezone.now() - timedelta(minutes=1))

    assert tasks.release_expired_holds.delay().get() == 1

    expired.refresh_from_db()
    fresh.refresh_from_db()
    assert expired.status == Hold.Status.EXPIRED
    assert fresh.status == Hold.Status.ACTIVE


def test_release_hold_frees_the_seats(attendee_client, priced_event, seats):
    hold_id = hold_seats(attendee_client, priced_event, seats[:1]).data["id"]

    assert attendee_client.delete(reverse("hold-detail", args=[hold_id])).status_code == 204
    assert Hold.objects.get(pk=hold_id).status == Hold.Status.RELEASED
    assert services.create_hold(UserFactory(), priced_event, [seats[0].id])
    # Releasing twice is rejected.
    assert attendee_client.delete(reverse("hold-detail", args=[hold_id])).status_code == 409


def test_cannot_hold_seats_from_another_venue(attendee_client, priced_event):
    stranger_seat = SeatFactory()
    response = hold_seats(attendee_client, priced_event, [stranger_seat])
    assert response.status_code == 400


def test_cannot_hold_seats_in_unpriced_section(attendee_client, priced_event):
    free_section = SectionFactory(venue=priced_event.venue, name="Standing")
    seat = SeatFactory(section=free_section)
    response = hold_seats(attendee_client, priced_event, [seat])
    assert response.status_code == 400


def test_cannot_hold_more_than_the_limit(attendee_client, priced_event, seats, settings):
    settings.MAX_SEATS_PER_HOLD = 2
    assert hold_seats(attendee_client, priced_event, seats[:3]).status_code == 400


def test_cannot_hold_for_unpublished_or_past_event(priced_event, seats):
    priced_event.is_published = False
    with pytest.raises(Exception, match="not on sale"):
        services.create_hold(UserFactory(), priced_event, [seats[0].id])

    priced_event.is_published = True
    priced_event.starts_at = timezone.now() - timedelta(hours=1)
    with pytest.raises(Exception, match="not on sale"):
        services.create_hold(UserFactory(), priced_event, [seats[0].id])


def test_empty_seat_list_is_rejected(attendee_client, priced_event):
    assert hold_seats(attendee_client, priced_event, []).status_code == 400


def test_organizer_cannot_hold_seats(organizer_client, priced_event, seats):
    assert hold_seats(organizer_client, priced_event, seats[:1]).status_code == 403


def test_attendees_only_see_their_own_holds(attendee_client, priced_event, seats):
    hold_seats(attendee_client, priced_event, seats[:1])
    other = services.create_hold(UserFactory(), priced_event, [seats[1].id])

    listing = attendee_client.get(reverse("hold-list"))
    assert listing.data["count"] == 1
    assert attendee_client.get(reverse("hold-detail", args=[other.id])).status_code == 404


def test_seat_map_shows_live_status(api_client, priced_event, seats):
    SectionFactory(venue=priced_event.venue, name="Closed").seats.create(row="Z", number=1)
    services.create_hold(UserFactory(), priced_event, [seats[0].id])
    expired = services.create_hold(UserFactory(), priced_event, [seats[1].id])
    Hold.objects.filter(pk=expired.pk).update(expires_at=timezone.now() - timedelta(seconds=1))

    response = api_client.get(reverse("event-seats", args=[priced_event.id]))

    assert response.status_code == 200
    by_id = {seat["id"]: seat["status"] for seat in response.data}
    assert by_id[seats[0].id] == "held"
    assert by_id[seats[1].id] == "available"  # expired hold = free
    assert list(by_id.values()).count("not_for_sale") == 1


def test_create_hold_raises_seats_unavailable_with_ids(priced_event, seats):
    services.create_hold(UserFactory(), priced_event, [seats[2].id])
    with pytest.raises(SeatsUnavailable) as exc:
        services.create_hold(UserFactory(), priced_event, [seats[2].id, seats[3].id])
    assert exc.value.seat_ids == [seats[2].id]
