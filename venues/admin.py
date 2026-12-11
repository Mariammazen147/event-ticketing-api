from django.contrib import admin

from .models import Seat, Section, Venue


class SectionInline(admin.TabularInline):
    model = Section
    extra = 0


@admin.register(Venue)
class VenueAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "organizer")
    search_fields = ("name", "city")
    inlines = [SectionInline]


@admin.register(Seat)
class SeatAdmin(admin.ModelAdmin):
    list_display = ("section", "row", "number")
    list_filter = ("section__venue",)
