from django.db.models import Min, ProtectedError, Q
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.permissions import IsOwnerOrganizerOrReadOnly
from bookings import services as booking_services
from bookings.serializers import SeatStatusSerializer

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
        except ProtectedError as err:
            raise ValidationError("Tickets were sold for this event; unpublish it instead.") from err

    @extend_schema(responses=SeatStatusSerializer(many=True))
    @action(detail=True, methods=["get"], pagination_class=None, filter_backends=[])
    def seats(self, request, pk=None):
        """Seat map for this event: every seat with its price and live status."""
        event = self.get_object()
        return Response(SeatStatusSerializer(booking_services.seat_map(event), many=True).data)
