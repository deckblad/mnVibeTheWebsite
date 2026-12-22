# mnVibe

The source code behind [mnvibe.com](https://www.mnvibe.com), a directory and
blog of Minnesota's local electronic music scene: shows, artists, venues,
promoters, labels, and media (mixes, live sets and releases, as audio or video).

It replaces the site's original Drupal build with a small, self-hosted Django
application. It is one-way information by design: no comments, likes or
forums.

> **Status:** in development, running on staging ahead of launch. The Drupal
> content imports, and the public pages have their themed design. Everything
> is added and edited with the site's own forms. Members can sign up and add
> content, and moderators review new members' work in the queue. Uploaded
> audio plays in a waveform player. Search, RSS feeds, the sitemap and
> owner-adjustable Site settings are in place.

## Stack

Django 5.2 LTS · PostgreSQL 17 · Caddy 2 · Docker Compose. No Redis, no
JavaScript build step.

## Quick start (development)

Needs [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```sh
git clone https://github.com/deckblad/mnVibeTheWebsite-production mnvibe && cd mnvibe
cp .env.example .env        # use the DEV values listed at the bottom of the file
docker compose up -d
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

Then open http://localhost:8000 (outgoing email is caught at http://localhost:8025).

## Documentation

- [Architecture](docs/architecture.md): components, permissions, moderation
- [Deployment](docs/deployment.md): dev, staging and production; releases; backups
- [Data model](docs/data-model.md): content types and relationships
- [Migration](docs/migration.md): importing from Drupal, URL map
- [Audio](docs/audio.md): uploads, waveforms and the player
- [Security](docs/security.md): what protects the site, and the pre-launch audit

## License

[GPL-3.0](LICENSE)
