from django.db.models import Min, ProtectedError, Q
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError

from accounts.permissions import IsOwnerOrganizerOrReadOnly

from .filters import EventFilter
from .models import Event
from .serializers import EventSerializer


class EventViewSet(viewsets.ModelViewSet):
    """Browse published events; organizers manage only their own events."""

    serializer_class = EventSerializer
    permission_classes = [IsOwnerOrganizerOrReadOnly]
    filterset_class = EventFilter
    search_fields = ["title", "description", "venue__name", "venue__city"]
    ordering_fields = ["starts_at", "title", "created_at", "min_price"]
    ordering = ["starts_at"]

    def get_queryset(self):
        user = self.request.user
        visible = Q(is_published=True)
        if user.is_authenticated:
            visible |= Q(organizer=user)  # organizers also see their own drafts
        return (
            Event.objects.filter(visible)
            .select_related("organizer", "venue")
            .prefetch_related("prices__section")
            .annotate(min_price=Min("prices__price"))
        )

    def perform_create(self, serializer):
        serializer.save(organizer=self.request.user)

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError("Tickets were sold for this event; unpublish it instead.")
