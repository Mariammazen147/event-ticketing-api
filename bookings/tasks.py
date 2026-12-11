import logging

from celery import shared_task

from . import services

logger = logging.getLogger(__name__)


@shared_task
def release_expired_holds():
    """Run every minute by Celery beat (see CELERY_BEAT_SCHEDULE)."""
    count = services.release_expired_holds()
    if count:
        logger.info("Released %s expired holds", count)
    return count
