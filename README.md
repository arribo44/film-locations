# 🎬 Film Locations

**Explore where movies were shot and follow an actor's filming locations around the world on an interactive map.**

Film Locations is a Django web application that imports film and actor data from [Wikidata](https://www.wikidata.org) (via the Wikibase API), stores it locally, and displays filming locations on interactive [Folium](https://python-visualization.github.io/folium/) / Leaflet maps. The interface is available in **English and French**.

![Actor map – Daniel Craig](docs/screenshots/actor_map_craig.png)

---

## ✨ Features

### Public pages (front office)

| Page | What it does |
|------|--------------|
| **Home** (`/`) | Key figures (films, actors, filming locations, countries), a **world map of every filming location** in the database, the most filmed countries and the latest films added. |
| **Film map** (`/film-map/`) | Pick a film from the list, or search by title or Wikidata ID, to see all its filming locations on a map, with release date, poster and the list of locations with coordinates. |
| **Actor map** (`/actor-map/`) | Pick an actor to see the locations of **all their films** on a single map. Each film gets its own marker color, listed in a legend inside the map, with the actor's filmography and a film counter in the map title. |
| **Films by location** (`/location-films/`) | Pick a location, or search a place or a country (e.g. *Rome*, *Italie*), to see every film shot there. Each film gets its own color in the map legend; a location shared by several films gets a black marker whose popup lists them all. |

On every map page:

- **Browse what's in the database:** a side list shows every film, actor or location already imported, with a counter (locations per film, films per actor, films per location). Click an entry to show it on the map; the current one is highlighted.
- **Filter as you type:** each list has a filter box that ignores accents and case (`millenium` finds *Millénium*, `italie` keeps only Italian locations).
- **Autocomplete** on the search fields, backed by the local database.
- **Several matches?** A search such as *Batman* lists the matching films (or actors) so you can pick one, instead of silently showing the first.
- **Shareable links:** every film, actor and location has its own address, such as `/film/Q4941/`, `/actor/Q4547/` or `/location/Q84/`. Popups on the maps link to them.
- **Readable crowded maps:** nearby markers are grouped into clusters that split apart as you zoom in.
- **Large databases:** each list shows its first 100 entries; typing in the filter then searches the whole list on the server.
- **FR / EN switch** in the top-right corner. The choice is remembered for the session; on a first visit the browser's language is used.

### Admin pages (back office, staff accounts only)

| Page | What it does |
|------|--------------|
| **Film import** (`/admin-import/`) | **Search Wikidata by title** (results show the description, e.g. *2012 film by Sam Mendes*, and whether the film is already in the database), or enter a Wikidata ID (e.g. `Q25188` for *Inception*). Fetches the title, release date, poster and filming locations with GPS coordinates and country. Cast members already in the database are linked automatically. |
| **Actor import** (`/actor-import/`) | **Search Wikidata by name**, or import an actor from their Wikidata ID (e.g. `Q4547` for *Daniel Craig*). Fetches the name, birth date and photo, then links the actor to every film already in the database where they appear in the Wikidata cast. |
| **Django admin** (`/admin/`) | Full CRUD on films, actors, locations and film–actor links. |

Both import pages list the **recently imported** films or actors, most recent import first, with actions per row: show on the map, **re-import from Wikidata** (↻), and delete.

**Whole filmography:** next to each actor, a button imports in the background every film of their Wikidata filmography that has filming locations. A progress bar follows the import. When Wikidata limits the request rate, the import pauses and retries instead of failing.

A re-import updates the record with the current Wikidata values and adds any new locations or film–actor links. An empty value on Wikidata never erases data already stored (poster, date, coordinates, country…).

### Error pages

The error pages keep the film-set theme, with a quote picked at random each time:

| Code | Page |
|------|------|
| **404** | *"You are here… and nobody ever shot a film here"*: a lost pin on Null Island (0° N, 0° E), plus a real filming location from the database to go to instead. For `/film/Q…/`, `/actor/Q…/` or `/location/Q…/` addresses that aren't in the database, the clapperboard shows the requested ID, with a link to Wikidata and, for staff, a pre-filled import button. That version also shows in debug mode. |
| **403** | A glowing *Now filming / Crew only* sign: the back office is for staff accounts. |
| **429** | *"Five bad takes"*: shown after 5 wrong passwords, the login is blocked for one hour. |
| **500** | The reel burns in front of the projector lamp, then the clapperboard shows *Scene 500, take 37*. |
| **503** | A film leader counting down 5… 4… 3… during maintenance. The page reloads every two minutes. |

They use no CDN and no database query (except the location suggested on the 404), so they still show when the rest of the site is down. Animations stop when the system asks for reduced motion.

---

## 📸 Screenshots

### Home page
*Key figures, every filming location of the database on a world map (grouped into clusters), the most filmed countries and the latest films added*

![Home page](docs/screenshots/home.png)

### Filming locations of a film
*Skyfall: London, Scotland, Istanbul, Shanghai… picked from the list of films in the database*

![Film map](docs/screenshots/film_map.png)

### Several matches
*A search that fits several films lists them so you can pick the right one*

![Several matches](docs/screenshots/film_candidates.png)

### Filming locations of an actor
*Sean Connery: 10 films, one color per film, with the legend inside the map*

![Actor map](docs/screenshots/actor_map.png)

### Films shot in a given place
*Every film in the database shot in Italy, with the film legend and counter*

![Films by location](docs/screenshots/location_films.png)

### Importing data from Wikidata
*Recently imported films with the map, re-import and delete actions*

![Film import](docs/screenshots/film_import.png)

*Searching Wikidata by title: each result shows its description and whether it is already in the database*

![Wikidata search](docs/screenshots/film_search.png)

*Importing a whole filmography in the background: the progress bar follows the import of Mathieu Amalric's 27 films*

![Filmography import](docs/screenshots/actor_import.png)

### Bilingual interface
*The same actor map in French, switched with the FR / EN buttons*

![Actor map in French](docs/screenshots/actor_map_fr.png)

### Error pages
*404 on Null Island, 404 for a film that isn't in the database yet, 500 after the reel burned, 503 countdown during maintenance*

![Error pages](docs/screenshots/error_pages.png)

---

## 🛠️ Tech stack

- **Backend:** Python 3.12, Django 6 (built-in Content Security Policy), django-axes
- **Data source:** Wikidata [Wikibase API](https://www.wikidata.org/w/api.php) (`wbgetentities`) via `requests`, with automatic retry on rate limiting (HTTP 429)
- **Maps:** Folium (Leaflet.js, MarkerCluster) with [OpenStreetMap France](https://www.openstreetmap.fr) tiles
- **UI:** AdminLTE 3, Bootstrap, Font Awesome, django-crispy-forms
- **Translations:** Django i18n (French source strings, English catalog in `locale/en/`)
- **Database:** SQLite

### Wikidata properties used

| Property | Meaning |
|----------|---------|
| `P915` | filming location |
| `P625` | coordinate location |
| `P17`  | country |
| `P297` | ISO country code (a location that is itself a country) |
| `P577` | publication date |
| `P161` | cast member |
| `P18` / `P154` | image / logo (poster, actor photo) |
| `P569` | date of birth |

Only "truthy" statements are used (preferred rank if any, otherwise normal rank; deprecated statements are ignored). Labels are retrieved in French first, then English.

---

## 🗂️ Data model

```
Film ──< ShootingLocation          (name, latitude, longitude, country)
  │
  └──< FilmActor >── Actor         (many-to-many through FilmActor)
```

- `Film`: `wikidata_id`, `title`, `release_date`, `poster_url`, `created_at`, `updated_at`
- `Actor`: `wikidata_id`, `name`, `birth_date`, `photo_url`, `updated_at`
- `ShootingLocation`: one row per (location, film) pair
- `FilmActor`: link table between films and actors
- `ImportJob`: progress of a background filmography import (status, films done / total, new films, errors)

`updated_at` holds the date of the last import or re-import; the "recently imported" lists are sorted by it.

Film–actor links are built **in both directions**: when you import a film, actors already in the database are linked; when you import an actor, films already in the database are linked. So the import order doesn't matter.

---

## 🚀 Getting started

```bash
# 1. Clone the repository
git clone https://github.com/arribo44/film-locations.git
cd film-locations

# 2. Create a virtual environment and install dependencies
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 3. Development mode (debug on, HTTP allowed, development secret key)
export DJANGO_DEBUG=1

# 4. Create the database and load the demo data
python manage.py migrate
python manage.py loaddata demo

# 4b. (Optional) Rebuild translations after editing locale/en/LC_MESSAGES/django.po
python manage.py compilemessages -l en --ignore=venv

# 5. Create an admin account (staff, needed for the import pages)
python manage.py createsuperuser

# 6. Run the development server
python manage.py runserver

# Run the tests
python manage.py test locations
```

Then open <http://127.0.0.1:8000/>.

> The demo fixture (`locations/fixtures/demo.json`) holds 27 films (James Bond, Scorsese/De Niro classics, *Inception*, *Gladiator*…), 14 actors and 200+ filming locations, so the maps work right away. It contains no user accounts.

### Configuration

Settings are read from environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `DJANGO_DEBUG` | `0` | Set to `1` for development only |
| `DJANGO_SECRET_KEY` | dev-only key (when `DEBUG` is on) | **Required** when `DEBUG` is off |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated host names |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | *(empty)* | e.g. `https://films.example.org` |
| `DJANGO_HTTPS` | on when `DEBUG` is off | Redirect to HTTPS and send cookies over HTTPS only. Set to `0` to serve over plain HTTP |
| `DJANGO_HSTS_SECONDS` | `0` | HSTS duration (e.g. `31536000`). Off by default because it is hard to undo |
| `DJANGO_HSTS_SUBDOMAINS` / `DJANGO_HSTS_PRELOAD` | `0` | HSTS options |
| `DJANGO_BEHIND_PROXY` | `0` | `1` when a proxy (nginx, Caddy…) handles HTTPS and sends `X-Forwarded-Proto` / `X-Forwarded-For` |
| `DJANGO_MAINTENANCE` | `0` | `1` shows the 503 page to the public; staff and the login page still work |
| `DJANGO_SQLITE_PATH` | `db.sqlite3` | Database file |
| `DJANGO_CACHE_DIR` | `.cache/` | Map cache, shared by all server processes |

Check a production configuration with `python manage.py check --deploy`.

Generate a key with:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

### Typical workflow

1. Log in and go to **Import film**, then import a few films by Wikidata ID (for example `Q4941` *Skyfall*, `Q151904` *Casino Royale*, `Q25188` *Inception*).
2. Go to **Import actor** and import an actor (for example `Q4547` *Daniel Craig*). The app links them to the matching films.
3. Open **Actor map** and click *Daniel Craig* in the list to see all their filming locations on one map.
4. Later, use the ↻ button in the "recently imported" lists to refresh a film or actor from Wikidata.

> 💡 To find a Wikidata ID, search for the film or actor on [wikidata.org](https://www.wikidata.org). The ID is the `Q…` code in the URL.

### Security

- **Back office:** login required, then staff accounts only (403 otherwise). Delete actions accept POST only.
- **Login attempts:** 5 wrong passwords for an account from the same IP block it for one hour (django-axes), on `/login/` and `/admin/`.
- **Wikidata texts are never trusted:** titles and place names are escaped before they enter a map, including `` ` `` and `$`, because Folium puts tooltips inside JavaScript template strings. Autocomplete and search results are built with `textContent`.
- **Content Security Policy:** scripts, styles and fonts only from the site and the CDNs in use; no plugins, no framing by other sites. `'unsafe-inline'` is still allowed for scripts because the Folium maps are `srcdoc` iframes that inherit the policy and run inline scripts.
- **Subresource Integrity:** the jQuery, Bootstrap, AdminLTE and Font Awesome files loaded from CDNs carry an `integrity` hash.
- **Production defaults:** `DEBUG` is off unless asked for, HTTPS redirect and secure cookies follow, error details go to the logs instead of the page.

---

## 📁 Project structure

```
FILM_LOCATIONS/
├── film_locations/          # Django project (settings, root URLs, WSGI/ASGI)
├── locations/               # Main app
│   ├── models.py            # Film, Actor, FilmActor, ShootingLocation, ImportJob
│   ├── views.py             # Pages, import views, list and autocomplete endpoints
│   ├── maps.py              # Folium maps, escaping, map cache
│   ├── importer.py          # Film / actor import, background filmography import
│   ├── errors.py            # 403 / 404 / 500 handlers and their quotes
│   ├── middleware.py        # Maintenance mode (503)
│   ├── wikidata_service.py  # Wikidata API calls (entities, search, filmography)
│   ├── forms.py             # Search & import forms (Wikidata ID validation)
│   ├── admin.py             # Django admin configuration
│   ├── migrations/
│   ├── fixtures/demo.json   # Demo data (films, actors, locations)
│   └── urls.py
├── locale/en/LC_MESSAGES/   # English translations (django.po / django.mo)
├── templates/               # AdminLTE-based templates
│   ├── base.html            # Layout, sidebar, list filter script
│   ├── 403.html, 404.html, 500.html, 503.html
│   ├── errors/              # Shared error layout, lockout page
│   ├── includes/            # Language switch, lists, Wikidata search
│   └── locations/           # One template per page
├── static/
├── docs/screenshots/        # Images used in this README
└── requirements.txt
```

---

## ⚠️ Limitations & notes

- The coverage depends on Wikidata: some films have no `P915` (filming location) or no coordinates for their locations. Those locations are listed but not shown on the map.
- The public searches run on the **local database** only. A film or actor must be imported before it can be searched; the import pages search Wikidata itself.
- Wikidata may rate-limit requests (HTTP 429). A single import waits and retries when asked to wait up to 30 seconds; beyond that, it shows an error and can simply be retried later. The background filmography import waits longer (45 s, then 90 s) before giving up on a film.
- The filmography import runs in a thread of the web server: fine for this project, but a task queue (Celery, RQ…) would be sturdier for a busy site. An import that stops moving for 10 minutes (server restarted) can be started again.
- Map tiles come from OpenStreetMap France. The main `tile.openstreetmap.org` servers block requests without a `Referer` header, which Firefox never sends from a local page (`127.0.0.1` / `localhost`).
- Film titles and place names come from Wikidata and are stored in French, including when the interface is in English.
- This is an educational project, run with Django's development server. See [Configuration](#configuration) and run `check --deploy` before any deployment.

---

## 🏷️ Versions & releases

The version number is shown at the bottom right of every page and links to its GitHub release. It is defined once, in `film_locations/__init__.py` (`__version__`), and matches the release tag (`v2.0.0`…). Changes are listed in [CHANGELOG.md](CHANGELOG.md).

To publish a new version: update `__version__` and `CHANGELOG.md`, commit, then create the matching release:

```bash
gh release create v2.0.1 --title "v2.0.1" --notes-file <(sed -n '/## \[2.0.1\]/,/## \[/p' CHANGELOG.md | sed '$d')
```

---

## 📜 License & credits

- Film and actor data: [Wikidata](https://www.wikidata.org) (CC0)
- Map data: © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors; tiles by [OpenStreetMap France](https://www.openstreetmap.fr)
- Images: Wikimedia Commons (individual licenses apply)
