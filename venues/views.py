from django.db.models import ProtectedError
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError

from accounts.permissions import IsOwnerOrganizerOrReadOnly

from .models import Venue
from .serializers import VenueSerializer


class VenueViewSet(viewsets.ModelViewSet):
    """Venues and their seat maps. Organizers create venues; owners edit them."""

    serializer_class = VenueSerializer
    permission_classes = [IsOwnerOrganizerOrReadOnly]
    filterset_fields = ["city"]
    search_fields = ["name", "city"]
    ordering_fields = ["name", "created_at"]

    def get_queryset(self):
        return Venue.objects.select_related("organizer").prefetch_related("sections__seats")

    def perform_create(self, serializer):
        serializer.save(organizer=self.request.user)

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError as err:
            raise ValidationError("This venue has events and cannot be deleted.") from err
