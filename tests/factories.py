from datetime import timedelta
from decimal import Decimal

import factory
from django.utils import timezone
from django.contrib.auth import get_user_model

User = get_user_model()


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    username = factory.Sequence(lambda n: f"user{n}")
    email = factory.LazyAttribute(lambda u: f"{u.username}@example.com")
    role = User.Role.ATTENDEE
    password = factory.PostGenerationMethodCall("set_password", "Str0ng-pass!")

    @factory.post_generation
    def save_password(obj, create, extracted, **kwargs):
        if create:
            obj.save()


class OrganizerFactory(UserFactory):
    role = User.Role.ORGANIZER


class VenueFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = "venues.Venue"

    organizer = factory.SubFactory(OrganizerFactory)
    name = factory.Sequence(lambda n: f"Hall {n}")
    city = "Cairo"


class SectionFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = "venues.Section"

    venue = factory.SubFactory(VenueFactory)
    name = factory.Sequence(lambda n: f"Section {n}")


class SeatFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = "venues.Seat"

    section = factory.SubFactory(SectionFactory)
    row = "A"
    number = factory.Sequence(lambda n: n + 1)


class EventFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = "events.Event"

    venue = factory.SubFactory(VenueFactory)
    organizer = factory.SelfAttribute("venue.organizer")
    title = factory.Sequence(lambda n: f"Event {n}")
    category = "concert"
    starts_at = factory.LazyFunction(lambda: timezone.now() + timedelta(days=30))
    is_published = True


class EventPriceFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = "events.EventPrice"

    event = factory.SubFactory(EventFactory)
    section = factory.SubFactory(SectionFactory, venue=factory.SelfAttribute("..event.venue"))
    price = Decimal("100.00")
