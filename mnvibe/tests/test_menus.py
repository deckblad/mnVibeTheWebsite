"""The top menu, log out, and the account settings menu."""

import pytest
from django.urls import reverse
from django.utils import timezone

pytestmark = pytest.mark.django_db


def test_log_out_is_a_button_that_posts_and_shows_the_log_in_page(client, staff):
    page = client.get(reverse("home")).content.decode()
    assert f'<form method="post" action="{reverse("account_logout")}" class="inline">' in page
    assert '<button type="submit" class="link">Log out</button>' in page
    response = client.post(reverse("account_logout"))
    assert response.status_code == 302 and response.url == reverse("account_login")
    assert "_auth_user_id" not in client.session


def menu(page, name):
    return page.split(f'aria-label="{name}"')[1].split("</nav>")[0]


def test_the_glass_glows_green_on_the_home_page_only(client):
    from pathlib import Path

    from django.conf import settings

    assert '<a href="/" class="logo" aria-current="page">' in client.get(reverse("home")).content.decode()
    assert 'class="logo">' in client.get(reverse("shows")).content.decode()
    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    css = (static / "css/site.css").read_text(encoding="utf-8")
    assert '.logo[aria-current="page"]::before { opacity: 1; }' in css
    # Clicked, it strikes like the main menu's underline.
    assert '.logo.bloom[aria-current="page"]::after { animation: tube-strike 0.67s linear both; }' in css
    assert 'link?.matches("header .logo")' in (static / "js/bloom.js").read_text(encoding="utf-8")
    js = (static / "js/pages.js").read_text()
    assert 'const logo = document.querySelector("header .logo"), home = doc.querySelector("header .logo")?.getAttribute("aria-current");' in js


def test_main_menu_has_the_sections_and_the_logo_is_home(client):
    page = client.get(reverse("home")).content.decode()
    main = menu(page, "Main menu")
    assert main.index(">Shows<") < main.index(">Performances<") < main.index(">Releases<") < main.index(">Stuff<")
    assert ">Home<" not in page
    header = page.split("<header>")[1].split("</header>")[0]
    wrappers = '<span class="fl-x"><span class="fl-y"><span class="fl-z"><span class="fl-yaw"><span class="fl-roll">'
    assert header.lstrip().startswith(f'<p>{wrappers}<a href="/" class="logo" aria-current="page"><img ') and 'alt="mnVibe home"' in header
    footer = menu(page, "Footer menu")
    assert footer.index(">Artists<") < footer.index(">Labels<") < footer.index(">Promoters<")         < footer.index(">Venues<") < footer.index(">RSS<")
    assert ">Artists<" not in main


def test_account_and_log_out_are_in_the_account_menu(client, staff):
    page = client.get(reverse("home")).content.decode()
    account = menu(page, "Account menu")
    assert account.index('<a href="/account/profile">Account</a>') < account.index(">Log out<")
    assert ">My page<" not in page and ">Account<" not in menu(page, "Main menu")
    footer = page.split("<footer>")[1]
    assert ">Account<" not in footer and ">Log out<" not in footer
    client.logout()
    page = client.get(reverse("home")).content.decode()
    account = menu(page, "Account menu")
    assert ">Account<" not in page and account.index(">Log in<") < account.index(">Sign up<")
    assert ">Log in<" not in page.split("<footer>")[1]


def test_account_menu_folds_into_a_menu_button():
    """menu.js adds the three-line button that opens the Account menu; the links stay in the page."""
    from pathlib import Path

    from django.conf import settings

    js = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/menu.js").read_text()
    assert 'aria-label="Account menu"' in js or '"aria-label", "Account menu"' in js
    assert '"aria-expanded"' in js and '"aria-controls"' in js and "Escape" in js


def test_no_badge_when_nothing_is_waiting(client, staff):
    assert "data-waiting" not in client.get(reverse("home")).content.decode()
    client.logout()
    assert "data-waiting" not in client.get(reverse("home")).content.decode()


def test_pages_load_the_menu_script(client):
    assert "js/menu.js" in client.get(reverse("home")).content.decode()


