"""Draw missing waveforms for every uploaded audio file.

    python manage.py make_waveforms          # queue the missing ones for the worker
    python manage.py make_waveforms --now    # do it here and now, with progress
    python manage.py make_waveforms --now --force   # redraw them all

Files that already have a waveform are skipped, so it's safe to re-run.
"""

from django.core.files.storage import default_storage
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
            missing = [n for n in names if not default_storage.exists(waveforms.waveform_name(n))]
            drawable = [n for n in missing if default_storage.exists(n)]
            for name in drawable:
                make_waveform.enqueue(name)
            if drawable:
                self.stdout.write(f"Queued {len(drawable)} missing waveform{'s' if len(drawable) != 1 else ''} "
                                  "for the worker.")
            else:
                self.stdout.write("No missing waveforms.")
            if len(missing) > len(drawable):
                self.stdout.write(f"{len(missing) - len(drawable)} audio file(s) without a waveform aren't on "
                                  "this server, so none can be drawn for them.")
            return
        if not waveforms.available():
            raise CommandError("audiowaveform isn't installed here. Run this inside the Docker containers.")
        made = 0
        for i, name in enumerate(names, 1):
            done = waveforms.make(name, force=force)
            made += len(done)
            self.stdout.write(f"  {i}/{len(names)} {name}: {'drawn' if done else 'skipped'}")
        self.stdout.write(self.style.SUCCESS(f"Done: {made} waveforms drawn."))
