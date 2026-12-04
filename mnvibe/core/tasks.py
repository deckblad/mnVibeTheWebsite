"""Background jobs run by the worker container (manage.py db_worker)."""

from django_tasks import task

from . import thumbnails, waveforms


@task()
def make_thumbnails(name: str) -> list[str]:
    """Make the resized copies of one uploaded image."""
    return thumbnails.make(name)


@task()
def make_waveform(name: str) -> list[str]:
    """Draw the waveform of one uploaded audio file."""
    return waveforms.make(name)
