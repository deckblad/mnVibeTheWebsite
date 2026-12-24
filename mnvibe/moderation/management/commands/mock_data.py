"""Mock members and their submissions, for trying out moderation on dev or staging.

``manage.py mock_data`` adds six mock members
(usernames starting ``mock-``, ``@example.invalid`` addresses, no password,
so nobody can sign in as them). The first three are Contributors who send in
work through the real add forms, so it waits in the Moderation queue as a
real member's would:

* Mock Ana: a new venue, promoter and artist, then a show using all three.
* Mock Ben: a show at an existing venue with an existing artist.
* Mock Cy: a release and a performance, credited to an existing artist;
  then a new artist and label, and a release by that artist on that label.
* Pictures (flyers, covers, artist and venue pictures) and the media's
  audio files are copies of random files from existing records, when
  there are any.
* Mock Dee: past the Trusted threshold (Site settings): as many artists as
  the threshold, each sent in and published, so a Trusted review case opens
  for Mock Dee, ready to approve.
* Mock Eve: three weekly repeating shows (Tuesday, Thursday and Sunday,
  starting next week, for six months), published as a moderator would, so
  their series pages and dates are on the public pages.
* Mock Fay: only a User, whose application to be a Contributor waits as a case (the account menu's Cases).
* Mock Ben: a case asking to own the first published artist (if there is one); Mock Cy: a general question.
* Each Admin: a rejected artist, "Mock Rejected Artist", with a moderator's
  note, on their own Account -> My Rejected Content (Admins publish
  directly, so a mock member sends it in and it's handed to the Admin).

``--remove`` deletes the mock members and everything they added (a
repeating show's series and all its dates too); real pages they were given (an approved ownership request)
stay, without an owner.
``--reset`` removes, then adds again. Refuses to run when DJANGO_ENV is
"production".
"""

import posixpath
import random
import re
from datetime import timedelta

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.test import Client
from django.test.utils import override_settings
from django.utils import timezone

from mnvibe.accounts import roles
from mnvibe.accounts.models import Membership, User
from mnvibe.cases import actions as cases
from mnvibe.cases.models import Case
from mnvibe.core.models import Status, site_settings
from mnvibe.core.sort_names import default_sort_name, index_letter
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events import series
from mnvibe.events.models import Event, EventSeries
from mnvibe.moderation import actions
from mnvibe.moderation.models import Submission
from mnvibe.releases.models import Release

PREFIX = "mock-"
MEMBERS = [("mock-ana", "Mock Ana"), ("mock-ben", "Mock Ben"), ("mock-cy", "Mock Cy"), ("mock-dee", "Mock Dee"),
           ("mock-eve", "Mock Eve"), ("mock-fay", "Mock Fay")]
#: The member who can't post yet, and has applied to.
APPLICANT = "mock-fay"
#: Mock Eve's weekly shows: (title, weekday (Monday 0), start, end (the next morning if earlier)).
WEEKLY = [("Mock Techno Tuesdays", 1, "21:00", "01:00"), ("Mock Bass Thursdays", 3, "22:00", "02:00"),
          ("Mock Sunday Ambient", 6, "16:00", "20:00")]
#: Deleted in this order, so shows and media go before the artists and venues they use.
MODELS = [Event, Release, Artist, Venue, Promoter, Label]


#: Audio files bigger than this aren't copied, to keep adding quick.
AUDIO_MAX_BYTES = 40 * 1024 * 1024


def _random_file(sources, max_bytes=None):
    """A copy of a random file from existing records, as if just uploaded, or None.
    ``sources``: [(model, file field)]."""
    paths = []
    for model, field in sources:
        paths += model.objects.exclude(**{field: ""}).order_by("?").values_list(field, flat=True)[:20]
    random.shuffle(paths)
    for path in paths:
        try:
            if not default_storage.exists(path) or (max_bytes and default_storage.size(path) > max_bytes):
                continue
            with default_storage.open(path, "rb") as f:
                return ContentFile(f.read(), name=posixpath.basename(path))
        except OSError:
            continue
    return None


PICTURES = [(Artist, "image"), (Venue, "image"), (Event, "flyer"), (Release, "cover")]
#: Every file field a mock item can have a copy in.
FILES = [*PICTURES, (Promoter, "image"), (Label, "image"), (Release, "audio_file")]


def _picture(field):
    found = _random_file(PICTURES)
    return {field: found} if found else {}


def _audio():
    found = _random_file([(Release, "audio_file")], AUDIO_MAX_BYTES)
    return {"audio_file": found} if found else {}


def _files(item):
    """The item's own pictures and audio (copies made when it was added)."""
    return [getattr(item, name) for model, name in FILES if isinstance(item, model) and getattr(item, name)]


