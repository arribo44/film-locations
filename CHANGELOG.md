# Changelog

The version shown at the bottom right of every page is the GitHub release number
(`__version__` in `film_locations/__init__.py`, tag `vX.Y.Z`). It follows
[semantic versioning](https://semver.org/).

## [2.0.0] - 2026-12-13

First published release.

### ⚠️ Breaking changes
- `DEBUG` is now **off by default**: set `DJANGO_DEBUG=1` for development and tests.
- With `DEBUG` off, HTTPS redirect and secure cookies are on (`DJANGO_HTTPS=0` to serve over HTTP).
- The import pages are for **staff accounts** only; other logged-in users get a 403 page.
- New dependency: `django-axes` (`pip install -r requirements.txt`, then `python manage.py migrate`).

### Added
- Home page: key figures, world map of every filming location, most filmed countries, latest films.
- Shareable addresses `/film/Q…/`, `/actor/Q…/`, `/location/Q…/`; map popups link to them.
- List of matches when a search fits several films or actors.
- Marker clusters on every map.
- Maps can no longer be zoomed out until the world repeats; panning stops at the edges of the world.
- Wikidata search by title or name on the import pages.
- Background import of an actor's whole filmography, with a progress bar and retries when Wikidata limits the request rate.
- Film-set themed error pages: 403, 404 (Null Island), 429 (login lockout), 500 (burning reel), 503 (countdown, maintenance mode with `DJANGO_MAINTENANCE=1`).
- Unknown `/film/Q…/`, `/actor/Q…/` and `/location/Q…/` addresses get their own themed 404 (also in debug mode), with a Wikidata link and, for staff, a pre-filled import button.
- App version at the bottom right of every page, linked to its GitHub release.

### Security
- Wikidata texts escaped in every map (popups, tooltips, legends) and in autocomplete results.
- Login lockout after 5 failed attempts (django-axes).
- Content Security Policy (Django 6) and Subresource Integrity on CDN files.
- Unsafe SPARQL search removed; technical error details go to the logs, not the page.
- Wikimedia Commons images served over HTTPS.

### Performance
- Actor map built with two queries whatever the number of films.
- Database lists capped at 100 entries, with server-side filtering beyond.
- Map cache shared by all server processes, refreshed on every data change and whenever the map code changes.
