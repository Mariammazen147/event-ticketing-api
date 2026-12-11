import io

import qrcode
from django.db.models import Q
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import IsAttendee, IsOrganizer

from . import services
from .models import Hold, Order, Ticket
from .serializers import (
    CheckInSerializer,
    CheckoutSerializer,
    HoldSerializer,
    OrderSerializer,
    TicketSerializer,
)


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
        if getattr(self, "swagger_fake_view", False):  # schema generation, no user
            return Hold.objects.none()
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

    @extend_schema(request=CheckoutSerializer, responses={201: OrderSerializer})
    @action(detail=True, methods=["post"])
    def checkout(self, request, pk=None):
        """Pay for the held seats (simulated) and receive tickets."""
        serializer = CheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = services.checkout(self.get_object(), serializer.validated_data["payment_token"])
        order = Order.objects.prefetch_related("tickets__seat__section").get(pk=order.pk)
        data = OrderSerializer(order, context=self.get_serializer_context()).data
        return Response(data, status=status.HTTP_201_CREATED)


class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    """The logged-in user's orders."""

    serializer_class = OrderSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # schema generation, no user
            return Order.objects.none()
        return (
            Order.objects.filter(user=self.request.user)
            .select_related("event")
            .prefetch_related("tickets__seat__section", "tickets__event")
        )


class TicketViewSet(viewsets.ReadOnlyModelViewSet):
    """Tickets the user bought, plus (for organizers) tickets to their events."""

    serializer_class = TicketSerializer
    lookup_field = "code"
    filterset_fields = ["event"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # schema generation, no user
            return Ticket.objects.none()
        user = self.request.user
        return (
            Ticket.objects.filter(Q(order__user=user) | Q(event__organizer=user))
            .select_related("event", "seat__section")
        )

    @extend_schema(responses={(200, "image/png"): OpenApiResponse(OpenApiTypes.BINARY)})
    @action(detail=True, methods=["get"])
    def qr(self, request, code=None):
        """PNG QR code that encodes the ticket code, for scanning at the door."""
        ticket = self.get_object()
        buffer = io.BytesIO()
        qrcode.make(ticket.code).save(buffer, format="PNG")
        return HttpResponse(buffer.getvalue(), content_type="image/png")

    @extend_schema(request=CheckInSerializer, responses={200: TicketSerializer})
    @action(detail=False, methods=["post"], url_path="check-in", permission_classes=[IsOrganizer])
    def check_in(self, request):
        """Organizer scans a ticket at the door. A second scan of the same code is rejected."""
        serializer = CheckInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ticket = services.check_in(serializer.validated_data["code"], request.user)
        return Response(self.get_serializer(ticket).data)
