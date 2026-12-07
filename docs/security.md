# Security

What protects the site, and the audit done before the v1.0.0 launch
(2026-12-07, v0.18.2). Check this list again after big changes.

## In place

- **Sign-in** (allauth): email verification, rate limits per visitor
  address, no telling whether an address has an account, Google/Facebook
  linked only to verified addresses. Passwords are PBKDF2. Old Drupal hashes
  are upgraded at the next sign-in.
- **Password rules** (`AUTH_PASSWORD_VALIDATORS`): at least 10 characters,
  not a common password, not all numbers, not like the username or email.
  Checked when a password is set, so migrated accounts keep working.
- **Permissions:** every edit, moderation, ownership and delete view checks the
  role on the server. Only Admins delete.
- **Rich text** is cleaned with nh3 on every save (`core/html.py`): a short
  tag list, no scripts or styles, http/https/mailto links only, and pictures
  only from this site. Players are an allow-list of https hosts
  (`core/embeds.py`).
- **Uploads** (`editing/uploads.py`): signed, per-person tokens, so no one
  can reach another person's file or a path outside `pending/`; extension
  and size checks; per-person limits; pictures opened with Pillow. Pictures over
  the megapixel limit in Site settings are refused, because a small file can
  unpack into a huge picture.
- **HTTPS:** Cloudflare redirects to HTTPS. Django marks cookies Secure and
  sends HSTS for a year (only this host, not subdomains; not preloaded).
- **Headers:**
  - Django sends `nosniff`, `Referrer-Policy: same-origin` and `X-Frame-Options: DENY`.
  - Caddy adds a CSP to pages: no framing, no plugins, no `<base>` from elsewhere.
  - Caddy adds `nosniff` to static files.
  - Uploaded files under `/files/` get `nosniff` and a sandboxing CSP, so an
    uploaded HTML or SVG file opened directly can't run scripts.
- **Secrets** live only in `.env` (gitignored). The git history holds only
  placeholders and Cloudflare's public test keys.
- **Database** isn't reachable from outside the Docker network.

## Audit findings (fixed in v0.19)

| Finding | Risk | Fix |
|---|---|---|
| Pillow 11.3 had 76 known advisories | High | Pillow 13 |
| Every request reached Django from Caddy's address, so allauth's sign-in limits were shared by everyone: one person could lock everyone out | Medium | Caddy sends the real address in `X-Client-IP`; `ALLAUTH_TRUSTED_CLIENT_IP_HEADER` |
| No password rules: any password was accepted | Medium | `AUTH_PASSWORD_VALIDATORS` |
| A picture with huge dimensions crashed the upload with an error page, and could use up memory | Medium | Megapixel limit; such pictures are refused with a message |
| Uploaded files were served without `nosniff` or a sandbox | Low | Caddy headers on `/files/` |
| No HSTS | Low | `SECURE_HSTS_SECONDS` |
| No page CSP | Low | Partial CSP in Caddy (a full script policy would need the inline scripts moved first) |
| pytest 8.4 advisory (development only) | Low | pytest 9 |

## Known and accepted

- Every container reads the same `.env`, so the database, worker and
  Caddy containers can see the Django secret key. All of them are ours.
- Mailpit (dev only) listens on the LAN at port 8025.
- `SECURE_SSL_REDIRECT` is off; Cloudflare (or Caddy, on a public VM) redirects.
- No full Content-Security-Policy for scripts: templates still have inline
  scripts and TinyMCE needs inline styles.

## Re-checking

```bash
# Dependencies: audit the installed packages in a throwaway container
docker compose exec -T web pip freeze --exclude-editable \
  | docker run --rm -i python:3.13-slim sh -c 'pip install -q pip-audit; cat > /r.txt; pip-audit --disable-pip --no-deps -r /r.txt'
# Django's deployment checklist with production settings
docker compose exec -T -e DJANGO_DEBUG=False -e DJANGO_ENV=production web python manage.py check --deploy
```