def _delete_files(paths):
    """Delete the mock items' files, unless something else uses the same one."""
    for path in paths:
        if not any(model.objects.filter(**{field: path}).exists() for model, field in FILES):
            default_storage.delete(path)


def _rows(prefix, total=0):
    return {f"{prefix}-TOTAL_FORMS": total, f"{prefix}-INITIAL_FORMS": 0,
            f"{prefix}-MIN_NUM_FORMS": 0, f"{prefix}-MAX_NUM_FORMS": 1000}


def _directory(title, **extra):
    letter = index_letter(default_sort_name(title))  # as the form suggests it ("The Night Owls": N)
    return {"title": title, "index_letter": letter, "body": "", "image_alt": "", **_rows("links"),
            **_picture("image"), **extra}


def _show(title, day, venue, artist, presenter=None, start="22:00", end="23:59", end_day=None):
    data = {
        "title": title, "starts_at_0": day, "starts_at_1": start, "ends_at_0": end_day or day, "ends_at_1": end,
        "venue": venue, "genres": "", "body": "", "flyer_alt": "", "age_limit": "", "tickets_url": "",
        **_rows("prices", 1), **_rows("lineup", 1), **_rows("presenters", 1 if presenter else 0), **_rows("links"),
        "prices-0-description": "Door", "prices-0-amount": "15", "prices-0-order": "1",
        "lineup-0-artist": artist, "lineup-0-order": "1", **_picture("flyer"),
    }
    if presenter:
        data.update({"presenters-0-name": presenter, "presenters-0-order": "1"})
    return data


def _weekly(title, weekday, start, end, venue, artist):
    """A show repeating weekly on ``weekday`` from next week, for six months."""
    today = timezone.localdate()
    first = today + timedelta(days=7 + (weekday - today.weekday()) % 7)
    end_day = first + timedelta(days=1) if end < start else first
    return {**_show(title, first.isoformat(), venue, artist, start=start, end=end, end_day=end_day.isoformat()),
            "repeats": series.WEEKLY, "repeat_every": "1", "repeat_until": (first + timedelta(weeks=26)).isoformat()}


def _media(kind, title, artist, label=""):
    return {"kind": kind, "title": title, "label": label, "body": "", "cover_alt": "", "embed": "",
            **_rows("credits", 1), **_rows("links"), "credits-0-artist": artist, "credits-0-order": "1",
            **_picture("cover"), **_audio()}