def test_header_dots_move_only_when_motion_is_welcome():
    """header-fx.js draws the moving dots behind the fade, and leaves the still dots for reduced motion."""
    from pathlib import Path

    from django.conf import settings

    js = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/header-fx.js").read_text()
    assert "prefers-reduced-motion: no-preference" in js and "webglcontextlost" in js
    assert "header.append(canvas)" in js  # never first: the logo's rule is header > p:first-child


def test_header_motion_carries_on_across_pages():
    """The rotozoom runs on the clock (so the next page picks up where the last left off); the stripe loops in 15s."""
    from pathlib import Path

    from django.conf import settings

    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    fx = (static / "js/header-fx.js").read_text()
    assert "performance.timeOrigin + ms" in fx
    # zoom 50% further in, on a slow sine; the turn's speed drifts on waves of its own and reverses
    assert "ZOOM_SWING * Math.sin(t * 0.6)" in fx and "ZOOM_IN = 1 / (3 * 1.2 * 1.5)" in fx
    assert "const spin = 0.15 * t - 0.6 / 0.13 * Math.cos(0.13 * t)" in fx
    css = (static / "css/site.css").read_text()
    assert "stripe-slide 15s linear var(--stripe-at, 0s) infinite" in css
    # it slides as a whole strip (translate, no repaints), clipped at the window's sides by .site-top
    assert "@keyframes stripe-slide { to { translate: 160vw 0; } }" in css and "width: 320vw; height: 26px;" in css
    assert ".site-top { position: sticky; top: 0; z-index: 40; overflow-x: clip; }" in css
    # the stripe glows: a whiter core, and its own colors fading out 10px above and below
    assert "bottom: -10px;" in css and "rgb(255 255 255 / 0.55) 13px" in css and "#000 10px, #000 16px" in css
    # the menu's and tabs' green underline is lit too, a rounded line glowing all round: softly at rest, the stripe's full glow when clicked
    assert ":is(.main-menu, nav.tabs, ul.pager) a[aria-current]::before" in css and "--g: 5px; --k: 0.52;" in css
    assert "height: 3px; border-radius: 1.5px;" in css  # rounded ends, the glow all round
    # like a fluorescent tube: a single white flash settling to green when selected, a quick fade when deselected;
    # only with motion (the media query; bloom.js marks nothing for members with motion graphics off)
    motion = css[css.index("Like a fluorescent tube"):css.index("@keyframes tube-strike")]
    assert "@media (prefers-reduced-motion: no-preference)" in motion
    for anim in ("tube-strike 0.67s", "tube-warm 0.67s", "tube-off 0.35s"):
        assert anim in motion, anim
    bloom = (static / "js/bloom.js").read_text()
    assert 'classList.add("unbloom")' in bloom and "[rel=prev], [rel=next]" in bloom and 'if (document.documentElement.classList.contains("no-motion")) return;' in bloom
    assert "line-bloom" not in css  # page numbers are lit the same way


def test_pages_cross_fade_with_the_header_held_still(client):
    """Cross-document view transitions (off for reduced motion); the stripe's clock is set before the first paint."""
    from pathlib import Path

    from django.conf import settings

    static = Path(settings.BASE_DIR) / "mnvibe/core/static/css"
    transitions = (static / "page-transitions.css").read_text()
    assert "@media (prefers-reduced-motion: no-preference) {\n  @view-transition { navigation: auto; }" in transitions
    assert "::view-transition-old(root), ::view-transition-new(root) { animation-timing-function: cubic-bezier(0, 0.55, 0.45, 1); }" in transitions
    assert ".site-top { view-transition-name: site-top; }" in (static / "site.css").read_text()
    page = client.get("/").content.decode()
    assert '--stripe-at", -(now % 15000)' in page and page.index("--stripe-at") < page.index("<body>")
    assert "css/page-transitions.css" in page and 'class="no-motion"' not in page  # visitors get motion
    assert 'navigation.activation.navigationType === "traverse") e.viewTransition.skipTransition()' in page  # Back/Forward


