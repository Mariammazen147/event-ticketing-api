from rest_framework import status
from rest_framework.exceptions import APIException


class SeatsUnavailable(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Some of the seats are already held or sold."
    default_code = "seats_unavailable"

    def __init__(self, seat_ids):
        super().__init__()
        self.seat_ids = sorted(seat_ids)
        # Set detail directly so the seat IDs stay integers in the JSON response.
        self.detail = {"detail": self.detail, "unavailable_seats": self.seat_ids}


class HoldNotActive(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "This hold is no longer active."
    default_code = "hold_not_active"


class PaymentDeclined(APIException):
    status_code = status.HTTP_402_PAYMENT_REQUIRED
    default_detail = "The payment was declined. Your seats are still held."
    default_code = "payment_declined"


class AlreadyCheckedIn(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "already_checked_in"

    def __init__(self, checked_in_at):
        super().__init__(f"Ticket was already checked in at {checked_in_at:%Y-%m-%d %H:%M:%S} UTC.")
