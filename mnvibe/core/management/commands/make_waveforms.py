"""Draw missing waveforms for every uploaded audio file.

    python manage.py make_waveforms          # queue jobs for the worker
    python manage.py make_waveforms --now    # do it here and now, with progress
    python manage.py make_waveforms --now --force   # redraw them all

Files that already have a waveform are skipped, so it's safe to re-run.
"""

from django.core.management.base import BaseCommand, CommandError

from mnvibe.core import waveforms
from mnvibe.core.tasks import make_waveform


class Command(BaseCommand):
    help = "Draw missing waveforms for all uploaded audio files."

    def add_arguments(self, parser):
        parser.add_argument("--now", action="store_true", help="Process here instead of queueing for the worker.")
        parser.add_argument("--force", action="store_true", help="Redraw waveforms that already exist (with --now).")

    def handle(self, *args, now=False, force=False, **options):
        names = sorted(set(waveforms.all_audio_names()))
        if not now:
            for name in names:
                make_waveform.enqueue(name)
            self.stdout.write(f"Queued {len(names)} audio files for the worker.")
            return
        if not waveforms.available():
            raise CommandError("audiowaveform isn't installed here. Run this inside the Docker containers.")
        made = 0
        for i, name in enumerate(names, 1):
            done = waveforms.make(name, force=force)
            made += len(done)
            self.stdout.write(f"  {i}/{len(names)} {name}: {'drawn' if done else 'skipped'}")
        self.stdout.write(self.style.SUCCESS(f"Done: {made} waveforms drawn."))