def test_members_choose_their_motion_graphics(client, staff):
    """Account > Profile "Motion graphics": Normal by default; Off marks every page no-motion (no header animation,
    glow or page transitions); Hard Mode loads css/hard-motion.css (its effects aren't tested: it's meant to be
    destructive)."""
    from pathlib import Path

    from django.conf import settings

    client.force_login(staff)
    profile = client.get("/account/profile").content.decode()
    assert "Motion graphics" in profile and staff.motion == "normal"
    for value in ("hard", "normal", "off"):
        assert f'name="motion" value="{value}"' in profile
    assert 'value="normal" checked' in profile
    assert client.post("/account/profile", {"motion": "off"})["Location"] == "/account/profile"
    staff.refresh_from_db()
    page = client.get("/").content.decode()
    assert staff.motion == "off" and '<html lang="en" class="no-motion" style=' in page
    assert '<link rel="stylesheet" href="/static/css/page-transitions.css' not in page
    client.post("/account/profile", {"motion": "hard"})
    staff.refresh_from_db()
    page = client.get("/").content.decode()
    assert staff.motion == "hard" and '<html lang="en" class="hard-motion" style=' in page
    assert '<link rel="stylesheet" href="/static/css/hard-motion.css' in page
    assert '<link rel="stylesheet" href="/static/css/page-transitions.css' in page
    client.post("/account/profile", {"motion": "sideways"})  # not a choice: left as it was
    staff.refresh_from_db()
    assert staff.motion == "hard"
    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    assert ".no-motion header::after, html.no-motion:not([data-calming]) .logo { animation: none; }" in (static / "css/site.css").read_text()
    for script in ("js/header-fx.js", "js/bloom.js"):
        assert 'classList.contains("no-motion")' in (static / script).read_text(), script


def test_members_choose_the_beat_bpm(client, staff):
    """Account > Profile "BPM": 210 down to 80 in tens, 130 by default; it sets --beat, which the logo thump and
    Hard Mode's sway run on. Visitors get 130 from site.css."""
    from pathlib import Path

    from django.conf import settings

    client.force_login(staff)
    profile = client.get("/account/profile").content.decode()
    assert staff.bpm == 130 and '<label for="id_bpm">BPM</label>' in profile
    assert profile.index('<option value="210"') < profile.index('<option value="80"') and '<option value="90"' in profile
    assert '<option value="130" selected>' in profile and '<option value="215"' not in profile
    assert profile.index("Motion graphics") < profile.index("id_bpm")
    assert '--beat: calc(60s / 130)' in client.get("/").content.decode()
    client.post("/account/profile", {"motion": "normal", "bpm": "170"})
    staff.refresh_from_db()
    assert staff.bpm == 170 and '--beat: calc(60s / 170)' in client.get("/").content.decode()
    client.post("/account/profile", {"motion": "normal", "bpm": "133"})  # not a choice: left as it was
    staff.refresh_from_db()
    assert staff.bpm == 170
    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text()
    assert ":root { --beat: calc(60s / 130); }" in css and "logo-thump var(--beat) infinite" in css
    assert "0.451s" not in css


def test_motion_choice_saves_in_place(client, staff):
    """Profile's motion/BPM form is saved by js/motion.js in the background: a fetch POST gets a 204 (no page),
    still saves to the account, and every page loads the script with the stylesheets it swaps in."""
    from pathlib import Path

    from django.conf import settings

    client.force_login(staff)
    assert 'class="motion-choice"' in client.get("/account/profile").content.decode()
    answer = client.post("/account/profile", {"motion": "off", "bpm": "170"}, HTTP_X_REQUESTED_WITH="fetch")
    staff.refresh_from_db()
    assert answer.status_code == 204 and staff.motion == "off" and staff.bpm == 170
    page = client.get("/").content.decode()
    assert "js/motion.js" in page and "data-transitions=" in page and "data-hard=" in page
    script = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/motion.js").read_text()
    assert '"X-Requested-With": "fetch"' in script and "form.motion-choice" in script
    # Its stylesheets are found by the exact address the page gives, never by name: on staging and production the
    # names carry a content hash (hard-motion.90eb99f3bf8c.css), and a search by name left Hard Mode stuck on.
    assert "href*=" not in script and "sheet(script.dataset.hard)" in script
    assert "sheet(script.dataset.transitions)" in script


