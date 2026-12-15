"""Shows (events), their lineups and presenters, and recurring series."""

from django.contrib.contenttypes.fields import GenericRelation
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Case, Exists, F, OuterRef, Q, Subquery, When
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
    """A repeating show, e.g. "every 2nd Saturday until June".

    Public page: /show/<slug>, listing its dates. Each date is a real
    :class:`Event` (see :mod:`mnvibe.events.series` for how dates are made,
    edited and timed).
    """

    url_prefix = "show"

    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=100, unique=True)
    rrule = models.CharField(
        max_length=500, help_text='iCalendar rule, e.g. "FREQ=MONTHLY;BYDAY=+2SA". Built by the form.'
    )
    first_start = models.DateTimeField(help_text="Start of the date the current rule counts from.")
    #: Clock-time length (10pm-2am is 4 hours, even the night the clocks change).
    duration = models.DurationField()
    until = models.DateField(help_text="Last possible date.")
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        verbose_name_plural = "event series"

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return f"/show/{self.slug}"

    def describe(self):
        from .series import describe, wall

        return describe(self.rrule, wall(self.first_start).date())

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugs.slugify(self.title, self.url_prefix) or "untitled"
            self.slug = slugs.unique_slug(base, lambda c: show_slug_taken(c, series=self))
        super().save(*args, **kwargs)


def show_slug_taken(candidate: str, *, event=None, series=None) -> bool:
    """Shows and series share /show/<slug>."""
    from mnvibe.core.models import RESERVED_SLUGS

    if candidate in RESERVED_SLUGS:
        return True
    events = Event.objects.filter(slug=candidate)
    if event is not None and event.pk:
        events = events.exclude(pk=event.pk)
    all_series = EventSeries.objects.filter(slug=candidate)
    if series is not None and series.pk:
        all_series = all_series.exclude(pk=series.pk)
    return events.exists() or all_series.exists()


class EventQuerySet(PublishedQuerySet):
    """Public show lists. A show counts as upcoming until it has ended."""

    def dated(self):
        return self.published().filter(starts_at__isnull=False).annotate(
            finishes_at=Coalesce("ends_at", "starts_at")
        )

    def upcoming(self):
        return self.dated().filter(finishes_at__gte=timezone.now()).order_by("starts_at", "pk")

    def just_announced(self):
        """Shows that haven't ended, most recently announced first. A repeating show is listed once, as its next
        date (of those in this queryset, so filter by date or genre first), and counts from when its first date was published: the dates it adds by itself
        later aren't news."""
        upcoming = self.upcoming()
        sooner = upcoming.filter(series=OuterRef("series")).filter(
            Q(starts_at__lt=OuterRef("starts_at")) | Q(starts_at=OuterRef("starts_at"), pk__lt=OuterRef("pk")))
        first = Event.objects.dated().filter(series=OuterRef("series")).order_by(F("published_at").asc(nulls_last=True))
        return upcoming.exclude(Exists(sooner)).annotate(announced_at=Case(
            When(series__isnull=True, then=F("published_at")), default=Subquery(first.values("published_at")[:1]),
        )).order_by(F("announced_at").desc(nulls_last=True), "-pk")

    def newest_first(self):
        return self.dated().order_by("-starts_at", "-pk")

    def for_list(self):
        """Everything a list row shows, fetched in a few queries."""
        return self.select_related("venue", "series").prefetch_related(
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
    #: The series slot this show was made for (a date). Kept when the show
    #: is edited or moved on its own, so the slot isn't filled twice.
    series_date = models.DateField(null=True, blank=True)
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

    def slug_taken(self, candidate: str) -> bool:
        return show_slug_taken(candidate, event=self)

    def dated_slug(self) -> str:
        """A series date's own address, e.g. "second-saturdays-2027-01-09"."""
        local_day = timezone.localtime(self.starts_at).date().isoformat()
        base = slugs.slugify(f"{self.title} {local_day}", self.url_prefix)
        return slugs.unique_slug(base, self.slug_taken)

    def default_slug(self) -> str:
        return self.dated_slug() if self.series_id and self.starts_at else super().default_slug()

    def save(self, *args, **kwargs):
        if not self.slug and self.series_id and self.starts_at:
            self.slug = self.dated_slug()
        super().save(*args, **kwargs)

    @property
    def follows_series(self) -> bool:
        """A series date nobody has edited on its own: it has no page of its
        own and links to the series page."""
        return bool(self.series_id) and not self.detached_from_series

    def get_absolute_url(self):
        return self.series.get_absolute_url() if self.follows_series else self.own_url()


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
