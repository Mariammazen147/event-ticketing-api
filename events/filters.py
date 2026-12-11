import django_filters

from .models import Event


class EventFilter(django_filters.FilterSet):
    city = django_filters.CharFilter(field_name="venue__city", lookup_expr="iexact")
    starts_after = django_filters.IsoDateTimeFilter(field_name="starts_at", lookup_expr="gte")
    starts_before = django_filters.IsoDateTimeFilter(field_name="starts_at", lookup_expr="lte")
    max_price = django_filters.NumberFilter(
        field_name="min_price", lookup_expr="lte", label="Has tickets at or below this price"
    )

    class Meta:
        model = Event
        fields = ["category", "venue", "organizer", "is_published"]