def test_visitors_get_normal_motion(client):
    page = client.get("/").content.decode()
    assert '<html lang="en" data-look="normal 130">' in page  # no motion class
    import re

    # base.html's head script can write a hard-motion link (easing out of Hard Mode): only a real tag counts
    assert not re.search(r'^<link rel="stylesheet" href="/static/css/hard-motion\.css[^"]*">$', page, re.MULTILINE)
    assert '<link rel="stylesheet" href="/static/css/page-transitions.css' in page


def test_account_tabs_sit_in_titled_ocean_cards(client, staff):
    """Each account tab's parts are Ocean cards with a blue h3 title; Security drops its page title."""
    client.force_login(staff)
    cards = {
        "/account/rejected": ["Rejected"],
        "/account/settings/notifications": ["Email"],
        "/account/profile": ["Info", "Preferences"],
    }
    for path, titles in cards.items():
        page = client.get(path).content.decode()
        assert 'class="panel' in page, path
        for title in titles:
            assert f'<section class="block"><h3>{title}</h3>' in page, (path, title)
    security = client.get("/accounts/2fa/").content.decode()
    assert '<h2 class="visually-hidden">Two-Factor Authentication</h2>' in security
    assert security.count('class="block mfa-part"') == 3 and "Authenticator App" in security


def test_the_logo_sits_in_a_glass_capsule(client):
    """The logo's capsule refracts whatever the header shows behind it; logo-glass.js draws the lens map."""
    from pathlib import Path

    from django.conf import settings

    page = client.get(reverse("home")).content.decode()
    header = page.split("<header>")[1].split("</header>")[0]
    assert '<filter id="logo-lens"' in header and "feDisplacementMap" in header and "logo-glass.js" in page
    assert "img/glass-reflection.webp" in page  # the photo the glass reflects
    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    assert "backdrop-filter: url(#logo-lens)" in (static / "css/site.css").read_text()
    script = (static / "js/logo-glass.js").read_text()
    assert 'classList.contains("no-motion")' in script and "prefers-reduced-motion" in script
    # the paint wraps well round the glass and its strokes bow with the glass's current turn
    assert "const EDGE = 0.86" in script and 'getPropertyValue("--float-yaw")' in script and "bend(bow)" in script
    # light on a phone: half-size reflection, nothing drawn out of the window, 30 frames a second on touch screens
    assert "small = w < SMALL;" in script and "if (!seen || small ||" in script  # a phone's glass stays at rest
    assert "const k = small ? 0.5 : 1;" in script and "observe(glass)" in script and 'matchMedia("(pointer: coarse)")' in script
    fx = (static / "js/header-fx.js").read_text()
    assert "observe(canvas);\n  const touch" in fx and "(touch.matches && ms - shown < 30)" in fx


def test_the_glass_floats_posed_in_3d_with_its_shadow_behind_the_stripe(client):
    """The glass is posed in 3D and floats; its shadow is its own box, behind the stripe; Off stops the float."""
    from pathlib import Path

    from django.conf import settings

    header = client.get(reverse("home")).content.decode().split("<header>")[1].split("</header>")[0]
    wrap = '<span class="fl-x"><span class="fl-y"><span class="fl-z"><span class="fl-yaw"><span class="fl-roll">'
    assert f'<p>{wrap}<a href="/" class="logo" aria-current="page">' in header
    assert f'<span class="logo-shadow" aria-hidden="true">{wrap}</span></span></span></span></span></span>' in header
    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    css = (static / "css/site.css").read_text()
    # each wrapper a plain transform (the graphics chip animates it, nothing restyles), with the float's periods
    assert ".fl-yaw { transform: perspective(700px) rotateY(16deg); }" in css and ".fl-roll { transform: rotate(-5deg); }" in css
    for name, period in (("x", "11s"), ("y", "7s"), ("z", "9s"), ("yaw", "13s"), ("roll", "15.5s")):
        assert f".fl-{name} {{ animation: fl-{name} {period} infinite ease-in-out; }}" in css
    assert "header > p:first-child { position: relative; z-index: 2; }" in css and "header::after { z-index: 1; }" in css
    assert "html.no-motion:not([data-calming]) :is(.fl-x, .fl-y, .fl-z, .fl-yaw, .fl-roll),\n" in css
    assert "html.no-motion:not([data-calming]) .logo-shadow .fl-roll::before { animation: none; }" in css
    # Hard Mode floats the holder with its bigger turns, the wrappers still; one clock for both (header-fx.js)
    hard = (static / "css/hard-motion.css").read_text()
    assert "perspective(700px)\n      rotateY(calc(16deg" in hard and "rotate(calc(-5deg" in hard and "animation: float-x 11s" in hard
    assert ":is(.fl-x, .fl-y, .fl-z, .fl-yaw, .fl-roll) { animation: none; transform: none; }" in hard
    fx = (static / "js/header-fx.js").read_text()
    assert "inStep(); // the wrappers' float, carrying on from Hard Mode's" in fx and "inStepSoon();" in fx
    assert "calmed = wrappers.map((el) => el.animate(" in fx  # Off: each wrapper glides to its still place
    # Switched to Off, the logo eases still for a second (data-calming), then the attribute goes and Off stops it.
    js = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/header-fx.js").read_text()
    assert "const CALM = 1000;" in js and "delete root.dataset.calming;" in js and "else unsettle();" in js


