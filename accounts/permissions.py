from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsOrganizer(BasePermission):
    message = "Only organizers can do this."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_organizer)


class IsAttendee(BasePermission):
    message = "Only attendees can do this."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_attendee)


class IsOwnerOrganizerOrReadOnly(BasePermission):
    """Anyone may read; only organizers may create; only the owner may change.

    Used for venues and events, which both have an `organizer` field.
    """

    message = "You can only manage your own venues and events."

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return IsOrganizer().has_permission(request, view)

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        return obj.organizer_id == request.user.id
