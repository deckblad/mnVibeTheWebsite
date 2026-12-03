"""Queue thumbnail jobs whenever an item with an image is saved."""

from django.apps import apps
from django.db import transaction
from django.db.models.signals import post_save

from . import thumbnails


def connect():
    for label, field in thumbnails.IMAGE_FIELDS:
        post_save.connect(_handler(field), sender=apps.get_model(label), weak=False,
                          dispatch_uid=f"thumbnails-{label}-{field}")


def _handler(field):
    def queue_thumbnails(sender, instance, **kwargs):
        name = getattr(instance, field).name
        if name:
            from .tasks import make_thumbnails

            transaction.on_commit(lambda: make_thumbnails.enqueue(name))
    return queue_thumbnails
