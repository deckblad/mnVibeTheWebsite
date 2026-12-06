"""Static files survive collectstatic."""

import re
from pathlib import Path

CSS = Path(__file__).resolve().parent.parent / "core" / "static" / "css" / "site.css"


def test_inline_svgs_hold_no_url_for_collectstatic_to_rewrite():
    """The manifest storage rewrites every url(...) in CSS, even inside a data: URI,
    which breaks the rule; inside one, write url( as u%72l(."""
    for uri in re.findall(r'url\("(data:[^"]*)"\)', CSS.read_text(encoding="utf-8")):
        assert "url(" not in uri, uri[:80]
