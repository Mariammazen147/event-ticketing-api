from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from config.celery import app as celery_app
from venues.models import Seat

from .factories import EventPriceFactory, OrganizerFactory, SeatFactory, UserFactory


@pytest.fixture(autouse=True)
def _fast_and_eager(settings):
    # Cheap password hashing keeps the suite fast; tasks run inline.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def organizer(db):
    return OrganizerFactory()


@pytest.fixture
def attendee(db):
    return UserFactory()


@pytest.fixture
def organizer_client(organizer):
    client = APIClient()
    client.force_authenticate(organizer)
    return client


@pytest.fixture
def attendee_client(attendee):
    client = APIClient()
    client.force_authenticate(attendee)
    return client


@pytest.fixture
def priced_event(db):
    """A published event with one priced section of 5 seats (A-1 .. A-5)."""
    price = EventPriceFactory(price=Decimal("100.00"))
    for number in range(1, 6):
        SeatFactory(section=price.section, row="A", number=number)
    return price.event


@pytest.fixture
def seats(priced_event):
    return list(Seat.objects.filter(section__venue=priced_event.venue).order_by("number"))