class Command(BaseCommand):
    help = "Add (or --remove) mock members and their submissions, for trying out moderation (never on production)."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--remove", action="store_true", help="Delete the mock members and what they added.")
        group.add_argument("--reset", action="store_true", help="Remove, then add again.")

    def handle(self, *args, remove, reset, **options):
        if settings.ENVIRONMENT == "production":
            raise CommandError("Refusing to touch mock data when DJANGO_ENV=production.")
        if remove or reset:
            self.remove()
        if remove:
            return
        if User.objects.filter(username__startswith=PREFIX).exists():
            raise CommandError("Mock data is already there. Use --reset to start again, or --remove.")
        self.add()

    def remove(self):
        mock = User.objects.filter(username__startswith=PREFIX)
        with transaction.atomic():
            runs = []
            for model in MODELS:
                content_type = ContentType.objects.get_for_model(model)
                # What they added, even if it was handed to a real member (the Admins' rejected artist). Not what
                # they only own: an approved ownership request gives a mock member a real page, which stays.
                pks = list(model.objects.filter(created_by__in=mock).values_list("pk", flat=True))
                items = model.objects.filter(pk__in=pks)
                if model is Event:  # a repeating show: every date of its series
                    runs = list(EventSeries.objects.filter(events__pk__in=pks).distinct())
                    items = Event.objects.filter(Q(pk__in=pks) | Q(series__in=runs))
                # Submissions about mock items handed to real members (the Admins' rejected artist).
                Submission.objects.filter(changes__content_type=content_type, changes__object_id__in=pks).delete()
                files = [f.name for item in items for f in _files(item)]
                _, counts = items.delete()
                transaction.on_commit(lambda files=files: _delete_files(files))
                if counts.get(model._meta.label):
                    self.stdout.write(f"Deleted {counts[model._meta.label]} {model._meta.verbose_name_plural}")
            EventSeries.objects.filter(pk__in=[run.pk for run in runs]).delete()
            users = mock.count()
            mock.delete()  # their submissions and ownerships go with them
        self.stdout.write(self.style.SUCCESS(f"Removed {users} mock members."))

    def add(self):
        members = {}
        for username, display in MEMBERS:
            user = User.objects.create(username=username, email=f"{username}@example.invalid", display_name=display)
            user.set_unusable_password()
            user.save()
            roles.give(user, roles.USER, *([] if username == APPLICANT else [roles.CONTRIBUTOR]), quiet=True)
            members[username] = user

        applicant = members[APPLICANT]
        cases.open_case(applicant, applicant, Case.Kind.APPLICATION, "Application to post",
                        "I book the shows at Mock Warehouse. I'd post our weekly shows, and recordings of the sets.")

        # Existing published things for Ben and Cy to use; Ana's new ones on an empty database.
        venue = Venue.objects.filter(status=Status.PUBLISHED).order_by("title").first()
        artist = Artist.objects.filter(status=Status.PUBLISHED).order_by("title").first()
        if artist is not None:
            ben = members["mock-ben"]
            cases.open_case(ben, ben, Case.Kind.OWNERSHIP, str(artist), "Mock request: I manage this artist.",
                            item=artist)
        cy = members["mock-cy"]
        cases.open_case(cy, cy, Case.Kind.QUESTION, "Mock question", "Mock question: how do I add a label?")
        venue_name = venue.title if venue else "Mock Warehouse"
        artist_name = artist.title if artist else "DJ Mockingbird"

        steps = [
            ("mock-ana", "/venue/add", _directory("Mock Warehouse", street="123 Fake St", city="Minneapolis",
                                                  state="MN", postal_code="55401")),
            ("mock-ana", "/promoter/add", _directory("Mock Collective")),
            ("mock-ana", "/artist/add", _directory("DJ Mockingbird")),
            ("mock-ana", "/show/add", _show("Mock Night One", "2027-01-16", "Mock Warehouse", "DJ Mockingbird",
                                            "Mock Collective (Promoter)")),
            ("mock-ben", "/show/add", _show("Mock Night Two", "2027-01-23", venue_name, artist_name)),
            ("mock-cy", "/media/add", _media("release", "Mock EP", artist_name)),
            ("mock-cy", "/media/add", _media("performance", "Mock Live Set", artist_name)),
            ("mock-cy", "/artist/add", _directory("Mock Synth Unit")),
            ("mock-cy", "/label/add", _directory("Mock Records")),
            ("mock-cy", "/media/add", _media("release", "Mock Debut LP", "Mock Synth Unit", "Mock Records")),
        ]
        steps += [("mock-eve", "/show/add", _weekly(title, day, start, end, venue_name, artist_name))
                  for title, day, start, end in WEEKLY]
        threshold = max(1, site_settings().trusted_threshold)
        steps += [("mock-dee", "/artist/add", _directory(f"Mock Dee Crew {n}")) for n in range(1, threshold + 1)]
        # The site's own forms, as the member would use them (the test client skips the CSRF check).
        with override_settings(ALLOWED_HOSTS=["*"]):
            for username, url, data in steps:
                client = Client()
                client.force_login(members[username])
                response = client.post(url, data)
                if response.status_code != 302:
                    problems = re.findall(r'class="errorlist[^"]*"[^>]*>(.*?)</ul>', response.content.decode(), re.DOTALL)
                    raise CommandError(f"{username} {url} wasn't saved: "
                                       + "; ".join(re.sub(r"<[^>]+>", " ", p).strip() for p in problems))
                self.stdout.write(f"{members[username].display_name}: {response['Location']}")
        # Mock Dee's and Mock Eve's work is published, as a moderator would (no reviewer named).
        for submission in Submission.objects.filter(submitter__in=[members["mock-dee"], members["mock-eve"]]):
            actions.approve(submission, None)
        admins = self.rejected_for_admins(members["mock-ben"])
        self.stdout.write(self.style.SUCCESS(
            f"Added {len(MEMBERS)} mock members: 10 submissions waiting for review, Mock Dee with {threshold} "
            f"published (a Trusted review waiting), Mock Eve's {len(WEEKLY)} weekly shows published, Mock Fay's application waiting, and a "
            f"rejected artist for {admins} Admin(s)."))

    def rejected_for_admins(self, sender):
        """A rejected "Mock Rejected Artist" on each Admin's My Rejected Content. Admins' own work publishes
        directly, so ``sender`` sends it in and the submission and artist are handed to the Admin, then turned down."""
        admins = User.objects.filter(is_superuser=True, is_active=True).exclude(username__startswith=PREFIX)
        with override_settings(ALLOWED_HOSTS=["*"]):
            for admin in admins:
                client = Client()
                client.force_login(sender)
                response = client.post("/artist/add", _directory("Mock Rejected Artist"))
                if response.status_code != 302:
                    raise CommandError("The rejected artist wasn't saved.")
                submission = Submission.objects.filter(submitter=sender).latest("pk")
                submission.submitter = admin
                submission.save(update_fields=["submitter"])
                change = submission.changes.get()
                Membership.objects.filter(content_type=change.content_type, object_id=change.object_id).update(user=admin)
                actions.reject(submission, None, "Mock note: this artist is already on the site.", tell=False)
                self.stdout.write(f"{admin}: a rejected artist on My Rejected Content")
        return admins.count()
