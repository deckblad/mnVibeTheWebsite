"""Shared building blocks used by every content model."""

import uuid

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django_tasks_db.models import DBTaskResult

from . import slugs


class Status(models.TextChoices):
    """Lifecycle of the live row. Edits to published items are held
    separately as drafts in mnvibe.moderation until approved."""

    DRAFT = "draft", "Draft"            # new, being written; only its team sees it
    PENDING = "pending", "Pending review"  # new, submitted, waiting for a moderator
    PUBLISHED = "published", "Published"
    REJECTED = "rejected", "Rejected"   # new item a moderator declined
    ARCHIVED = "archived", "Archived"   # taken down; public URL returns 404


class PublishedQuerySet(models.QuerySet):
    def published(self):
        return self.filter(status=Status.PUBLISHED)

    def visible_to(self, user):
        """Published items, plus unpublished ones for people who may preview
        them: Moderators and Admins, and the item's owner (detail pages
        only; lists always show published items)."""
        from mnvibe.accounts.models import Membership

        from .permissions import sees_unpublished

        if sees_unpublished(user):
            return self.all()
        if not (user and user.is_authenticated):
            return self.published()
        theirs = Membership.objects.filter(
            user=user, content_type=ContentType.objects.get_for_model(self.model)).values("object_id")
        return self.filter(models.Q(status=Status.PUBLISHED) | models.Q(pk__in=theirs))


#: Slugs that would clash with editing URLs such as /artist/add.
RESERVED_SLUGS = frozenset({"add"})


class HasEditPage:
    """For models edited on the site at /<url_prefix>/<slug>/edit."""

    @property
    def edit_url(self):
        return f"/{self.url_prefix}/{self.slug}/edit"