def test_the_color_squares_end_in_black_then_white():
    from pathlib import Path

    from django.conf import settings

    svg = (Path(settings.BASE_DIR) / "mnvibe/core/static/img/glyph-title.svg").read_text()
    assert 'fill="#000" stroke="#6b7180"' in svg and svg.index('fill="#000"') < svg.index('fill="#fff"')


def test_the_color_square_line_ends_the_footer():
    from pathlib import Path

    from django.conf import settings

    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text()
    assert ".swatch-line { flex: 0 0 100%;" in css and ".swatch-line::before { content: \"\";" in css
    assert "main::after" not in css


def test_the_tagline_sits_after_the_color_squares(client):
    from mnvibe.core.models import Tagline

    Tagline.objects.create(text="Bass in the cold")
    page = client.get(reverse("home")).content.decode()
    assert '<div class="swatch-line"><p>Bass in the cold</p></div>' in page


def test_pages_load_the_header_effect(client):
    page = client.get(reverse("home")).content.decode()
    assert "js/header-fx.js" in page and 'data-tile="/static/img/hot-dog.svg' in page


def test_header_hot_dogs_are_static_files():
    """The moving header's tile and the still header's pattern are both served from img/."""
    from django.contrib.staticfiles import finders

    assert finders.find("img/hot-dog.svg") and finders.find("img/header-hot-dogs.svg")


def test_pages_have_the_truchet_floor(client):
    """Every page has the arcs floor (its mask a static file) and the script that slides it, not the old scanlines."""
    from django.contrib.staticfiles import finders

    page = client.get(reverse("home")).content.decode()
    assert '<div class="bg-arcs" aria-hidden="true"></div>' in page and "js/bg-floor.js" in page
    assert "bg-scanlines" not in page and finders.find("img/bg-arcs.svg")


def test_the_floor_holds_still_without_motion():
    """bg-floor.js only slides the floor when motion is welcome: never for motion Off or reduced motion."""
    from pathlib import Path

    from django.conf import settings

    js = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/bg-floor.js").read_text()
    assert "prefers-reduced-motion: reduce" in js and 'classList.contains("no-motion")' in js
    assert "room > 0 && !still() ?" in js  # no slide while still
    assert "(still() ? 0 :" in js  # and no flight


def test_the_floor_is_drawn_with_webgl_and_falls_back_to_css(client):
    """bg-floor.js draws the floor on one canvas with a shader (no masks to redo as it moves); without WebGL the
    masked CSS floor stays, still."""
    from pathlib import Path

    from django.conf import settings

    page = client.get(reverse("home")).content.decode()
    assert "js/bg-floor.js" in page and 'data-tile="/static/img/bg-arcs.svg' in page
    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    js = (static / "js/bg-floor.js").read_text()
    assert 'getContext("webgl"' in js and "if (!gl) return; // site.css's floor, still" in js
    assert 'const TILT = "rotateZ(3deg) perspective(880px) rotateX(46deg) rotateY(6deg)";' in js
    assert "gl.LINEAR_MIPMAP_LINEAR" in js and 'floor.classList.add("gl")' in js
    assert "if (count || look !== shown)" in js  # drawn again only when something's moved
    css = (static / "css/site.css").read_text()
    assert "mask: url(\"../img/bg-arcs.svg\") repeat" in css  # the fallback
    assert ".bg-arcs.gl { inset: auto 0 0; height: 100lvh; background: none; mask: none; transform: none; }" in css
    # A phone's address bar coming and going doesn't resize the floor or change its slide.
    assert "const room = root.scrollHeight - vh;" in js
    assert "canvas.clientWidth !== vw || canvas.clientHeight !== vh" in js


