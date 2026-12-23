# Architecture

mnVibe is a server-rendered Django application backed by PostgreSQL, run with
Docker Compose behind Caddy. It is deliberately boring: every piece is a
widely used open-source component with good documentation.

## Components

```
            Internet
               │ 80/443
               │ (optionally via Cloudflare Tunnel)
        ┌──────▼──────┐   static files, uploaded media,
        │    Caddy    │   automatic HTTPS (uploads served under /files/)
        └──────┬──────┘
               │ :8000
        ┌──────▼──────┐        ┌──────────────┐
        │ web (Django │        │ worker       │  picture resizing,
        │  + gunicorn)│        │ (db_worker)  │  audio waveforms
        └──────┬──────┘        └──────┬───────┘
               │               ┌──────┴───────┐
               │               │ scheduler    │  hourly: next dates of
               │               │              │  repeating shows, abandoned
               │               └──────┬───────┘  uploads, daily queue email
        ┌──────▼──────────────────────▼──┐
        │ PostgreSQL 17                  │  data, full-text search,
        │                                │  background job queue
        └────────────────────────────────┘
```

| Concern | Choice | Why |
|---|---|---|
| Framework | Django 5.2 LTS | Admin, auth, ORM, forms, feeds and sitemaps built in |
| Database | PostgreSQL 17 | Relational content; built-in full-text search |
| Background jobs | `django-tasks` (database backend) | Postgres-backed queue, so no Redis |
| Accounts | `django-allauth` | Registration, email verification, password reset |
| Web server | Caddy 2 | Automatic TLS, simple config, serves files |
| Rich text editor | TinyMCE 7 via `django-tinymce` | Familiar editor, self-hosted (no Tiny Cloud), GPL-compatible. Its toolbar offers only what the sanitizer keeps; links stay as typed (`relative_urls` off, so `/account/apply` isn't rewritten relative to the edit page) |
| HTML sanitizing | `nh3` | Rich-text fields are cleaned on save to the same tags the toolbar offers |
| Recurrence | RFC 5545 RRULE via `python-dateutil`, worked out in Minneapolis clock time | The iCalendar standard. Daylight saving and leap years handled; see `mnvibe/events/series.py` |
| Audio player | wavesurfer.js + BBC audiowaveform | Waveforms drawn once on the server; see [audio.md](audio.md) |
| Venue maps | Google Maps Embed API | Google finds the place from the name and address; no coordinates stored. Needs `GOOGLE_MAPS_EMBED_KEY` |
| Packaging | Docker Compose | `git clone`, configure `.env`, `docker compose up` |

## Django apps

| App | Contents |
|---|---|
| `core` | `Publishable` base model (title, slug, status, audit), `Genre`, `Link`, `Tagline`, slug and sort-name helpers, home page, search, thumbnails, waveforms, maps, feeds, sitemap, robots.txt and page metadata (`seo.py`) |
| `accounts` | Custom `User` (display name), roles, notification choices, `Membership` (who owns an item), sign-up, the Account pages and settings |
| `directory` | `Artist`, `Venue`, `Promoter`, `Label` and their A–Z indexes |
| `events` | `Event`, `LineupSlot`, `Presenter`, `EventPrice`, `EventSeries` (repeating shows, `series.py`) |
| `releases` | `Release` (Performance or Release), `ReleaseCredit` |
| `articles` | `Article` (news / "Stuff") |
| `moderation` | `Submission` and `Change`; the review queue at `/moderation/`; held changes to published items; the notification emails |
| `cases` | `Case` and `Message`: support cases between members and staff (Help → Cases at `/help/cases`: a member's own cases, or for staff the cases they work), applications to post, ownership requests, the case emails |
| `editing` | The shared add/edit/delete forms, uploads (`uploads.py`), the picture editor (`images.py`, `ImageEdit`), `Upload` log |
| `legacy` | `LegacyPath` redirects, Drupal password hashers, `import_drupal` and `check_urls` commands |
| `network` | `NetworkLink` ("Link" on the site) and the `/network` page |

See [data-model.md](data-model.md) for fields and relationships.

## Page layout

Every page has the same frame. The **header** holds the logo (the link home), search, and the **account menu** (Account, Moderation, Back office for staff, Log out; or Log in, Sign up) behind a menu button to the right of Search, with a badge for moderators counting what's waiting (`js/menu.js`; without JavaScript the links stay in the header). The logo sits top left and the lat/lon block top right at every width; search and the menu button share a row of their own below, on the right. The logo is its regular size (34.2rem × 0.89) on wide screens and in narrower windows as wide as fits beside the lat/lon block, the same gap either side. It sits in a **glass capsule** (`js/logo-glass.js`, the `#logo-lens` filter in `base.html`): a solid glass rod with half-sphere ends that refracts whatever the header shows behind it (traced through both surfaces, with slight red/blue fringing; `backdrop-filter: url()`, so only Chrome and Edge bend it), reflects a disco-ball photo (`img/glass-reflection.webp`) off its curve, and carries the logo painted well round its outside, centered on its front (its top and bottom rows squeeze as they turn away, its upright strokes bow out to the right as the turned glass would show them, more or less as the glass turns while it floats, and it's shaded by the curve), with raised, lit edges. Behind the header, pink hot dogs turn and zoom (`js/header-fx.js`, WebGL; the zoom swings in and out every 10.5 seconds, and the turn speeds up, slows and reverses on slow waves of its own; timed by the clock so the next page carries on where the last left off; still hot dogs for reduced motion), the logo thumps to a silent beat, 130 BPM unless the member picks another tempo (Account > Profile "BPM", 80 to 210) (the glass bends harder, its reflection rolls and flashes and the paint's highlight turns with each beat); the glass is posed in 3D, rolled 5 degrees counterclockwise with its left end nearer, in front of the stripe with its shadow behind it, and floats slowly under the thump, drifting, nearing and turning on periods of its own, and the orange-to-pink stripe slides right in a 15-second loop, also timed by the clock. Going from page to page, the header never reloads (`js/pages.js`): links and forms fetch the next page in the background and swap in only `<main>` and the footer, bringing over what in the header belongs to the page (the main menu's current item, the account menu and its moderation count, the search box's words), updating the address, title and history, putting the scroll position back on Back and Forward, moving focus to the new content and reading its title out. The content crossfades (a view transition, in browsers that have them; off for less motion). Page scripts set themselves up again on the `mnv:page` event each swap sends. Some pages load in full: the account pages under `/accounts/` (sign-in, sign-up, sign-out), the back office, files and feeds, the edit forms (`<meta name="mnv-full-load">`; TinyMCE), Profile's form (`data-full`: Motion graphics and BPM change the page's `<html>`), and any page that changes the look (`data-look`) or who is signed in. Full page loads still crossfade with the header held (cross-document view transitions). The **main menu** (My Feed, Shows, Media, Stuff, Network) runs just below the header's orange-to-pink stripe. The stripe is lit like a tube of light, a whiter core with its colors glowing above and below; the current main menu item's, tab's and page number's green underlines are rounded and glow all round, softly; like a fluorescent tube, a newly selected one flashes white at the stripe's full glow and settles to green, and the one it replaced fades out quickly (`js/bloom.js`; not with less motion or motion graphics off). The header and main menu sit at the top of the page and scroll away with it (`.site-top`). Toasts sit below them while they're in the window and at the window's top once they've scrolled away (`menu.js` keeps `--top-h`, their height, and `--top-away` on the toasts, how much of them is scrolled away). Hard Mode's bouncing glass keeps bouncing round the window as the page scrolls. The **footer** holds the directory (Artists, Labels, Promoters, Venues), the RSS link and a tagline. Below its title, a page's content sits in a grey notched **content card** (`.content-card`), with the page's tabs in a bar at its top where it has them; the home page and the artist, label, promoter and venue pages have one per section (intro, Shows, Releases). Cards, notices, panels, form sections, the Filter bar, the moderation bar and the Moderation and Account tables are Ocean blue (`--card`), dark enough for the green links (`--link`) to reach 7:1 on them. Main pictures are framed and notched in the content card's edge colors. Shows grouped by day sit in one compact grid two across (`includes/show_cells.html`): a day's heading shares its first show's cell, and runs across both columns when the row's two shows are on the same day. Cards in lists carry their item number (`#18-001293`: the content type's ID, then the item's) in the bottom right corner, and their pictures sit sunken into the card (the card's lit edge turned around). The Artists, Labels, Promoters and Venues lists are cards three across under an A–Z bar (only letters with entries; the current one underlined in green). Every page's content ends with a full-width ruled line ending in the color squares (`img/glyph-title.svg`). Form sections (fieldsets) are cards like the list items: the blue title just above a notched, bevelled panel; a field's own group (a date and time, a set of choices, the Notifications groups) stays plain. Error pages (404, 403, 500, and "Form Expired" for a form sent with an out-of-date security token) use the same frame. A login form sent twice (a password manager submitting as the button is pressed) sends the person on signed in instead of showing Form Expired (`core.views.csrf_failure`), and `menu.js` drops a second copy of any form sent within 3 seconds.

Behind every page lies the **truchet floor** (`.bg-arcs`, `js/bg-floor.js`): smooth arcs (`img/bg-arcs.svg`, made by `scripts/truchet_tile.py`) in a still blue-to-green gradient, tilted away towards the top left into a dark fog, drawn with WebGL on one canvas. It slides up a little as the page scrolls, and small light racers ride its four endless paths. Motion Off or reduced motion holds it still; without WebGL, `site.css` draws the same floor, still.

Messages after an action ("Saved.") are **toasts** over the page (`js/toast.js`): a plain one goes after a few seconds (never while it's pointed at or focused), one with links or a problem stays until it's closed. A detail page's main picture opens full size in a dialog (`js/picture-zoom.js`), and a show's venue button opens the Google map in one (`js/map-dialog.js`); a click outside, Close or Escape shuts them. Adding `?fx` to an address opens the **debug panel** (`js/debug-fx.js`): frames a second, the slowest recent frame, and a switch for each moving part, to find what slows a phone down (for the browser session; closing the panel turns everything back on).

Content pages share one shape: title, the status box (publication status, notes and the Edit link) for those who can edit, then the picture with the most useful facts beside it, each group in a notched panel under its blue heading (`{% panel %}`, `core/templatetags/mnvibe.py`). A wide picture goes full width, with the panels below it.

- **Show:** flyer; **Info** (Presented by, When, Where, Price, Age, Tickets, Genres) and **Lineup**; then **Desc.** and **Links** side by side; **Dates** for a repeating show. A cancelled show says so under its title.
- **Performance / release:** cover (left out when the embed is a video, which takes its place); the player, then **Info** (By, Label, Genres); **Desc.** and **Links**.
- **Genre:** tabs for its **Shows** (`/genre/<slug>`, newest date first), **Performances** (`/genre/<slug>/performances`) and **Releases** (`/genre/<slug>/releases`), each a two-wide list.
- **Article:** byline and date (separated by an orange diamond); picture; the text in a panel.
- **Directory entry:** picture with **Bio.** (artists) or **Desc.** and **Links**; (venues) **Address** with the map; **Shows**, upcoming then past with a NOW line between, and a "More" link to the full list; **Releases**.
- **Network** (`/network`): links to other sites of the scene, each a picture and a name (both linking to the site) with an optional description under the name, alphabetically, three across on wide screens. Entries have no page of their own: each goes straight to its site. Only Admins add, edit and delete them ("Add a link" on the page, and a small grey Edit link on each). The picture and address are required. Every Admin sees every link under Account → Content (as Owner if they added it, otherwise as Admin).
- **Help** (`/help`) and **Submission Guidelines** (`/help/guidelines`; `/guidelines`, its address at launch, redirects there): the site's own pages, kept as articles (`Article.page`) and edited with the article editor (the Edit link on the page). They never show in Stuff, its feed or the sitemap, and an article address of theirs redirects to the page. Submission Guidelines is linked at the top of every add and edit form and above the Add links on Account > Content, and it's the text members accept when they apply to post. Help has tabs: **About** (the Help article), **Submission Guidelines** and, for those signed in, **Cases (N)** (see Support cases below). Their text is written on dev and ships with the code: `manage.py site_pages --save` writes both to `mnvibe/articles/site_pages/` (done before each commit; `scripts/mnv stage` stops if dev's differ from the files), and deploy.sh runs `manage.py site_pages`, which makes the server's two articles match. Edits made on staging or production are replaced on the next deploy; uploaded pictures in their text don't travel (`--save` warns).
- **Home:** the featured article (picture, title, summary and "[read more]"; only one article is featured at a time), then Just Announced (shows that haven't ended, the most recently published first; a repeating show once, as its next date, counted from when it was first published), Releases and Performances (in the same order as on Media). Each ends in a green "[more]" on the right: Just Announced's to Shows, the other two to their rows on Media. Each is a row of cards that scrolls sideways, like Shows' (`js/card-row.js`; with a mouse it can be dragged), the newest ten (Site settings).

The shared pieces live in `templates/includes/` (hero picture, description, links, row thumbnail, genre tags, byline, the NOW line), so each appears the same everywhere. Tab menus use `nav.tabs`.

**Media** (`/media`, `releases/media_list.html`): **Releases**, then **Performances**, each a row of cards that scrolls sideways like Shows' (`js/card-row.js`), newest first, a page at a time (Site settings, items per page), each row paged on its own (`?releases_page=2`, `?performances_page=2`). A row ends in an "Older releases" (or performances) card linking to its next page; as that card nears the row's right edge, `card-row.js` brings those in, in its place. Opened at a later page (without JavaScript), the row starts with a "Newer" card. One Filter panel narrows both rows by genre. The old `/releases` and `/performances` lists redirect to it.

Lists fold their filters into a "Filter" panel, open when a filter is in use: genres. On Shows the genres are always open, in a box titled "Genres".

**Shows** (`/shows`) lists every show in the calendar's grid around a chosen day (today at first), in one row of cards that scrolls sideways, under a calendar (`mnvibe/events/weeks.py`, `includes/show_calendar.html`). The old `/shows_upcoming`, `/shows-past` and `/shows-just-announced` redirect to it: Just Announced is only on the home page.

- The Genres box comes first, as it decides what the calendar shows, then the calendar, both the full width. Genres arrives shut, its green arrow opening it (`filter.js`), and moving around the calendar keeps it as it was left. In every show grid, a day with more than one show starts a new row, its date line running across.
- The bar is the top of the calendar's box, over the days, always showing, the full width: the fold arrow (green, pointing right, turning down as the month opens; its tooltip says Expand or Collapse), Year, Month and Day lists, a Go button, Today and the arrows (7 days at a time while the calendar is shut, a month at a time open, to the month's 1st). The address is `?year=2027&month=2&day=1`. The Day list says how many shows each day has.
- The calendar, in a blue box, shows the chosen day's week, or opened with the fold arrow, its whole month (`show-date.js`; it stays open for the visit, in session storage), in weeks from Monday to Sunday, with each show's flyer on its days. Clicking a day chooses it. A show shorter than a day is only on the day it starts.
- Moving by month or year lands on its first day, so none of its shows are skipped. A day the month doesn't have (February 31st) is its 1st too; `show-date.js` does the same in the Day list as the year or month changes.
- The calendar is always six weeks (from the Monday of the month's first week, the next month's days filling the rest), so open it's always one height. The row holds the grid's shows, past days included, whichever day is chosen, and the genres offered are theirs; longer shows (a day or more) still on when the grid starts come first. Its cards are tall, flyer on top, and a day's heading runs over all its shows.
- The row and the calendar move as one (`show-row.js`): the row opens scrolled to the chosen day (or the next day with shows); as it scrolls, its leftmost day becomes the chosen day, the days in view are lit on the calendar, the calendar shut shows that day's week, and the date lists and the address follow (the address replaced once it stops). A day on the calendar, the arrows and Today scroll the row when it holds that day, and load the page otherwise. The row brings in more only past the calendar's view, and always as far as the next show: going on once the blank card at its end is within a row's width of the view (so it's there before it's reached), as many as fit (or the calendar goes there), going back near its start; months with no shows are passed by, the time between marked by one blank card however long. While there are shows before or after the ones it holds, the cards at its ends are links to them: **Earlier shows** (the month before) at the start and **Later shows** (the month after) at the end, the way on without JavaScript. Past the last show (of the genres ticked) the end card says "No future shows", and before the first a card at the start says "No past shows"; scrolling into that month brings its calendar, which rolls in like a reel (up for later months, down for earlier ones) while the play position slides along to the day, in step with the row. A click into the month next to the ones the row holds brings that month in first, so it all moves once. An orange marker in the row, like today's on the calendar but card-sized, stands at the time now: in the gap before the first show not over yet (its end, or its start with none), so shows on now are right of it; it moves each minute while the row holds today. The Genres panel offers only the genres of the days the calendar shows (open, its six weeks; shut, its week), of all their shows, ticked or not, following it as it moves and folds, plus any already ticked; with any ticked it arrives open and stays open on Back and Forward. Clear sits right of Filter.
- Past days are a darker blue, the chosen day has Reaper's play position: a light blue line down its left edge with an arrow at the top, and today an orange one. The genre filter narrows the flyers and counts too.
- It's links and a plain form, so it works without JavaScript. `data-stay` on them has `pages.js` keep the scroll position and the focus, and put the new address in place of the last one in the browser's history, so Back leaves the calendar instead of stepping through its dates.

Shows are grouped under a heading per day they start ("Sat Dec 5th", with the year when it isn't this year); days without shows aren't listed. Each day heading starts with that weekday's small glyph (the same mark every week, `day_glyph`) and ends in a short dashed rule. Just Announced, on the home page, isn't grouped: it's latest announced first. Day numbers carry their suffix everywhere dates are shown ("Dec 5th").

Member pages with tabs (Account, Moderation) share one shape: the page heading ("Account", "Moderation"), the tabs, then the tab's own heading (e.g. "Content", "My Rejected Content"). Dates in tables use the site's short form ("Sat, Dec 12 2026, 10pm").

Account → Content lists items in a table (Edit, Type, Status, Name, Author, Role, Last changed as yyyy/mm/dd hh:mmam), newest change first, 20 a page (My Rejected Content pages by 20 too). Members see what they own; Moderators see everything but Network links and footer taglines (role "Moderator" where they aren't the owner); Admins see everything, footer taglines included (they have no page of their own; Admins add, edit and delete them at `/tagline/add` and `/tagline/<id>/edit`). The Filter panel, in the columns' order, narrows by content type, status, name, role and a range of last-changed dates (the name contains the typed text, any case; no close spellings, which the header search covers). Items without a status of their own (genres, links, taglines) count as Published. The Name column header sorts A–Z, then Z–A.

## One set of editing forms

Everyone edits with the **same forms** (`mnvibe.editing`), next to
the public pages: `/show/add`, `/artist/<slug>/edit`, `/media/<slug>/delete`
and so on. Public pages show an Edit link to anyone allowed to edit.
What a person may do is decided in one place, `mnvibe.core.permissions`,
not by which form they use. Moderators and Admins also see the status,
featured and byline boxes, and only Admins see the web address (slug)
box; owners get a status box too (see Un-publishing below); other
members don't. Ticking Featured on an article un-features the one featured
before.

Moderators, Admins and an item's owner can preview unpublished items
at their public URL, with "Publication Status:" and its status above the
page. Published pages don't show it. Changing an
item's web address adds a redirect from the old one. Rich text is
sanitized on every save.

**Form layout** (`templates/editing/form.html`, sections from `_sections` in `editing/views.py`):
every label sits above its box, date and time boxes included, and help text is the same light grey
on every form. A section with a single field named like its title (Venue, Genres, Label) is `bare`:
the field's own label is hidden, since the blue title says it. Repeating rows (Presented by, Lineup,
Links) are sortable: each row's boxes carry their labels above them, the drag handle sits to the
left, centred on the boxes (`placeHandle` in `rows.js`), and the name, URL and description boxes grow
to fill the row. Address fields are labelled "URL". Every form starts with a link to Submission Guidelines. On the show form, the Ticketing URL sits at the bottom of the Price section, after its rows: a list of rows can end with fields of its own (`("rows", prefix, [names])` in a form's `fieldsets`). The media form starts with Type, puts Release
date first in Details and gives Label a card of its own. The review page uses the same form
(`review_form`); the scripts and suggestion lists come from `editing/scripts.html` and
`editing/datalists.html`, shared by both. Dropping a related item that was only added for this
unpublished item warns in a pop-up first, and saving deletes it (`groups.drop_unused`; see
Permissions and moderation).

**Picture editor** (`editing/static/editing/image_editor.js`, `mnvibe/editing/images.py`): choosing or
pasting a picture opens a modal to crop it (free, or Square, Portrait 4:5, Landscape 16:9) and turn it
a quarter at a time; **Edit image** reopens it, also for a saved picture. The browser sends only the
edit (a hidden `<field>_edit` box); the file goes up unchanged. When the form saves, the server makes
the edited copy from the file as uploaded, next to it with `-edited` in its name, and that copy is
the item's picture everywhere (thumbnails included). The file as uploaded is kept and remembered in
`ImageEdit` with the crop, so later edits start from it. Animated GIFs aren't offered for editing.
Held changes carry the edit and it's applied when they're published. The media form calls its
picture "Image". Under a saved picture, **Edit image** and **Remove** sit side by side; Remove asks first, then
removes the picture at once (`/<kind>/<slug>/remove-picture/<field>`, POST), without saving the rest
of the form. This is for everyone who may edit the item, members whose changes are reviewed included (taking
a picture away can't add anything that needs reviewing); without JavaScript, the **Remove this
picture** tick box does it with the form.

- **Account** (account menu; signing in lands here too): account settings, in tabs, in this order, **Profile** opened by default: **Profile** (`/account/profile`: the display name, email address (with any new one waiting for confirmation) and whether a password is set, each with Edit, Change or Set, then **Motion graphics** (Hard Mode, Normal, Off; Normal by default, with Save): Off stops the header's animations, the green glow and page transitions for that member, and Hard Mode (`css/hard-motion.css`) makes the page feel a little intoxicated: the menu bar, stripe, lat/lon block, search bar (kept above the stripe), page titles and the help text under them, status bars ("Saved."), content cards, filter bars, cards, the closing line of color squares and the footer sway on the logo's beat, each its own way (`header-fx.js`), the glass logo bounces round the window like an old DVD player's logo, bending the whole page as it passes (the header and menu crossfade with the page, so the glass sees past them), easing into its speed and turning over the first 3 seconds and carrying on from page to page, and turns up to 15 degrees each way in yaw, roll and pitch as it floats, the theme colors, the site green and its glow included, turn round the whole color wheel, twice a minute or so, and swing up to 40% lighter or darker and from grey to full color, the page's background with them, on shorter periods of their own (white text, the menus', tabs' and the page's own, only darkens, so it shows its color; the tab bar turns with the menu bar) (each group's hue, lightness and saturation at its own speed and in a direction picked when Hard Mode begins, easing through each turn, starting from their own colors and carrying on from page to page, same colors and directions; the grey content cards, status bars and help text take on a faint turning tint, the color squares turn too, and so do the header's hot dogs, seen bent through the glass logo as well), and text and edges go slightly soft (the sway and drift not for reduced motion); those open the display name page, `/account/profile/display-name`, and allauth's email and password pages, with Profile still the current tab, and saving goes back to Profile, except the email page, which shows the confirmation step), **Notifications** (`/account/settings/notifications`, where every email is a choice; **All Off** clears them all, then Save), **Following** (`/account/following`: the member's own My Feed RSS button, what they follow and the last five they unfollowed, each with its Follow button to unfollow or follow again; see Following below), **Security** (`/accounts/2fa/`: allauth's two-factor pages, for an authenticator app, passkeys and recovery codes; see [security.md](security.md)), **Content** (`/account/`: add links, then a table of the items the member owns, with their status and an edit link; for Users an **Apply** button in place of the add links, or their application's status, see Permissions and moderation), and **My Rejected Content (N)** (not for Users) (`/account/rejected`, the last 30 days by default (Site settings), with the moderators' notes; every member has it, since Moderators can reject anyone's work). allauth's account pages (email address, password, two-factor) get the Account heading and tabs from `templates/allauth/layouts/manage.html`, and their headings, panels, buttons and fields are drawn in the site's style by the `*__manage.html` templates in `templates/allauth/elements/`. The account menu also has Moderation (Moderators and Admins), with the number waiting in the queue plus the number of members past the Trusted threshold, Cases (Moderators and Admins, with the number of unread cases), Back office (staff), and Log out. The menu button's badge adds them up; for members it's their cases with an unread reply.
- **Back office** (`/admin/`, staff status only; can be limited further with Cloudflare Access, see deployment.md): members and their roles, submissions (read-only), Site settings, taglines, legacy redirects, and lists to search content. Its content rows open the shared form; it has no edit forms of its own.

## Members and sign-up

Sign-up (allauth, `/accounts/signup/`) asks for an email, a username, a
**display name** ("Your real name, shown when your name appears on the
site"; changeable in account settings) and a password, plus a Cloudflare
**Turnstile** check when its keys are set. The email address must be
confirmed. New members get the User role, which can't post until they apply (below).

Each account has **one email address** (`ACCOUNT_CHANGE_EMAIL`). Account
settings → Email address changes it: the new address must be confirmed,
and then it replaces the old one (which keeps working until then).

## Permissions and moderation

**Site-wide roles** (`mnvibe.accounts.roles`). A member can hold several;
each adds abilities. User, Contributor, Trusted, Writer and Moderator are Django
groups, given in the back office; Admin is the superuser flag. Visitors
only read published content.

| Role | Adds | Edits | Publishes without review | Un-publishes | Deletes |
|---|---|---|---|---|---|
| User | Nothing: may apply to be a Contributor | Nothing | | Nothing | No |
| Contributor | Anything but articles | Their own items | No: waits for a moderator | Items they own | No |
| Trusted (with Contributor) | | | Yes | | No |
| Writer | Articles | Their own articles | Yes | Items they own | No |
| Moderator | Anything but articles | Anything owned by a non-admin | Yes | The same | No |
| Admin | Anything | Anything | Yes | Anything | **Yes, the only role that may** |

- "Their own items" are the ones they own.
- Items owned by an Admin (or nobody) stay **Admin-only**. That's most of the
  imported site, which the original admins created.
- Only Writers and Admins write articles. A Writer's article
  is under their name; Moderators and Admins can change the byline.
- Genres are shared: Contributors who publish directly may add one;
  Moderators and Admins edit them.
- The Network page's links are Admin-only: nobody else adds or edits them.
- A member with no role (a restricted account) can sign in but not add, edit or apply.
- New sign-ups get **User**. **Contributor** comes with an approved application:
  Users press **Apply** on Account → Content (`/account/apply`),
  which asks them to describe themselves and what they intend to post, and to accept the
  submission guidelines (the Submission Guidelines page) once they've scrolled to the end of them. That opens an
  **Application** case (see Support cases); Moderators and Admins approve (the Contributor role) or decline it there,
  with an optional message; a declined member may apply again.
- **Trusted** is given by approving a Trusted review case (opened when a Contributor's published submissions
  reach the threshold; see Trusted reviews below) or in the back office.
  Every imported Drupal account is User + Contributor + Trusted.
- **The 24-hour hold** (`mnvibe/moderation/holds.py`): so nobody games the home page or the Shows and Media lists with content that keeps changing or a flood of new posts, new items (shows, media, artists, venues, promoters, labels) from Trusted members go live 24 hours after their member's last change to them (Site settings → Moderation, "Hours new content waits before going live"; 0 turns it off). A Trusted member's is recorded as approved and waits, Pending, until then, listed as **Queued** in the moderation queue (under Pending, after what's waiting for review, and All): a moderator's Approve publishes it straight away, with the queued new things its show or media item uses (Reject isn't offered); a Contributor's isn't held: it waits for a moderator and goes live when approved. The member changing it again starts the hold over; a Moderator's or Admin's changes don't. The worker publishes each as its hold ends (`release_held` also runs hourly to catch any missed), and its announced time is then, so it arrives at the top of the lists and feeds; the "Published" email goes then too. Edits to published items aren't held. The item's page tells its member when it goes live, with the time left ("It goes live in 23 hours, 59 minutes, at .... Changing it restarts the 24 hours."), and Account → Content says "Goes live ..."; the queue's message after approving says when each goes live. They may also add at most 5 new shows and media items together in any hour (Site settings, "New shows and media items per member per hour"; a repeating show counts once; artists, venues, promoters and labels aren't limited): past that, the add page says when they can add another and saving is refused.

**One owner per item** (`Membership`, "ownership" in the back office):

- Whoever adds an item owns it; every item has one owner at most, and only
  its owner (plus Moderators within reach, and Admins) edits it. Imported
  items keep their Drupal author as owner. Admins change an item's owner in
  the back office. Moderators and Admins see the owner on the Edit page.
- **Un-publishing**: owners get a status box (Published or Draft) on the Edit page of their published or draft item; Moderators and Admins get every status. Choosing Draft hides it from the public straight away. Choosing Published again publishes it at once for members who publish directly; a Contributor's goes for review.
- For a repeating show, un-publishing applies to every date that follows the series.

**Drafts and the review queue** (`mnvibe/moderation`)

Every add or edit by a non-Admin is recorded as a **Submission**
(`mnvibe/moderation/records.py`). A Contributor's waits for review; everyone
else's is recorded as approved straight away and kept as history.

- **New items** a Contributor adds (the event, plus any new artist or venue created along the way) are real rows with status `pending`. They can be linked to straight away, but only the Contributor and moderators can see them. Approving publishes them (every current and future date, for a repeating show). Rejecting keeps them, marked `rejected` with the moderator's note; editing one sends it back for review.
- **Edits to published items** never touch the live page (`mnvibe/moderation/held.py`). The submitted form is kept in a **Change**, with any new picture or audio copied to `held/` so the upload clean-up can't remove it. The public keeps seeing the published version; the member sees a notice, and Edit reopens their held version. **Discard my changes** withdraws it. Approving replays the stored form against the live item as the member, through the same save code as the edit form; if the live item changed in the meantime the moderator is warned, and approving replaces it with the member's version. Rejecting sends the changes back to the member: the page tells them (with the moderator's note), Edit reopens their version, saving sends it for review again, and Discard drops it. The rejection stays on record.
- **The queue** (Moderators and Admins) (`/moderation/`) has a **Status** filter: **All**, then each publishing status. **Pending** (the default) lists what's waiting for review, then Trusted members' new items waiting out their hold, marked **Queued**. Every list is newest first. A rejected submission counts as Rejected; other decided ones go by their item's status now. Edits published without review aren't listed. Moderators only see ones about items they may edit, never their own. Every list has a checkbox on each row and the Action menu: **Approve** works on waiting or rejected submissions (unless the member has since resent or discarded their changes), **Reject** on waiting ones, and **Delete** (Admins) on any; anything that can't be done is skipped with the reason. Columns: Type, Status, Name, Author and Submitted (yyyy/mm/dd hh:mmam, the time wrapping under the date on narrow screens). Each opens a review page showing every item in the member's own edit form, filled in as they sent it (held changes, including a new picture, also show each changed field as *published now → proposed*), with a link to its preview. The moderator may correct anything in the form: **Approve** saves the corrections and publishes, as one step; if the corrections have problems, nothing is published. **Reject** ignores corrections and takes an optional note for the member (both buttons are in the Decision box at the bottom). Members can keep editing work that's waiting. The review page remembers what it showed: if the member changed anything before the moderator decides, nothing is decided, and the page says so and shows the latest version. On the site, approved is always called "published"; "Approve" is only the button.
- **Grouped reviews** (`mnvibe/moderation/groups.py`): a member adding a show with a new venue, artist or promoter adds those first, each its own submission. While the show waits, they're listed under it in the queue, indented, with no checkbox: the show's checkbox (and its review page, which lists them) approves, rejects or deletes them all together. A rejection's note goes on the show only; the others are marked Rejected without one, and approving the show once it's sent again publishes them too. Media items do the same with their new credited artists and label. A grouped item's own review page points to its show instead of offering the buttons. The queue's count (and the menu's) counts each group once. Deleting a show keeps any of its new things something else still uses. If the member edits a show or media item that's still waiting and drops a new thing it used (say, picks a published venue instead of the one they'd added), that thing is deleted with its submission, as long as it was never published and nothing else uses it (the edit form warns in a pop-up, with OK, as soon as one is taken off: "Saving will delete … It was only added for this show, which isn't published yet."); the same goes for a moderator's corrections on the review page.
- **Trusted reviews** (`mnvibe/cases/trusted.py`): when publishing a submission takes an active Contributor (not an Admin, Writer, Moderator or already Trusted) to the Past Threshold of published submissions (10 to start, set in the back office under Site settings → Moderation), a **Trusted review** case opens for Moderators and Admins on Help → Cases. **Approve** gives the Trusted role, **Decline** doesn't; a member gets one review ever (after a decline, Trusted can still be given in the back office, which is also where it's taken away). The member sees the case only if it's approved (then they're told under Role change); an open or declined review stays out of their sight, emails included. The queue has a one-tab menu: **Content (N)** (waiting in the queue).
- **Notifications** are choices in the Notifications panel, each off until the member turns it on, except **Role change**, which starts on. Submitters can be emailed when their work is published, and separately when it's rejected (with the note); these two aren't offered to (or sent to) members whose work publishes straight away, and what they chose before is kept. Members are emailed, unless they turn Role change off, when their application to post or Trusted review is decided (with any message) and when they're given or lose the Contributor, Trusted, Writer or Moderator role, whether that's done on a case (an application or a Trusted review) or in the back office (`mnvibe/accounts/signals.py`); Moderators and Admins can get an email for each new submission they can review, or a daily summary after 8am Central (Site settings) on days with something waiting (`send_moderation_summaries`, run hourly by the scheduler). Every email, account emails included, is queued and sent by the worker (`mnvibe/core/mail.py`: `EMAIL_BACKEND` queues it, `EMAIL_DELIVERY_BACKEND`, from `EMAIL_URL`, sends it); one the mail server turns away for now (unreachable, a 4xx answer, or Gmail's 550 5.4.5 sending limit) is queued again after 5 minutes, then 30, 2 hours, 6 and 24, and after that the task fails and the error goes to GlitchTip. Each email is logged for the back office's **Emails** list (kind, subject, recipients, result; see [Site health](deployment.md#site-health-back-office)). Subjects of notifications start with the site's address. **My Feed** (Weekly, Monthly or Off, Off by default; first in the panel) emails the member's My Feed (`mnvibe/accounts/digest.py`, `send_my_feed_emails`, run hourly by the scheduler): weekly on Mondays from 4am Central, monthly on the first Monday, only what was published since the last one (the first holds the latest), and none when there's nothing new. At most 100 go out in any hour (Site settings, "My Feed emails per hour", to stay inside Gmail's sending limits); the rest go in the hours after, through to Sunday. It has the same four sections as `/feed`, at most six of each, with their [all ...] links and "See all on My Feed" when any section had more; the subject is "mnVibe My Feed: N new this week" (or month). The email is tables and inline styles with standard fonts and PNG pictures (`img/email/`), the logo and main menu at the top and the footer, ending in the color squares, at the bottom. Its unsubscribe link (`/feed/unsubscribe/<signed token>`) works without signing in: a page with a button, and one-click unsubscribe from the mail app (`List-Unsubscribe`, RFC 8058). Only account emails (confirming an address, resetting a password) are always sent.

- **Mock data for trying it out** (dev and staging only): `python manage.py mock_data` adds six mock members (`mock-ana` to `mock-fay`; `@example.invalid` addresses, no password). Three Contributors send in work through the real add forms: Mock Ana a new venue, promoter and artist and a show using them; Mock Ben a show at an existing venue with an existing artist; Mock Cy a release and a performance, then a new artist and label and a release by them (ten submissions waiting in the queue). Pictures, flyers, covers and the media's audio files are copies of random files from existing records (audio up to 40 MB). Mock Dee is past the Trusted threshold, with that many artists published, so a Trusted review case waits; Mock Eve has three published weekly repeating shows (Tuesday, Thursday and Sunday, from next week for six months), so there are series pages; Mock Fay is a User whose application to post waits as a case; Mock Ben asks to own the first published artist and Mock Cy asks a general question (Help → Cases). Each Admin also gets a rejected "Mock Rejected Artist", with a note, on their My Rejected Content. `--remove` deletes the mock members and everything they added, series, dates and copied files included; `--reset` starts again. It refuses to run when `DJANGO_ENV=production`.
- **Support cases** (`mnvibe/cases`): a case is a conversation between one member and the staff, with a **type** (General question, Ownership request, Correction, Removal request, Account help, Site problem, Application, Trusted review), a **status** (New until staff reply, then Open; either side can close it, and a reply opens it again) and, for ownership requests, applications and Trusted reviews, an **approval** (Approved or Declined; deciding closes the case, and the member sees which). Members open them from Help → Cases (`/help/cases`, "New case": General question, Account help and Site problem; Contributors and up also Correction and Removal request), from the footer's **Report a problem** (a Site problem about the page they were on) and, for Contributors and up, from the **Support Case** link beside Edit on a content page (about that page; Ownership is offered when it isn't theirs). At most 5 a day. Their list shows status, subject, type, approval, the page it's about and an unread dot. Staff get the same Help tabs; their Cases tab (also the account menu's **Cases**, `/help/cases`) lists the cases they work, with a From column, filtered by status, type and From (name suggestions), "Not closed" by default: Admins see every case, Moderators only ownership requests, corrections, removal requests, applications and Trusted reviews. Staff can start a case with any member ("New case", with name suggestions, or `?member=<username>`). A case shows a link to the page it's about. In the reply box on a computer Enter sends and Shift+Enter starts a new line; on a phone Enter starts a new line. Approving an ownership request makes the member the page's owner, in place of anyone before (with the other dates of a repeating show); approving an application gives the Contributor role, and a Trusted review the Trusted role. When a Moderator or Admin gives a page to someone else with the Edit page's Owner box, the new owner gets a closed, approved Ownership case about it ("You have been granted ownership and editing rights to Artist: ...", the name a link to the page; case messages turn `[text](/page)` into a link to a page on the site), unread until they open it. Messages show the writer's display name. One read mark is shared by all staff: once anyone opens a case, it's read for everyone, until the member writes again. Emails are opt-in: **Case reply** for members (staff wrote on, started or decided one of their cases; a decided application is under Role change instead), and **Cases** (Live or Daily Digest) for Moderators and Admins (new cases and members' replies on the cases they work; Daily Digest joins the moderation summary).

**Content status** of the live row: `draft`, `pending`, `published`, `rejected` (new item declined, with a note) and `archived` (taken down, URL returns 404).

## URLs and slugs

- Public URLs match the legacy site exactly, e.g. `/show/<slug>`, `/artist/<slug>`, with two planned moves: the old `/event/<slug>` is now `/show/<slug>`, and `/audio/<slug>` is now `/media/<slug>` (Performances and Releases can be video as well as audio). Both old forms redirect permanently. See [migration.md](migration.md#url-map).
- Slugs are generated with the legacy Drupal rules (`mnvibe/core/slugs.py`), which reproduce 3,545 of 3,546 existing URLs.
- Admins can set any slug by hand. Uniqueness is validated per URL prefix.

## Site search

`/search?keys=…&type=…` (`mnvibe/core/search.py`), with the search box in the header, beside the account menu. While typing (from 2 letters), the box suggests up to 8 names and titles under it (`/search/suggest`, `search.suggest`, `menu.js`): every typed word must start a word of the name (or, for a show, of an artist in its lineup), accents and case ignored; they come in the same groups as the results, and within a group names starting with what was typed come first. Arrow keys and Enter open a suggestion; Enter with none chosen searches as before. One list: artists, venues, promoters, labels and genres whose name matches first (best match first; one found only through its text goes with everything else), then shows, performances and releases together, newest first (a show by its date, media by when it was published), then everything else (best match first, including what's found only through its text or a close spelling of its name), as cards three across, each with its picture and a line giving its type (and a show's date and venue, a release's artists, a venue's city); the **Type** filter narrows it to Shows, Artists, Venues, Promoters, Labels, Performances, Releases, Stuff or Genres. 24 per page by default (Site settings).

- PostgreSQL text search, nothing extra to run: the `pg_trgm` and `unaccent` extensions are turned on by a migration (`core/0002`).
- Searches titles, text, and connected names: a show by its venue, lineup, city and genres; a release by its artists, label and genres; a venue by its city; an article by its summary.
- Matches word forms ("remixes" finds "remix"), the start of words ("techn"), close spellings of titles, and ignores accents and case. Every word must match.
- Ranked by where it matched (title, then connected names, then text). Among equally good matches: directory pages (the hub for that name) first, then upcoming shows, then the newest. A series' dates appear once, as the series page. Only published items.

## Site settings

One back-office page, **Site settings** (`SiteSettings` in `mnvibe/core/models.py`, read with `site_settings()`), for values the owner may want to change without a code change. In order:

- **General:** the site description (search results and link previews for pages without their own text).
- **Analytics:** the Google Analytics tracking ID and the Umami website ID (our own Umami, beside GlitchTip, reached through `/stats/`). Both load on production only.
- **Email:** the sender of every email, account emails included. It starts as `.env`'s `DEFAULT_FROM_EMAIL`; left blank, that's used. The contact address that the "Contact us" links and the footer's contact link go to.
- **Home page:** how many Just Announced shows, performances and releases (10 each by default).
- **Lists:** items per page (show, release, article, genre and directory lists), A-Z items per page, search results per page, items per feed.
- **Shows:** how many upcoming dates a repeating show keeps created.
- **Problems:** how slow a page must be (milliseconds) to be logged as slow.
- **Members:** days a rejection stays on the Rejected tab.
- **Moderation:** the Past Threshold that opens a Trusted review; the daily summary hour; queue rows for views other than Pending review.
- **Uploads:** largest picture and audio file (MB); uploads allowed per member in so many minutes; largest picture in megapixels.
- **Pictures:** the widths of the small and large resized copies, and their quality.
- **Site health:** the media growth warning (GB in a day, 1 to start) and B2's price per TB a month, for the Storage page's cost estimate.
- **Backups:** the Backblaze B2 bucket, key ID and application key for the nightly database backup, the NAS folder (`ROLLING_BACKUP_DIR` in `.env`, shown only), and the last database and media backups' dates and results.

A fresh database starts with production's Umami website ID and B2 bucket as defaults (`core` migration 0023); saved values are never changed by it. The application key is stored encrypted and never shown again; left empty on save, the saved one stays. **Save and back up now** backs up straight away, which checks the keys.

Secrets and server details (keys, passwords, domains, paths, the mail server) stay in `.env`, except the backup bucket's key (encrypted with a key made from `SECRET_KEY`). Search tuning, slug rules and processing limits stay in code.

## Search engines, feeds and link previews

- **Sitemap** (`/sitemap.xml`, `mnvibe/core/sitemaps.py`): every published item page (shows with a page of their own, series pages, articles, releases and performances, artists, venues, promoters, labels), genres, and the home and list pages. Drafts, pending items and member pages aren't in it.
- **Feeds** (RSS 2.0, `mnvibe/core/feeds.py`, 30 items each by default, Site settings): `/rss.xml` (the old site's address) has the newest articles, shows, performances and releases together. Sections: `/articles/rss.xml`, `/performances/rss.xml`, `/releases/rss.xml` and `/shows/rss.xml` (upcoming shows only); every feed lists newest posted first, since readers sort by that anyway. Each artist, venue, promoter, label and genre has one too (`/artist/<slug>/rss.xml` etc.): its shows and media. Each member has their own My Feed at `/feed/<key>/rss.xml` (a long random key, `User.feed_token`; see Following). A grey RSS button sits right of the titles that have a feed: artist, venue, promoter and label pages, the home page's Shows Just Announced, New Releases and New Performances, the Media page's rows, Stuff, My Feed and Account → Following. Entries carry the whole item in `<content:encoded>` (picture, key facts, description; template `feeds/item.html`, links made absolute) and its genres, artists and venue as `<category>` tags; a cancelled show's title starts "CANCELLED:". Pages link to the site feed, and list and entry pages to their own, so browsers and feed readers find them.
- **Following** (`mnvibe/accounts/following.py`, model `Follow`): signed-in members, plain Users included, follow artists, venues, promoters and labels, and Stuff as a whole (every article). The Follow button (an empty square and "Follow", the square checked in green while followed; `includes/title_actions.html`) sits after the RSS button beside the page title; signed out, it links to log in and back. Unfollowing keeps the row, dated, for Account → Following's Recently Unfollowed (the last five). **My Feed** is the shows (upcoming; a repeating show once, as in Shows Just Announced), media and (following Stuff) articles of everything followed. At `/feed` (main menu, left of Shows) a first card holds the title, RSS button and help text (with, signed in, a link to Account → Following to review what's followed), then a card per section with what's followed brings: New Articles, Upcoming Shows, New Releases and New Performances. Each is a sideways row grouped by day, shows by show date (soonest first), the rest newest announced first, loading more to the right as it scrolls, with [all shows], [all releases] or [all performances] below. Signed-out visitors get a link to log in. The member's RSS feed has it all newest announced first, and the My Feed email (see Notifications) the same sections. Follower numbers are shown nowhere.
- **robots.txt** (`mnvibe/core/robots.py`): on production it keeps search engines out of member, moderation, editing and search pages and points to the sitemap. On staging and dev it blocks everything (as well as Caddy's `X-Robots-Tag`).
- **Every page's head** (`{% seo_meta %}`, `mnvibe/core/seo.py`): a plain-text description (an article's summary, a show's date and venue, a venue's address, or the opening text), the canonical address on SITE_DOMAIN, and Open Graph / Twitter card tags so shared links show the title, description and the item's picture (the mn logo when it has none). Shows carry schema.org `MusicEvent` data (dates, venue and address, lineup, tickets, cancelled) and articles `Article` data, for rich search results.
- **Favicon**: the old site's mn logo (`static/img/`), also the default link-preview picture.

## Environments and backups

Dev runs on a developer's PC with Docker Desktop. Staging and production are
each a small Debian VM on Proxmox (VMs rather than LXC containers, which
Proxmox advises against for Docker), running the same `docker-compose.yml`
with a different `.env`. Staging is public through Cloudflare Tunnel and holds
an anonymized copy of production.

The site is backed up as files: code in git, database dumps, uploaded
media, and `.env`. A dump is made before every deploy (`scripts/backup.sh`,
into `BACKUP_DIR`), and the scheduler makes one every day after 4 am
(`mnvibe/core/backups.py`), saved in `ROLLING_BACKUP_DIR` and Backblaze B2,
keeping 7 daily, 4 weekly, 3 monthly and every yearly one in each. On production,
the worker also copies new and changed media files to B2 nightly (one copy of each, kept
for ever). Media and
dumps can live on a NAS share, so the VM holds nothing that can't be rebuilt.

See [deployment.md](deployment.md) for setup, releases, backups and restores.

## Deliberately not included (yet)

- Galleries: after the first launch.
- Public REST API: planned for a future mobile app. The models are ready for it.
