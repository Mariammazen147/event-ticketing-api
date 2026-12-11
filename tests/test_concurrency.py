"""Race-condition tests: many threads hit the same seat or ticket at once.

These need a real database with row locks, so they run on PostgreSQL only
(set DATABASE_URL; CI does). SQLite locks the whole database on write, and
the unique (event, seat) constraint test in test_checkout.py covers it there.
"""

import threading
import time

import pytest
from django.conf import settings
from django.db import connections
from django.utils import timezone

from bookings import services
from bookings.exceptions import AlreadyCheckedIn, HoldNotActive, SeatsUnavailable
from bookings.models import Order, Ticket

from .factories import UserFactory

pytestmark = [
    pytest.mark.skipif(
        "postgresql" not in settings.DATABASES["default"]["ENGINE"],
        reason="needs PostgreSQL row locks (set DATABASE_URL)",
    ),
    pytest.mark.django_db(transaction=True),
]


def run_at_the_same_time(func, args_list):
    """Start one thread per args tuple, release them together, collect outcomes."""
    barrier = threading.Barrier(len(args_list))
    outcomes = []

    def worker(*args):
        try:
            barrier.wait()
            func(*args)
            outcomes.append("ok")
        except Exception as exc:  # noqa: BLE001 - we record the type for the assertions
            outcomes.append(type(exc))
        finally:
            connections.close_all()  # each thread opened its own DB connection

    threads = [threading.Thread(target=worker, args=args) for args in args_list]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return outcomes


@pytest.fixture
def slow_availability_check(monkeypatch):
    """Widen the gap between "is the seat free?" and "create the hold".

    Without row locks every thread would pass the check during this pause and
    all of them would hold the seat, so the tests below would fail.
    """
    original = services.taken_seat_ids

    def slow(*args, **kwargs):
        result = original(*args, **kwargs)
        time.sleep(0.2)
        return result

    monkeypatch.setattr(services, "taken_seat_ids", slow)


def test_concurrent_holds_on_one_seat_only_one_wins(priced_event, seats, slow_availability_check):
    users = UserFactory.create_batch(5)

    outcomes = run_at_the_same_time(
        services.create_hold, [(user, priced_event, [seats[0].id]) for user in users]
    )

    assert outcomes.count("ok") == 1
    assert outcomes.count(SeatsUnavailable) == 4


def test_overlapping_holds_never_share_a_seat(priced_event, seats, slow_availability_check):
    # Each user wants two adjacent seats; neighbours overlap by one seat.
    requests = [(UserFactory(), priced_event, [seats[i].id, seats[i + 1].id]) for i in range(4)]

    run_at_the_same_time(services.create_hold, requests)

    held = [seat.id for hold in priced_event.holds.all() for seat in hold.seats.all()]
    assert held and len(held) == len(set(held))


def test_double_clicked_checkout_creates_one_order(attendee, priced_event, seats):
    hold = services.create_hold(attendee, priced_event, [seats[0].id, seats[1].id])

    outcomes = run_at_the_same_time(services.checkout, [(hold, "tok_visa")] * 3)

    assert outcomes.count("ok") == 1
    assert outcomes.count(HoldNotActive) == 2
    assert Order.objects.count() == 1
    assert Ticket.objects.count() == 2


def test_two_doors_scanning_one_ticket_admit_once(attendee, priced_event, seats, monkeypatch):
    hold = services.create_hold(attendee, priced_event, [seats[0].id])
    ticket = services.checkout(hold, "tok_visa").tickets.get()
    organizer = priced_event.organizer

    # Pause between "not checked in yet?" and saving the check-in time,
    # so without the row lock every scanner would let the ticket in.
    class SlowClock:
        @staticmethod
        def now():
            time.sleep(0.2)
            return timezone.now()

    monkeypatch.setattr(services, "timezone", SlowClock)

    outcomes = run_at_the_same_time(services.check_in, [(ticket.code, organizer)] * 3)

    assert outcomes.count("ok") == 1
    assert outcomes.count(AlreadyCheckedIn) == 2
