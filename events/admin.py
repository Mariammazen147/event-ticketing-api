from django.contrib import admin

from .models import Event, EventPrice


class EventPriceInline(admin.TabularInline):
    model = EventPrice
    extra = 0


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "venue", "organizer", "starts_at", "is_published")
    list_filter = ("is_published", "category")
    search_fields = ("title",)
    inlines = [EventPriceInline]
