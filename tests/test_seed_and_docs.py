import pytest
from django.core.management import call_command
from django.urls import reverse

from accounts.models import User
from events.models import Event
from venues.models import Seat

pytestmark = pytest.mark.django_db


def test_seed_demo_creates_data_and_is_idempotent(api_client):
    call_command("seed_demo")
    call_command("seed_demo")  # running it again must not duplicate anything

    assert User.objects.filter(role="organizer").count() == 1
    assert User.objects.filter(role="attendee").count() == 2
    assert Seat.objects.count() == 2 * 5 + 4 * 10 + 3 * 8
    assert Event.objects.count() == 3

    # Only the two published events are public.
    assert api_client.get(reverse("event-list")).data["count"] == 2
    login = api_client.post(
        reverse("login"), {"username": "attendee", "password": "DemoPass123!"}, format="json"
    )
    assert login.status_code == 200


def test_openapi_schema_and_swagger_ui_are_served(api_client):
    schema = api_client.get(reverse("schema"))
    assert schema.status_code == 200
    assert b"/api/holds/{id}/checkout/" in schema.content

    assert api_client.get(reverse("swagger-ui")).status_code == 200
