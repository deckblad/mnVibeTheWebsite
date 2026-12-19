"""Static file storage for dev: addresses change when a file changes.

Dev's server sends static files without caching instructions, so browsers
keep reusing old copies for a while after a file is edited. Adding the
file's modification time (?v=1733280615) gives each edit a new address.
Fonts keep their plain address, so the preloads match site.css's.
Staging and production use content-hashed names instead (see settings).
"""

import os

from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage


class DevStaticStorage(StaticFilesStorage):
    def url(self, name):
        url = super().url(name)
        if name.endswith(".woff2"):
            # Never edited, and preloaded (base.html): the same address as site.css asks for them by.
            return url
        path = finders.find(name)
        if isinstance(path, str) and os.path.exists(path):
            url += f"?v={int(os.path.getmtime(path))}"
        return url
