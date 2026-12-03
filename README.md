# mnVibe

The source code behind [mnvibe.com](https://www.mnvibe.com), a directory and
blog of Minnesota's local electronic music scene: shows, artists, venues,
promoters, labels and recordings.

It replaces the site's original Drupal build with a small, self-hosted Django
application. It is one-way information by design: no comments, likes or
forums.

> **Status:** early architecture. Models and configuration are being laid
> out; nothing runs end to end yet.

## Stack

Django 5.2 LTS · PostgreSQL 17 · Caddy 2 · Docker Compose. No Redis, no
JavaScript build step.

## Quick start

```sh
git clone <repo-url> mnvibe && cd mnvibe
cp .env.example .env        # edit the values
docker compose up -d
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

## Documentation

- [Architecture](docs/architecture.md): components, permissions, environments, backups
- [Data model](docs/data-model.md): content types and relationships
- [Migration](docs/migration.md): importing from Drupal, URL map

## License

[GPL-3.0](LICENSE)