def test_account_menu_order_for_staff(client, staff):
    account = menu(client.get("/").content.decode(), "Account menu")
    assert (account.index(">Account<") < account.index(">Moderation (") < account.index('<a href="/admin/">Back office</a>')
            < account.index(">Log out<"))
    tabs = client.get("/account/profile").content.decode().split('aria-label="Account settings"')[1].split("</nav>")[0]
    assert "Back office" not in tabs


def test_no_back_office_link_for_members(client):
    from .helpers import member

    client.force_login(member("ann"))
    assert "Back office" not in client.get("/").content.decode()


def test_search_box_is_in_the_header(client):
    page = client.get("/").content.decode()
    header = page.split("<header>")[1].split("</header>")[0]
    assert 'role="search"' in header and 'name="keys"' in header
    assert 'role="search"' not in page.split("<footer>")[1]


def test_the_main_menu_marks_the_current_section(client):
    from mnvibe.core.models import Status
    from mnvibe.events.models import Event
    from mnvibe.releases.models import Release

    def current(url):
        return [a for a in menu(client.get(url).content.decode(), "Main menu").split("<li>") if "aria-current" in a]

    assert current("/") == []
    shows = current(Event.objects.create(title="Party", status=Status.PUBLISHED, starts_at=timezone.now()).get_absolute_url())
    assert len(shows) == 1 and 'aria-current="true"' in shows[0] and ">Shows<" in shows[0]
    assert 'aria-current="page"' in current("/shows")[0]
    mix = Release.objects.create(title="Set", kind=Release.Kind.PERFORMANCE, status=Status.PUBLISHED)
    on_mix = current(mix.get_absolute_url())
    assert len(on_mix) == 1 and ">Performances<" in on_mix[0] and 'aria-current="true"' in on_mix[0]
    assert ">Stuff<" in current("/articles")[0]



def test_pages_load_the_bloom_script(client):
    """bloom.js picks what glows: only the menu, tab or page link the visitor clicked."""
    assert "js/bloom.js" in client.get(reverse("home")).content.decode()


def test_only_a_tables_first_row_sits_tight_to_the_top():
    """In panels, the table's first row loses its top padding, not the first row of the body after a header row."""
    from pathlib import Path

    from django.conf import settings

    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text()
    assert ".panel table > :is(thead, tbody):not(thead ~ *, tbody ~ *) > tr:first-child > :is(th, td) { padding-top: 0; }" in css
    assert ".panel table tr:first-child" not in css


def test_the_header_is_a_drawer_that_scrolls_away_and_back():
    """menu.js slides the header and main menu up as the page scrolls down and back out as it scrolls up, staying
    where the scrolling leaves it; it stays out for jumps, the open account menu and keyboard focus."""
    from pathlib import Path

    from django.conf import settings

    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    menu = (static / "js/menu.js").read_text()
    # where it is comes from how far the page has moved since it turned, so fractional scroll steps can't creep it
    assert "set(Math.min(Math.max(at + y - from, 0), most(), y));" in menu and "const TURN = 6;" in menu
    assert "settle" not in menu  # it stays where the scrolling leaves it
    # only keyboard focus in the header keeps it out, not a tap
    assert "(keys && top.contains(document.activeElement))" in menu and ":focus-visible" not in menu
    assert 'addEventListener("hashchange", () => show(800));' in menu
    assert ".site-top.drawer-slide { transition: translate 0.2s ease-out; }" in (static / "css/site.css").read_text()
    # its position goes on the toasts only: on the page's root it restyled every element on every scroll step
    assert 'toasts.style.setProperty("--drawer"' in menu and 'root.style.setProperty("--drawer"' not in menu
    assert 'region.style.setProperty("--drawer"' in (static / "js/toast.js").read_text()


