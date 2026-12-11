from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.response import Response

from accounts.permissions import IsAttendee

from . import services
from .models import Hold
from .serializers import HoldSerializer


class HoldViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Hold seats for a few minutes, then check out or release them."""

    serializer_class = HoldSerializer
    permission_classes = [IsAttendee]
    filterset_fields = ["event", "status"]

    def get_queryset(self):
        return (
            Hold.objects.filter(user=self.request.user)
            .select_related("event")
            .prefetch_related("seats__section", "event__prices")
        )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        hold = services.create_hold(
            user=request.user,
            event=serializer.validated_data["event"],
            seat_ids=serializer.validated_data["seat_ids"],
        )
        return Response(self.get_serializer(hold).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses={204: None})
    def destroy(self, request, *args, **kwargs):
        services.release_hold(self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)
