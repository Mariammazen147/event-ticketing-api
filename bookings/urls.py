from rest_framework.routers import DefaultRouter

from .views import HoldViewSet

router = DefaultRouter()
router.register("holds", HoldViewSet, basename="hold")

urlpatterns = router.urls
