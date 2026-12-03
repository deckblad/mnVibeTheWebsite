"""Old URLs that now live somewhere else."""

from django.db import models


class LegacyPath(models.Model):
    """A permanent (301) redirect from an old URL.

    Content URLs (/artist/foo, /show/bar) are served directly and need no row
    here. This table covers the rest: Drupal's /node/<nid> and
    /taxonomy/term/<tid> paths, renamed pages, and re-slugged items.
    Anything not found here, and not matched by a prefix rule in the
    middleware, gets the ordinary 404.
    """

    path = models.CharField(max_length=500, unique=True, help_text="Old path, starting with /.")
    target = models.CharField(max_length=500, help_text="New path.")
    note = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return f"{self.path} -> {self.target}"
