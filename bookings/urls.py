from rest_framework.routers import DefaultRouter

from .views import HoldViewSet, OrderViewSet, TicketViewSet

router = DefaultRouter()
router.register("holds", HoldViewSet, basename="hold")
router.register("orders", OrderViewSet, basename="order")
router.register("tickets", TicketViewSet, basename="ticket")

urlpatterns = router.urls
