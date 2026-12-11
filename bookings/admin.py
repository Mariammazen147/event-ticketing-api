from django.contrib import admin

from .models import Hold, Order, Ticket


@admin.register(Hold)
class HoldAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "event", "status", "expires_at")
    list_filter = ("status",)


class TicketInline(admin.TabularInline):
    model = Ticket
    extra = 0
    readonly_fields = ("code", "seat", "price", "checked_in_at", "checked_in_by")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "event", "total", "created_at")
    inlines = [TicketInline]


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("code", "event", "seat", "price", "checked_in_at")
    search_fields = ("code",)
    list_filter = ("event",)