class Publishable(HasEditPage, models.Model):
    """Base for every public content type (Event, Artist, Release, ...).

    Provides: title and slug, moderation status, audit fields, and the
    link back to the legacy Drupal record used by the importer.
    """

    #: URL prefix, e.g. "show" -> /show/<slug>. Set on each subclass.
    url_prefix: str = ""

    title = models.CharField(max_length=255)
    slug = models.SlugField(
        max_length=100,
        allow_unicode=False,
        blank=True,
        help_text="Leave blank to generate from the title.",
    )

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    moderation_note = models.TextField(blank=True, help_text="Shown to the submitter.")
    published_at = models.DateTimeField(null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    #: Drupal node id, kept for the importer and /node/<nid> redirects.
    legacy_nid = models.PositiveIntegerField(null=True, blank=True, unique=True, editable=False)

    memberships = GenericRelation("accounts.Membership")

    objects = PublishedQuerySet.as_manager()

    class Meta:
        abstract = True

    def __str__(self):
        return self.title

    # --- Slugs -----------------------------------------------------------
    def slug_taken(self, candidate: str) -> bool:
        if candidate in RESERVED_SLUGS:
            return True
        qs = type(self)._default_manager.filter(slug=candidate)
        return qs.exclude(pk=self.pk).exists()

    def clean(self):
        super().clean()
        if self.slug in RESERVED_SLUGS:
            raise ValidationError({"slug": f'"{self.slug}" is reserved; choose another.'})
        if self.slug and self.slug_taken(self.slug):
            raise ValidationError({"slug": "This URL is already used by another item."})

    def default_slug(self) -> str:
        """The address made from the title, as a new item gets it ("Use default URL slug")."""
        return slugs.unique_slug(slugs.slugify(self.title, self.url_prefix) or "untitled", self.slug_taken)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self.default_slug()
        if hasattr(self, "body"):
            from .html import clean_html

            self.body = clean_html(self.body)
        if hasattr(self, "summary"):
            from .html import clean_html

            self.summary = clean_html(self.summary)
        if self.status == Status.PUBLISHED and self.published_at is None:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def own_url(self):
        """The item's own address. Usually where it's linked to as well, but
        a show that follows its series is linked to the series page."""
        return f"/{self.url_prefix}/{self.slug}"

    def get_absolute_url(self):
        return self.own_url()


class Genre(HasEditPage, models.Model):
    """Shared by events and releases. Public URL: /genre/<slug>."""

    url_prefix = "genre"

    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    legacy_tid = models.PositiveIntegerField(null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def default_slug(self) -> str:
        return slugs.unique_slug(slugs.slugify(self.name, "genre") or "genre", self.slug_taken)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self.default_slug()
        super().save(*args, **kwargs)

    def slug_taken(self, candidate: str) -> bool:
        if candidate in RESERVED_SLUGS:
            return True
        return Genre.objects.filter(slug=candidate).exclude(pk=self.pk).exists()

    def get_absolute_url(self):
        return reverse("genre", args=[self.slug])

    @property
    def title(self):
        return self.name


class Link(models.Model):
    """An external link (website, Bandcamp, Instagram...) on any content item."""

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    item = GenericForeignKey("content_type", "object_id")

    url = models.URLField(max_length=1000)
    title = models.CharField(max_length=255, blank=True, help_text="Optional; derived from the URL if blank.")
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order"]
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return self.title or self.url


class Tagline(HasEditPage, models.Model):
    """The random catch phrase shown in the footer. Only Admins add, edit and delete them, at
    /tagline/<id>/edit; there's no page of its own (it's listed under Account → Content)."""

    url_prefix = "tagline"

    text = models.CharField("Tagline", max_length=255)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.text

    @property
    def slug(self):
        """Its id: the editing pages' addresses use it where other types have a slug."""
        return str(self.pk)

    def get_absolute_url(self):
        return reverse("my") + "?type=tagline"


def multiple_of_three(value):
    """For lists laid out three across: every page fills whole rows."""
    if value % 3:
        raise ValidationError("Use a multiple of 3.")


def _default_email_sender():
    return settings.DEFAULT_FROM_EMAIL


class SiteSettings(models.Model):
    """Settings the owner can change in the back office (Site settings): one
    row. Secrets and server details stay in .env. Read with
    :func:`site_settings`."""

    MB = 1024 ** 2

    # --- General ---
    site_description = models.CharField(
        "Site description", max_length=300,
        default="Minnesota electronic music: shows, artists, venues, mixes, releases and stories.")
    # --- Analytics: Google's tag on every page (base.html), on production only ---
    google_analytics_id = models.CharField(
        "Google Analytics tracking ID", max_length=30, blank=True, default="UA-207509467-1",
        validators=[RegexValidator(r"^(G-[A-Z0-9]+|UA-\d+-\d+|GT-[A-Z0-9]+)$",
                                   "Use an ID like G-XXXXXXXXXX or UA-123456789-1.")])
    # Our own Umami (ops/umami), reached through /stats/ (Caddyfile).
    # Defaults below marked "production's" are production's values at go-live (2026-12-22), for a fresh database.
    umami_website_id = models.UUIDField("Umami website ID", null=True, blank=True,
                                        default=uuid.UUID("2ae3697a-eab0-4e0d-a75c-7ae08f80f431"))  # production's
    # --- Email ---
    email_sender = models.CharField("Email sender", max_length=200, blank=True, default=_default_email_sender)
    # The "contact us" links on the sign-in and password pages.
    contact_email = models.EmailField("Contact address", default="info@mnvibe.com")
    # Spreads the My Feed emails out, to stay well inside the mail server's sending limits.
    my_feed_per_hour = models.PositiveSmallIntegerField("My Feed emails per hour", default=100,
                                                        validators=[MinValueValidator(1)])
    # --- Home page ---
    home_shows = models.PositiveSmallIntegerField("Just Announced shows", default=10, validators=[MinValueValidator(1)])
    home_performances = models.PositiveSmallIntegerField("Performances", default=10, validators=[MinValueValidator(1)])
    home_releases = models.PositiveSmallIntegerField("Releases", default=10, validators=[MinValueValidator(1)])
    # --- Lists ---
    per_page = models.PositiveSmallIntegerField("Items per page", default=10, validators=[MinValueValidator(1)])
    # These two lists are three across, so their pages fill whole rows.
    az_per_page = models.PositiveSmallIntegerField("A-Z items per page", default=30,
                                                   validators=[MinValueValidator(3), multiple_of_three])
    search_per_page = models.PositiveSmallIntegerField("Search results per page", default=24,
                                                       validators=[MinValueValidator(3), multiple_of_three])
    feed_size = models.PositiveSmallIntegerField("Items per feed", default=30, validators=[MinValueValidator(1)])
    # --- Shows ---
    series_ahead = models.PositiveSmallIntegerField("Repeating shows: upcoming dates", default=4,
                                                    validators=[MinValueValidator(1), MaxValueValidator(52)])
    # --- Problems: the back office's list of what goes wrong for visitors (mnvibe/core/problems.py) ---
    slow_page_ms = models.PositiveIntegerField("Slow page (milliseconds)", default=2000,
                                               validators=[MinValueValidator(500)])
    # --- Members ---
    rejected_days = models.PositiveSmallIntegerField("Days a rejection stays on the Rejected tab", default=30,
                                                     validators=[MinValueValidator(1)])
    # --- Moderation ---
    trusted_threshold = models.PositiveIntegerField("Past Threshold (published submissions)", default=10,
                                                    validators=[MinValueValidator(1)])
    summary_hour = models.PositiveSmallIntegerField("Daily summary hour (0-23)", default=8,
                                                    validators=[MaxValueValidator(23)])
    queue_rows = models.PositiveSmallIntegerField("Queue rows (views other than Pending review)", default=200,
                                                  validators=[MinValueValidator(1)])
    # New items from Contributors and Trusted members wait this long after their last change (moderation.holds).
    hold_hours = models.PositiveSmallIntegerField("Hours new content waits before going live (0: none)", default=24)
    posts_per_hour = models.PositiveSmallIntegerField("New shows and media items per member per hour", default=5,
                                                      validators=[MinValueValidator(1)])
    # --- Uploads ---
    image_max_mb = models.PositiveIntegerField("Largest picture (MB)", default=20, validators=[MinValueValidator(1)])
    audio_max_mb = models.PositiveIntegerField("Largest audio file (MB)", default=1024,
                                               validators=[MinValueValidator(1)])
    uploads_per_window = models.PositiveSmallIntegerField("Uploads allowed per member", default=30,
                                                          validators=[MinValueValidator(1)])
    upload_window_minutes = models.PositiveSmallIntegerField("…in this many minutes", default=10,
                                                             validators=[MinValueValidator(1)])
    image_max_megapixels = models.PositiveSmallIntegerField("Largest picture (megapixels)", default=60,
                                                            validators=[MinValueValidator(1)])
    # --- Pictures: the resized copies pages show (mnvibe/core/thumbnails.py) ---
    thumbnail_small_width = models.PositiveSmallIntegerField("Small copy width (px)", default=300,
                                                             validators=[MinValueValidator(50)])
    thumbnail_large_width = models.PositiveSmallIntegerField("Large copy width (px)", default=1200,
                                                             validators=[MinValueValidator(50)])
    thumbnail_quality = models.PositiveSmallIntegerField("Copy quality (1-100)", default=80,
                                                         validators=[MinValueValidator(1), MaxValueValidator(100)])
    # --- Backups: a nightly database dump to Backblaze B2 and the NAS (mnvibe/core/backups.py) ---
    backup_bucket = models.CharField("B2 bucket", max_length=63, blank=True, default="mnVibe-DJango")  # production's
    backup_key_id = models.CharField("B2 key ID", max_length=100, blank=True)
    # Encrypted (backups.encrypt): a copy of the database can't be used to reach the bucket.
    backup_application_key = models.TextField("B2 application key", blank=True, editable=False)
    backup_done_on = models.DateField("Last database backup", null=True, blank=True, editable=False)
    backup_status = models.CharField("Database result", max_length=500, blank=True, editable=False)
    media_backup_done_on = models.DateField("Last media backup", null=True, blank=True, editable=False)
    media_backup_status = models.CharField("Media result", max_length=500, blank=True, editable=False)
    # --- Site health: the back office's Site health and Storage pages (mnvibe/core/health.py) ---
    media_growth_warning_gb = models.DecimalField("Media growth warning (GB in a day)", max_digits=6,
                                                  decimal_places=1, default=1, validators=[MinValueValidator(0.1)])
    b2_price_per_tb = models.DecimalField("B2 price (dollars per TB a month)", max_digits=6, decimal_places=2,
                                          default=6.95, validators=[MinValueValidator(0)])

    class Meta:
        verbose_name = verbose_name_plural = "site settings"

    def __str__(self):
        return "Site settings"

    @property
    def image_max_bytes(self) -> int:
        return self.image_max_mb * self.MB

    @property
    def audio_max_bytes(self) -> int:
        return self.audio_max_mb * self.MB

    @property
    def from_email(self) -> str:
        return self.email_sender or settings.DEFAULT_FROM_EMAIL

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        from django.core.cache import cache

        cache.delete("thumbnail-sizes")  # other server processes notice within a minute

    @classmethod
    def load(cls) -> "SiteSettings":
        return cls.objects.get_or_create(pk=1)[0]


def site_settings() -> SiteSettings:
    """The site's settings (the one row, made with the defaults if missing)."""
    return SiteSettings.load()


class Problem(models.Model):
    """Something that went wrong for a visitor, for the back office's Problems list (mnvibe/core/problems.py).
    Repeats add to one row's count; member reports each get their own. No personal data: no IP addresses,
    usernames or anything typed into forms, only the member's role (and the member, on their own report)."""

    class Kind(models.TextChoices):
        MISSING = "404", "Missing page"
        FORM = "form", "Form error"
        SIGN_IN = "sign-in", "Failed sign-in"
        SLOW = "slow", "Slow page"
        REPORT = "report", "Member report"

    kind = models.CharField(max_length=10, choices=Kind.choices)
    # The page: its address, or for form errors and slow pages its pattern (/show/<slug>/edit).
    page = models.CharField(max_length=500)
    detail = models.TextField(blank=True)
    last_url = models.CharField("Last address", max_length=500, blank=True)
    referrer = models.CharField("Linked from", max_length=500, blank=True)
    role = models.CharField("Last role", max_length=20, blank=True)
    member = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="+")
    count = models.PositiveIntegerField(default=1)
    first_seen = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now, db_index=True)
    resolved = models.BooleanField(default=False)

    class Meta:
        indexes = [models.Index(fields=["kind", "page"])]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.page}"


