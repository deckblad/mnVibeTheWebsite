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


@task()
def heartbeat() -> None:
    """Queued by the scheduler every hour: shows on Site health that the worker is running."""
    from . import health

    health.beat("worker")


@task()
def storage_snapshot() -> None:
    """Measure today's storage for Site health (it walks the whole media folder, so it runs here)."""
    from . import health

    health.take_snapshot()
