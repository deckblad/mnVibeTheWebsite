# Audio files and the waveform player

Media items (Performances and Releases, at `/media/<slug>`) can have an
uploaded audio file as well as, or instead of, a SoundCloud/Bandcamp/
Mixcloud/YouTube link. The item's page plays it in a waveform player, like
the old site's.

## How it works

| Part | What it does | Where |
|---|---|---|
| Upload | MP3, WAV, FLAC, OGG or Opus, up to 1 GB, into the same dated folders as pictures (`2026-12/…`). Files already on the server may be bigger. | `ReleaseForm`, largest audio file in Site settings |
| Sent in pieces | The browser sends the file in 8 MB pieces as soon as it's chosen, showing progress. Saving waits until it's done. | `mnvibe/editing/uploads.py`, `rows.js` |
| Waveform | [audiowaveform](https://github.com/bbc/audiowaveform) (BBC, GPL-3.0) reads the file and writes a small JSON file, `waveforms/<audio path>.json` (about 30 KB for a 90-minute mix). | `mnvibe/core/waveforms.py` |
| Background job | Saving a media item with audio queues the waveform job for the `worker` container. A 90-minute MP3 takes about 10 seconds. | `make_waveform` task |
| Player | [wavesurfer.js](https://wavesurfer.xyz) 8.1.1 (BSD-3-Clause, kept in the repo, no CDN) draws the waveform, in the site's colours (`--wave` and `--wave-played` in the stylesheet), and plays the file as it streams. | `releases/static/releases/player.js` |

Pictures use the same upload path: they're sent the moment they're chosen
or pasted with Ctrl+V, up to 20 MB
(Site settings → Uploads), and previewed while the rest of the form is
filled in.

Until a file's waveform exists, its page shows the browser's own audio
player, so nothing breaks while the worker catches up.

### Why pieces?

Cloudflare, in front of staging (and production, if it uses the tunnel),
refuses any single request over **100 MB** on its Free and Pro plans. A
1 GB file sent whole would fail. Sent as 8 MB pieces, each request is small.
Without JavaScript the file is sent whole with the form, which works on
the LAN or without Cloudflare.

## Installing on staging and production

audiowaveform is installed **inside the Docker image** (see the
`Dockerfile`), so the VMs need nothing extra. Deploy as usual:

```sh
cd /srv/mnvibe
bash scripts/deploy.sh   # staging: the staging branch; production: the newest version tag
```

`deploy.sh` fetches and checks out the code itself; there's no need to
`git pull` first.

The build downloads the audiowaveform package from GitHub, so the VM needs
internet access while building. The build checks the package's SHA-256
checksum and stops if it doesn't match. `deploy.sh` then queues waveforms
for any audio files that don't have one yet.

Check it worked:

```sh
docker compose exec web audiowaveform --version      # AudioWaveform v1.10.2
docker compose logs worker | tail                     # waveform jobs finishing
```

### Old site's audio

The Drupal site's uploaded audio is linked by the importer. Its files are
already in the media folder. After re-running the import
(`bash scripts/import-legacy.sh`, which also queues the waveforms), the
media pages show the player. The old site's own waveform files, such
as `Eckblad%20-%20The%20Great%20Beyond%202021.json`, aren't used; new ones
are drawn into `waveforms/`.

## Day-to-day

```sh
# Draw any missing waveforms (queued for the worker; deploy.sh runs this too):
docker compose exec web python manage.py make_waveforms

# Draw them here and now, with progress; --force redraws existing ones:
docker compose exec web python manage.py make_waveforms --now
docker compose exec web python manage.py make_waveforms --now --force
```

**Disk space.** Uploads arrive in the media folder's `pending/` folder and
move to their dated folder when the form is saved. Pictures removed with
their Remove link are deleted at once. Files from abandoned forms are
deleted automatically once they're over a day old (their tokens have
expired by then), every hour by the `scheduler` container, whenever
someone starts a new upload, or by hand:
`docker compose exec web python manage.py clear_pending_uploads`.

**Limits on uploading.** Enforced by the server (settings in brackets):
each person can have at most 20 files or 2 GB waiting unsaved
(`UPLOAD_PENDING_MAX_FILES`, `UPLOAD_PENDING_MAX_BYTES`), and can start at
most 30 uploads per 10 minutes (Site settings → Uploads). Past either, new
uploads are refused with a message until they save or remove some, or the
time passes. Removing is never limited. Every upload started is listed in
the back office (**Editing → Uploads**, kept 90 days) and in the web
container's log.

**Formats.** audiowaveform can't read AAC/M4A, so those aren't accepted.
Convert them to MP3 first.

**Upgrading audiowaveform.** Change `AUDIOWAVEFORM_VERSION` and both
checksums in the `Dockerfile` (`sha256sum` the new `.deb` files from the
[releases page](https://github.com/bbc/audiowaveform/releases)), then deploy.

**Upgrading wavesurfer.js.** Replace `wavesurfer.min.js` and `LICENSE` in
`mnvibe/releases/static/vendor/wavesurfer/`.
