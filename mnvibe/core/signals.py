"""Queue thumbnail and waveform jobs whenever an item with an image or an
audio file is saved."""

from django.apps import apps
from django.db import transaction
from django.db.models.signals import post_save

from . import thumbnails, waveforms


def connect():
    for label, field in thumbnails.IMAGE_FIELDS:
        post_save.connect(_handler(field), sender=apps.get_model(label), weak=False,
                          dispatch_uid=f"thumbnails-{label}-{field}")
    for label, field in waveforms.AUDIO_FIELDS:
        post_save.connect(_handler(field, "make_waveform"), sender=apps.get_model(label), weak=False,
                          dispatch_uid=f"waveforms-{label}-{field}")


def _handler(field, task_name="make_thumbnails"):
    def queue_job(sender, instance, **kwargs):
        name = getattr(instance, field).name
        if name:
            from . import tasks

            transaction.on_commit(lambda: getattr(tasks, task_name).enqueue(name))
    return queue_job