class Heartbeat(models.Model):
    """When the scheduler and the worker last showed they're running, for Site health (mnvibe/core/health.py)."""

    name = models.CharField(max_length=20, primary_key=True)
    seen_at = models.DateTimeField()

    def __str__(self):
        return f"{self.name}: {self.seen_at}"


class JobRun(models.Model):
    """One run of one of the scheduler's hourly jobs (run_scheduler), kept 30 days."""

    job = models.CharField(max_length=50)
    started_at = models.DateTimeField(db_index=True)
    finished_at = models.DateTimeField()
    ok = models.BooleanField("Worked", default=True)
    output = models.TextField(blank=True)

    class Meta:
        verbose_name = "scheduled job run"
        indexes = [models.Index(fields=["job", "-started_at"])]

    def __str__(self):
        return f"{self.job} at {self.started_at:%Y-%m-%d %H:%M}"


class SentEmail(models.Model):
    """One email the site sent or tried to send (mnvibe/core/mail.py), kept 90 days."""

    class Kind(models.TextChoices):
        ACCOUNT = "account", "Account"
        NOTIFICATION = "notification", "Notification"
        MY_FEED = "my_feed", "My Feed"

    class State(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        RETRYING = "retrying", "Waiting to try again"
        FAILED = "failed", "Failed"

    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.ACCOUNT)
    subject = models.CharField(max_length=300, blank=True)
    recipients = models.JSONField(default=list)
    queued_at = models.DateTimeField(default=timezone.now, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    tries = models.PositiveSmallIntegerField(default=0)
    state = models.CharField("Result", max_length=8, choices=State.choices, default=State.QUEUED)
    error = models.TextField(blank=True)

    class Meta:
        verbose_name = "email"

    def __str__(self):
        return self.subject or "(no subject)"


class StorageSnapshot(models.Model):
    """How much space the site uses, measured once a day (mnvibe/core/health.py), kept for ever."""

    day = models.DateField(unique=True)
    taken_at = models.DateTimeField(default=timezone.now)
    media_bytes = models.BigIntegerField("Media", default=0)
    media_files = models.PositiveIntegerField(default=0)
    #: [[top folder, bytes]], biggest first
    folders = models.JSONField(default=list)
    #: [[path under the media folder, bytes]], biggest first
    largest = models.JSONField(default=list)
    database_bytes = models.BigIntegerField("Database", default=0)
    b2_bytes = models.BigIntegerField("B2", null=True, blank=True)
    #: Growth over the warning (Site settings), on production: Admins who chose it were emailed.
    warned = models.BooleanField(default=False)

    class Meta:
        verbose_name = "storage"
        verbose_name_plural = "storage"
        ordering = ["-day"]

    def __str__(self):
        return f"Storage on {self.day}"


class SiteHealth(models.Model):
    """No table: the back office's Site health page (mnvibe/core/admin.py) hangs on it."""

    class Meta:
        managed = False
        verbose_name = verbose_name_plural = "site health"
        default_permissions = ()


class BackgroundJob(DBTaskResult):
    """The worker's task results (django_tasks_db), listed in the back office as Background jobs."""

    class Meta:
        proxy = True
        verbose_name = "background job"


class IgnoredJob(models.Model):
    """A worker job taken off Site health's counts (Background jobs → Ignore); its record stays as it was."""

    job_id = models.UUIDField(primary_key=True)
    ignored_at = models.DateTimeField(default=timezone.now)
    ignored_by = models.CharField(max_length=150, blank=True)

    def __str__(self):
        return f"Ignored {self.job_id}"


class StuckJobEmail(models.Model):
    """A worker job Admins were emailed about for running over 24 hours (mnvibe/core/health.py), so it's once."""

    job_id = models.UUIDField(primary_key=True)
    sent_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Stuck job {self.job_id}"
