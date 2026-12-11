import logging
from smtplib import SMTPException

from celery import shared_task
from django.core.mail import send_mail

from .models import Order

logger = logging.getLogger(__name__)


@shared_task
def release_expired_holds():
    """Run every minute by Celery beat (see CELERY_BEAT_SCHEDULE)."""
    from . import services  # imported here because services imports this module

    count = services.release_expired_holds()
    if count:
        logger.info("Released %s expired holds", count)
    return count


@shared_task(autoretry_for=(SMTPException, ConnectionError), retry_backoff=True, max_retries=3)
def send_order_confirmation(order_id):
    """Email the buyer their ticket codes (console backend prints it to the worker log)."""
    order = (
        Order.objects.select_related("user", "event__venue")
        .prefetch_related("tickets__seat__section")
        .get(pk=order_id)
    )
    event = order.event
    lines = [
        f"Hi {order.user.first_name or order.user.username},",
        "",
        f"Your order #{order.id} for {event.title} is confirmed.",
        f"When: {event.starts_at:%A %d %B %Y, %H:%M} UTC",
        f"Where: {event.venue.name}, {event.venue.city}",
        "",
        "Your tickets:",
        *(
            f"  - {t.seat.section.name} row {t.seat.row} seat {t.seat.number}: code {t.code}"
            for t in order.tickets.all()
        ),
        "",
        f"Total paid: {order.total}",
        "Show the QR code of each ticket at the entrance.",
    ]
    send_mail(
        subject=f"Your tickets for {event.title}",
        message="\n".join(lines),
        from_email=None,
        recipient_list=[order.user.email],
    )
    return order.tickets.count()
