"""Shows (events), their lineups and presenters, and recurring series."""

from datetime import timedelta

from django.contrib.contenttypes.fields import GenericRelation
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from mnvibe.core import slugs
from mnvibe.core.models import Publishable, PublishedQuerySet


class AgeLimit(models.TextChoices):
    ALL_AGES = "all", "All Ages"
    SIXTEEN = "16", "16+"
    EIGHTEEN = "18", "18+"
    TWENTY_ONE = "21", "21+"


class EventSeries(models.Model):
    """A repeating event, e.g. "every second Saturday".

    The schedule is an RFC 5545 RRULE (the iCalendar standard), expanded with
    python-dateutil. Each date becomes a real :class:`Event` row, generated a
    few months ahead by a background job, so every date has its own page and
    URL (title + date, e.g. /show/second-saturdays-2027-01-09) and can be
    edited or cancelled on its own. Editing the series updates
    future dates that haven't been individually changed.
    """

    title = models.CharField(max_length=255)
    rrule = models.CharField(
        max_length=500, help_text='iCalendar rule, e.g. "FREQ=MONTHLY;BYDAY=2SA". Built by the form.'
    )
    first_start = models.DateTimeField(help_text="Date and start time of the first occurrence.")
    duration = models.DurationField(null=True, blank=True)
    until = models.DateField(null=True, blank=True, help_text="Last possible date; blank = ongoing.")
    #: The event used as the template for new dates (venue, lineup, price...).
    template = models.ForeignKey("Event", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        verbose_name_plural = "event series"

    def __str__(self):
        return self.title


class EventQuerySet(PublishedQuerySet):
    """Public show lists. A show counts as upcoming until it has ended."""

    def dated(self):
        return self.published().filter(starts_at__isnull=False).annotate(
            finishes_at=Coalesce("ends_at", "starts_at")
        )

    def upcoming(self):
        return self.dated().filter(finishes_at__gte=timezone.now()).order_by("starts_at", "pk")

    def past(self):
        return self.dated().filter(finishes_at__lt=timezone.now()).order_by("-starts_at", "-pk")

    def just_announced(self):
        return self.upcoming().order_by("-published_at", "-pk")

    def newest_first(self):
        return self.dated().order_by("-starts_at", "-pk")

    def for_list(self):
        """Everything a list row shows, fetched in a few queries."""
        return self.select_related("venue").prefetch_related(
            "genres", "presenters__promoter", "presenters__artist", "presenters__label"
        )


class Event(Publishable):
    """A show. Public URL: /show/<slug>.

    The 18 legacy /event/<slug> URLs are imported into the same /show/
    namespace and redirected by prefix (see mnvibe.legacy.middleware).
    """

    url_prefix = "show"

    # --- When ---
    # The form takes start + end OR start + duration; only start/end are stored.
    starts_at = models.DateTimeField(null=True, blank=True, db_index=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    series = models.ForeignKey(EventSeries, null=True, blank=True, on_delete=models.SET_NULL, related_name="events")
    #: True once this date was edited by hand, so series edits leave it alone.
    detached_from_series = models.BooleanField(default=False)
    cancelled = models.BooleanField(default=False)

    # --- Where / who ---
    venue = models.ForeignKey("directory.Venue", null=True, blank=True, on_delete=models.PROTECT, related_name="events")
    artists = models.ManyToManyField("directory.Artist", through="LineupSlot", related_name="events", blank=True)
    genres = models.ManyToManyField("core.Genre", related_name="events", blank=True)

    # --- Details ---
    age_limit = models.CharField(max_length=3, choices=AgeLimit.choices, blank=True)
    tickets_url = models.URLField(max_length=1000, blank=True)
    flyer = models.ImageField(upload_to="%Y-%m/", max_length=255, blank=True)
    flyer_alt = models.CharField(max_length=255, blank=True)
    body = models.TextField(blank=True)  # sanitized rich text
    links = GenericRelation("core.Link")

    objects = EventQuerySet.as_manager()

    class Meta:
        ordering = ["-starts_at"]
        constraints = [
            models.UniqueConstraint(fields=["slug"], name="event_slug_unique"),
            models.CheckConstraint(
                condition=Q(ends_at__isnull=True) | Q(starts_at__isnull=True) | Q(ends_at__gte=models.F("starts_at")),
                name="event_ends_after_start",
            ),
        ]

    def save(self, *args, **kwargs):
        # Dates generated from a series carry the date in their slug,
        # e.g. "ecstatic-music-second-saturdays-2027-01-09".
        if not self.slug and self.series_id and self.starts_at:
            local_day = timezone.localtime(self.starts_at).date().isoformat()
            base = slugs.slugify(f"{self.title} {local_day}", self.url_prefix)
            self.slug = slugs.unique_slug(base, self.slug_taken)
        super().save(*args, **kwargs)

    def set_duration(self, duration: timedelta):
        """Used by the form when the user enters a duration instead of an end time."""
        self.ends_at = self.starts_at + duration if self.starts_at else None


class LineupSlot(models.Model):
    """An artist on an event's bill, in billing order."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="lineup")
    artist = models.ForeignKey("directory.Artist", on_delete=models.PROTECT)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order"]
        constraints = [models.UniqueConstraint(fields=["event", "artist"], name="artist_once_per_event")]


class EventPrice(models.Model):
    """One line of a show's prices, e.g. "Presale: $15"; $0 reads "Free".
    A show with none shows no price (unknown)."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="prices")
    order = models.PositiveSmallIntegerField(default=0)
    amount = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    description = models.CharField(max_length=100, blank=True, help_text='e.g. "Presale", "Day of".')

    class Meta:
        ordering = ["order"]

    def __str__(self):
        amount = "" if self.amount is None else "Free" if self.amount == 0 else f"${self.amount:,.2f}"
        return ": ".join(part for part in (self.description, amount) if part)


class Presenter(models.Model):
    """Who presents an event: a promoter, an artist, or a label (any number).

    Exactly one of the three foreign keys is set, enforced by the database.
    """

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="presenters")
    order = models.PositiveSmallIntegerField(default=0)
    promoter = models.ForeignKey("directory.Promoter", null=True, blank=True, on_delete=models.PROTECT, related_name="presented")
    artist = models.ForeignKey("directory.Artist", null=True, blank=True, on_delete=models.PROTECT, related_name="presented")
    label = models.ForeignKey("directory.Label", null=True, blank=True, on_delete=models.PROTECT, related_name="presented")

    class Meta:
        ordering = ["order"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(promoter__isnull=False, artist__isnull=True, label__isnull=True)
                    | Q(promoter__isnull=True, artist__isnull=False, label__isnull=True)
                    | Q(promoter__isnull=True, artist__isnull=True, label__isnull=False)
                ),
                name="presenter_exactly_one",
            )
        ]

    @property
    def entity(self):
        return self.promoter or self.artist or self.label

    def clean(self):
        if sum(x is not None for x in (self.promoter, self.artist, self.label)) != 1:
            raise ValidationError("Choose exactly one promoter, artist or label.")
