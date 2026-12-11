from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from events.models import Event, EventPrice
from venues.models import Venue

User = get_user_model()

DEMO_PASSWORD = "DemoPass123!"
DEMO_USERS = [
    ("organizer", User.Role.ORGANIZER, "Nour", "Organizer"),
    ("attendee", User.Role.ATTENDEE, "Omar", "Attendee"),
    ("attendee2", User.Role.ATTENDEE, "Laila", "Attendee"),
]
LAYOUT = [("VIP", 2, 5), ("Orchestra", 4, 10), ("Balcony", 3, 8)]  # name, rows, seats per row
EVENTS = [
    # title, category, days from now, published, {section: price}
    ("Cairo Jazz Night", "concert", 30, True, {"VIP": "1500", "Orchestra": "800", "Balcony": "350"}),
    ("Tech Talks Cairo", "conference", 45, True, {"Orchestra": "200", "Balcony": "100"}),
    ("New Year Gala (draft)", "concert", 60, False, {"VIP": "3000", "Orchestra": "1200"}),
]


class Command(BaseCommand):
    help = "Create demo users, a venue with a seat map and a few events. Safe to run twice."

    @transaction.atomic
    def handle(self, *args, **options):
        users = {}
        for username, role, first_name, last_name in DEMO_USERS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "email": f"{username}@example.com",
                    "role": role,
                    "first_name": first_name,
                    "last_name": last_name,
                },
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
            users[username] = user
        organizer = users["organizer"]

        venue, created = Venue.objects.get_or_create(
            name="Cairo Demo Arena",
            defaults={"organizer": organizer, "city": "Cairo", "address": "1 Nile Corniche"},
        )
        if created:
            for name, rows, seats_per_row in LAYOUT:
                venue.add_section(name, rows, seats_per_row)
        sections = {section.name: section for section in venue.sections.all()}

        for title, category, days, published, prices in EVENTS:
            event, created = Event.objects.get_or_create(
                title=title,
                organizer=organizer,
                defaults={
                    "venue": venue,
                    "category": category,
                    "description": f"Demo event: {title}.",
                    "starts_at": timezone.now() + timedelta(days=days),
                    "is_published": published,
                },
            )
            if created:
                EventPrice.objects.bulk_create(
                    EventPrice(event=event, section=sections[name], price=Decimal(price))
                    for name, price in prices.items()
                )

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write(f"Users (password '{DEMO_PASSWORD}'): " + ", ".join(users))
        self.stdout.write(f"Venue: {venue} with {sum(r * s for _, r, s in LAYOUT)} seats")
        self.stdout.write("Events: " + ", ".join(title for title, *_ in EVENTS))
