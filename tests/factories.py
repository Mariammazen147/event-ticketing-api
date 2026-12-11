import factory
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