def test_pages_swap_below_the_header_so_it_never_reloads(client, staff):
    """pages.js fetches the next page and swaps in <main> and the footer, bringing the header's page-specific parts
    over; some pages load in full (account pages, the edit forms, Profile's form, a change of look or sign-in)."""
    from pathlib import Path

    from django.conf import settings

    static = Path(settings.BASE_DIR) / "mnvibe"
    page = client.get("/").content.decode()
    assert page.index("js/menu.js") < page.index("js/pages.js")  # menu.js's double-send guard runs first
    assert 'data-look="normal 130"' in page and '<main id="main">' in page
    pages = (static / "core/static/js/pages.js").read_text()
    assert r"const SKIP = /^\/(accounts|admin|tinymce|files)\/|\.[a-z0-9]{2,5}$/i;" in pages
    assert 'doc.querySelector(\'meta[name="mnv-full-load"]\')' in pages and "shell(doc) !== here" in pages
    assert 'new CustomEvent("mnv:page", { detail: { history: scroll != null, stay: Boolean(stay), menu: { was, now } } })' in pages
    # Back and Forward light the main menu's new current item, as a click does
    bloom = (static / "core/static/js/bloom.js").read_text()
    assert 'clicked = { group: "menu", href: moved.now, was: moved.was };' in bloom
    assert '<meta name="mnv-full-load" content="yes">' in (static / "templates/editing/scripts.html").read_text()
    client.force_login(staff)
    assert '<form method="post" class="motion-choice" data-full' in client.get("/account/profile").content.decode()
    # page scripts set up again after each swap, and the header's own scripts refresh their page-specific parts
    for script in ("accounts/static/accounts/notifications.js", "moderation/static/moderation/bulk.js",
                   "releases/static/releases/player.js", "core/static/js/bloom.js", "core/static/js/menu.js"):
        assert 'document.addEventListener("mnv:page", ' in (static / script).read_text(), script


def test_account_menu_fades_in_and_out_unless_motion_is_off():
    """menu.js shows the list with .shown and hides it once the fade is over; the fade is off without motion."""
    from pathlib import Path

    from django.conf import settings

    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    js = (static / "js/menu.js").read_text()
    css = (static / "css/site.css").read_text()
    assert 'list.classList.add("shown")' in js and "hiding = setTimeout(() => { list.hidden = true; }, fade)" in js
    assert "html:not(.no-motion) .has-toggle > ul { transition: opacity 0.2s cubic-bezier(0, 0.55, 0.45, 1); }" in css


def test_coordinates_glitch_only_when_motion_is_welcome():
    from pathlib import Path

    from django.conf import settings

    js = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/header-fx.js").read_text(encoding="utf-8")
    glitch = js[js.index('document.querySelector(".sys-id")'):]
    assert 'classList.contains("no-motion")' in glitch and "prefers-reduced-motion: reduce" in glitch
    assert "  glitch(); // the header persists" in glitch  # once as the header loads
    assert "setTimeout" not in glitch  # and not again later


def test_messages_are_toasts_over_the_page(client, staff):
    """Messages after an action float over the page as toasts (nothing moves): problems stay until closed, as alerts."""
    from pathlib import Path

    from django.conf import settings

    client.force_login(staff)
    page = client.post("/account/profile", {"motion": "normal", "bpm": "130"}, follow=True).content.decode()
    assert '<div role="status" class="toasts">' in page and "js/toast.js" in page
    assert '<div class="toast success"><div>Saved.</div></div>' in page
    page = client.post("/moderation/", {"action": ""}, follow=True).content.decode()
    assert '<div class="toast error" role="alert"><div>Choose an action first.</div></div>' in page
    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    css = (static / "css/site.css").read_text()
    js = (static / "js/toast.js").read_text()
    assert ".toasts { position: fixed;" in css
    assert 'toast.matches(".error, .warning") || toast.querySelector("a")' in js  # these stay until closed
    assert 'setAttribute("aria-label", "Close")' in js
    assert '"mnv:toast"' in (static / "js/motion.js").read_text()  # "Saved." for the form saved in place


