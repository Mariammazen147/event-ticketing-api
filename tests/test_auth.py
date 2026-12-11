import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_register_login_and_me(api_client):
    payload = {
        "username": "nour",
        "email": "nour@example.com",
        "password": "Str0ng-pass!",
        "role": "organizer",
    }
    response = api_client.post(reverse("register"), payload, format="json")
    assert response.status_code == 201
    assert response.data["role"] == "organizer"
    assert "password" not in response.data

    tokens = api_client.post(
        reverse("login"), {"username": "nour", "password": "Str0ng-pass!"}, format="json"
    ).data
    assert {"access", "refresh"} <= tokens.keys()

    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    me = api_client.get(reverse("me"))
    assert me.status_code == 200
    assert me.data["username"] == "nour"


def test_refresh_returns_new_access_token(api_client, attendee):
    tokens = api_client.post(
        reverse("login"), {"username": attendee.username, "password": "Str0ng-pass!"}, format="json"
    ).data
    response = api_client.post(reverse("token-refresh"), {"refresh": tokens["refresh"]}, format="json")
    assert response.status_code == 200
    assert "access" in response.data


def test_register_rejects_weak_password(api_client):
    payload = {"username": "weak", "email": "weak@example.com", "password": "123"}
    response = api_client.post(reverse("register"), payload, format="json")
    assert response.status_code == 400
    assert "password" in response.data or "non_field_errors" in response.data


def test_register_rejects_duplicate_email(api_client, attendee):
    payload = {"username": "other", "email": attendee.email, "password": "Str0ng-pass!"}
    response = api_client.post(reverse("register"), payload, format="json")
    assert response.status_code == 400
    assert "email" in response.data


def test_register_defaults_to_attendee(api_client):
    payload = {"username": "sara", "email": "sara@example.com", "password": "Str0ng-pass!"}
    response = api_client.post(reverse("register"), payload, format="json")
    assert response.data["role"] == "attendee"


def test_me_requires_authentication(api_client):
    assert api_client.get(reverse("me")).status_code == 401


def test_login_with_wrong_password_fails(api_client, attendee):
    response = api_client.post(
        reverse("login"), {"username": attendee.username, "password": "nope"}, format="json"
    )
    assert response.status_code == 401