def test_the_racers_ride_the_tiles_four_endless_paths():
    """bg-floor.js's grid is the tile's (scripts/truchet_tile.py made both): four endless paths, all side to side."""
    import importlib.util
    import re
    from pathlib import Path

    from django.conf import settings

    base = Path(settings.BASE_DIR)
    spec = importlib.util.spec_from_file_location("truchet_tile", base / "scripts/truchet_tile.py")
    tile = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tile)
    js = (base / "mnvibe/core/static/js/bg-floor.js").read_text()
    grid = re.search(r'const GRID = "([ab]+)";', js).group(1)
    assert grid == tile.grid(tile.SEED, rotate=tile.ROTATE)
    assert (base / "mnvibe/core/static/img/bg-arcs.svg").read_text() == tile.svg(grid)
    endless = [moved for _, moved in tile.paths(grid) if moved != (0, 0)]
    assert len(endless) == 4 and all(dy == 0 for _, dy in endless)  # one a racer, each across the floor
    assert "TILE = 320;" in js and "const racing = !reduce.matches && paths.length > 0" in js  # none for reduced motion
    # Half speed, long tails, drawn as smooth lines blending width, strength and color between their points.
    assert "SPEED = 325, TAIL = 210," in js
    assert "hue = mix(hues[r * ${DOTS} + j], hues[r * ${DOTS} + j + 1], h)" in js
    # Out of sight a few seconds, they come back out of sight but heading into it; the floor repeats to the sides, and
    # its far end fades into fog up to the horizon.
    assert "const AWAY = 3, ENTER = [0.5, 2.5];" in js and "none of it in sight yet, tail too" in js
    assert "if (p.y < 0.) { gl_FragColor = vec4(haze" in js and "p.x > plane.x" not in js


def test_rotozoom_starts_again_from_still_after_off():
    """Back from Off, the rotozoom turns and drifts on from its still place, shifted off the clock (kept for the
    session), instead of catching up with the clock and spinning many turns."""
    from pathlib import Path

    from django.conf import settings

    js = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/header-fx.js").read_text()
    assert "const resuming = calm >= 1 && calmTurn >= 1 && !off();" in js
    assert "angle = turnTo = BASE_ANGLE;" in js and 'sessionStorage.setItem("roto-shift"' in js
    assert "let angle = BASE_ANGLE + spin + spun + shift.turn;" in js


def test_the_debug_panel_switches_each_moving_part(client):
    """?fx opens a debug panel for the browser session: a frame counter and a switch for each moving part."""
    from pathlib import Path

    from django.conf import settings

    page = client.get(reverse("home")).content.decode()
    assert 'sessionStorage.setItem("mnv-debug", "1")' in page and 'classList.add("fx-no-" + n)' in page
    assert "js/debug-fx.js" in page
    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    panel = (static / "js/debug-fx.js").read_text()
    assert '["roto", "Rotozoom"]' in panel and '["drawer", "Header drawer"]' in panel and "fps" in panel
    assert 'new CustomEvent("mnv:fx")' in panel
    css = (static / "css/site.css").read_text()
    for rule in (".fx-no-lens header .logo", ".fx-no-thump header .logo", ".fx-no-float", ".fx-no-stripe header::after",
                 ".fx-no-arcs .bg-arcs", ".fx-panel {"):
        assert rule in css
    for script, name in (("header-fx", "roto"), ("logo-glass", "glass"), ("bg-floor", "racers"), ("menu", "drawer")):
        text = (static / f"js/{script}.js").read_text()
        assert f'contains("fx-no-{name}")' in text and '"mnv:fx"' in text
    assert 'root.classList.contains("fx-no-floor")' in (static / "js/bg-floor.js").read_text()


def test_full_width_bands_are_the_windows_width_so_phones_cant_zoom_out_past_the_page():
    """A box reaching 100vmax past the page made phones lay the page out three times wider (v0.45.0's footer
    shadow). Bands sized with 100cqw stop at the window's edges."""
    import re
    from pathlib import Path

    from django.conf import settings

    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text()
    assert not re.search(r"(left|right):\s*-100vmax", css)
    assert "footer::before { content: \"\"; position: absolute; left: calc(50% - 50cqw); width: 100cqw;" in css
