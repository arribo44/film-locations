"""
Construction des cartes Folium (film, acteur, lieu, monde) et leur mise en cache.

Tout texte venu de Wikidata passe par _safe() avant d'entrer dans le HTML d'une carte.
"""
import hashlib
import time
from pathlib import Path

import folium
from django.core.cache import cache
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.urls import reverse
from django.utils.html import escape
from django.utils.translation import get_language, gettext as _, ngettext
from folium.plugins import MarkerCluster

from .models import Actor, Film, FilmActor, ShootingLocation

# Tuiles OpenStreetMap France : libres d'accès, sans clé API.
# Pas les serveurs tile.openstreetmap.org : ils bloquent les requêtes sans en-tête Referer,
# et Firefox n'en envoie jamais depuis une page locale (127.0.0.1 / localhost).
# CartoDB, lui, exige désormais une clé API.
MAP_TILES = 'https://{s}.tile.openstreetmap.fr/osmfr/{z}/{x}/{y}.png'
MAP_ATTRIBUTION = (
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, '
    'tiles <a href="https://www.openstreetmap.fr">OpenStreetMap France</a>'
)

MARKER_COLORS = [
    'red', 'blue', 'green', 'purple', 'orange', 'darkred',
    'darkblue', 'darkgreen', 'cadetblue', 'darkpurple',
    'pink', 'lightblue', 'lightgreen', 'gray',
]
# Réservée aux lieux où plusieurs films ont été tournés
SHARED_MARKER_COLOR = 'black'
# Teintes réelles des marqueurs Leaflet.awesome-markers, pour que la légende corresponde
MARKER_CSS_COLORS = {
    'red': '#d63e2a', 'blue': '#38aadd', 'green': '#72b026', 'purple': '#d252b9',
    'orange': '#f69730', 'darkred': '#a23336', 'darkblue': '#0067a3', 'darkgreen': '#728224',
    'cadetblue': '#436978', 'darkpurple': '#5b396b', 'pink': '#ff91ea', 'lightblue': '#8adaff',
    'lightgreen': '#bbf970', 'gray': '#575757', 'black': '#303030',
}
# Au-delà, une bulle de la carte du monde résume au lieu de tout lister
POPUP_MAX_FILMS = 10


# --- Texte sûr ------------------------------------------------------------------

def _safe(value):
    """
    Texte venu de Wikidata, prêt pour le HTML des cartes Folium.
    Folium insère bulles et infobulles telles quelles, l'infobulle dans un gabarit JS
    entre accents graves : on neutralise donc aussi ` et $ (sinon `${...}` s'exécute).
    """
    return escape('' if value is None else value).replace('`', '&#96;').replace('$', '&#36;')


def _link(url, text):
    """Lien depuis une bulle : la carte est une iframe, la page entière doit changer."""
    return f'<a href="{_safe(url)}" target="_parent">{text}</a>'


def film_label(film):
    year = f" ({film.release_date.year})" if film.release_date else ""
    return f"{_safe(film.title)}{year}"


def _film_link(film):
    return _link(reverse('film_detail', args=[film.wikidata_id]), film_label(film))


def _location_link(loc):
    return _link(reverse('location_detail', args=[loc.wikidata_id]), _safe(loc.name))


# --- Briques communes -----------------------------------------------------------

# Le monde n'apparaît qu'une fois : zoom minimum, tuiles non répétées et déplacement
# bloqué aux bords (latitudes ±85°, limite de la projection Web Mercator).
MIN_ZOOM = 2
WORLD_BOUNDS = {'min_lat': -85, 'max_lat': 85, 'min_lon': -180, 'max_lon': 180}


def _new_map(zoom=4):
    fmap = folium.Map(
        location=[20, 0], zoom_start=max(zoom, MIN_ZOOM), tiles=None,
        min_zoom=MIN_ZOOM, max_bounds=True, **WORLD_BOUNDS,
        world_copy_jump=False, max_bounds_viscosity=1.0,
    )
    # Folium ne transmet min_zoom qu'à la couche de tuiles : on le fixe aussi sur la carte
    fmap.options['minZoom'] = MIN_ZOOM
    folium.TileLayer(MAP_TILES, attr=MAP_ATTRIBUTION, min_zoom=MIN_ZOOM, no_wrap=True).add_to(fmap)
    # Regroupe les marqueurs proches ; ils se séparent en zoomant ou au clic sur le groupe
    cluster = MarkerCluster(options={'showCoverageOnHover': False, 'maxClusterRadius': 45}).add_to(fmap)
    return fmap, cluster


def _marker(cluster, loc, popup_lines, tooltip, color):
    folium.Marker(
        location=[loc.latitude, loc.longitude],
        popup=folium.Popup(
            '<div style="min-width:160px">' + '<br>'.join(popup_lines) + '</div>', max_width=280,
        ),
        tooltip=tooltip,
        icon=folium.Icon(color=color, icon='film', prefix='fa'),
    ).add_to(cluster)


def _fit_map(fmap, lats, lons):
    if not lats:
        return
    fmap.location = [sum(lats) / len(lats), sum(lons) / len(lons)]
    if len(lats) > 1:
        fmap.fit_bounds([[min(lats), min(lons)], [max(lats), max(lons)]])


def film_colors(films):
    """Une couleur de marqueur par film, dans l'ordre de la liste."""
    return {film.id: MARKER_COLORS[i % len(MARKER_COLORS)] for i, film in enumerate(films)}


def _add_film_legend(fmap, films, colors):
    """Légende en bas à droite de la carte : une pastille de couleur par film."""
    if not films:
        return
    dot = 'display:inline-block;width:12px;height:12px;border-radius:50%;margin-right:6px;'
    items = ''.join(
        f'<div style="margin:3px 0">'
        f'<span style="{dot}background:{MARKER_CSS_COLORS.get(colors[film.id], "#888")}"></span>{film_label(film)}'
        f'</div>'
        for film in films
    )
    legend_html = (
        '<div style="position:fixed;bottom:30px;right:10px;z-index:1000;'
        'background:white;padding:12px 16px;border-radius:8px;'
        'box-shadow:0 2px 8px rgba(0,0,0,.25);max-width:280px;'
        'max-height:320px;overflow-y:auto;font-size:13px;">'
        f'<strong style="display:block;margin-bottom:6px">{_safe(_("Films"))}</strong>'
        + items +
        '</div>'
    )
    fmap.get_root().html.add_child(folium.Element(legend_html))


def _group_by_location(locations):
    """{wikidata_id du lieu: (un ShootingLocation, [films])} pour les lieux géolocalisés."""
    by_location = {}
    for sl in locations:
        if sl.latitude is not None and sl.longitude is not None:
            entry = by_location.setdefault(sl.wikidata_id, (sl, []))
            if sl.film not in entry[1]:
                entry[1].append(sl.film)
    return by_location


def _films_tooltip(loc, films):
    if len(films) > 1:
        label = ngettext("%(count)d film", "%(count)d films", len(films)) % {'count': len(films)}
    else:
        label = films[0].title
    return f"{_safe(loc.name)} — {_safe(label)}"


# --- Cartes -----------------------------------------------------------------------

def build_film_map(film):
    """Carte d'un film : tous ses lieux en rouge."""
    fmap, cluster = _new_map()
    lats, lons = [], []
    for loc in film.locations.all():
        if loc.latitude is None or loc.longitude is None:
            continue
        lats.append(loc.latitude)
        lons.append(loc.longitude)
        _marker(
            cluster, loc,
            [f'<strong>{_location_link(loc)}</strong>', f'<em>{_safe(film.title)}</em>', _safe(loc.country)],
            f"{_safe(loc.name)} — {_safe(film.title)}",
            'red',
        )
    _fit_map(fmap, lats, lons)
    return fmap


def build_actor_map(films):
    """Carte d'un acteur : une couleur par film + légende. `films` doit précharger `locations`."""
    films = list(films)
    fmap, cluster = _new_map(zoom=3)
    colors = film_colors(films)
    lats, lons = [], []
    for film in films:
        for loc in film.locations.all():
            if loc.latitude is None or loc.longitude is None:
                continue
            lats.append(loc.latitude)
            lons.append(loc.longitude)
            _marker(
                cluster, loc,
                [f'<strong>{_location_link(loc)}</strong>',
                 f'<span style="color:#555"><em>{_film_link(film)}</em></span>', _safe(loc.country)],
                f"{_safe(loc.name)} — {_safe(film.title)}",
                colors[film.id],
            )
    _fit_map(fmap, lats, lons)
    _add_film_legend(fmap, films, colors)
    return fmap


def build_location_map(locations, films):
    """
    Carte « Films par lieu » : un marqueur par lieu. Seuls les films ayant au moins un lieu
    à eux seuls reçoivent une couleur ; les autres n'apparaissent que sur des marqueurs
    partagés (noirs) et en prennent la couleur dans la légende.
    """
    by_location = _group_by_location(locations)
    if not by_location:
        return None
    own = {loc_films[0].id for _loc, loc_films in by_location.values() if len(loc_films) == 1}
    colors = film_colors([f for f in films if f.id in own])
    colors.update({f.id: SHARED_MARKER_COLOR for f in films if f.id not in own})

    fmap, cluster = _new_map()
    lats, lons = [], []
    for loc, loc_films in by_location.values():
        lats.append(loc.latitude)
        lons.append(loc.longitude)
        shared = len(loc_films) > 1
        _marker(
            cluster, loc,
            [f'<strong>{_safe(loc.name)}</strong>', _safe(loc.country)]
            + [f'<em>{_film_link(f)}</em>' for f in loc_films],
            _films_tooltip(loc, loc_films),
            SHARED_MARKER_COLOR if shared else colors[loc_films[0].id],
        )
    _fit_map(fmap, lats, lons)
    _add_film_legend(fmap, [f for f in films if f.id in own] + [f for f in films if f.id not in own], colors)
    return fmap


def build_world_map():
    """Carte d'accueil : tous les lieux de tournage en base, rouges, ou noirs s'ils sont partagés."""
    by_location = _group_by_location(ShootingLocation.objects.select_related('film').order_by('film__title'))
    fmap, cluster = _new_map(zoom=2)
    for loc, loc_films in by_location.values():
        shown = [f'<em>{_film_link(f)}</em>' for f in loc_films[:POPUP_MAX_FILMS]]
        if len(loc_films) > POPUP_MAX_FILMS:
            more = len(loc_films) - POPUP_MAX_FILMS
            shown.append(_link(
                reverse('location_detail', args=[loc.wikidata_id]),
                _safe(ngettext("… et %(count)d autre film", "… et %(count)d autres films", more) % {'count': more}),
            ))
        _marker(
            cluster, loc,
            [f'<strong>{_location_link(loc)}</strong>', _safe(loc.country)] + shown,
            _films_tooltip(loc, loc_films),
            SHARED_MARKER_COLOR if len(loc_films) > 1 else 'red',
        )
    return fmap


# --- Cache ------------------------------------------------------------------------
# Une carte dépend des données et de la langue (légende, infobulles). Toute modification
# en base incrémente la version : les anciennes entrées ne sont plus jamais relues.

VERSION_KEY = 'maps:version'
# Empreinte du code qui dessine les cartes : modifier ce fichier ou mettre à jour folium
# change la clé, donc aucune carte construite par l'ancien code n'est resservie.
CODE_FINGERPRINT = hashlib.sha256(Path(__file__).read_bytes() + folium.__version__.encode()).hexdigest()[:12]


def _fresh_version():
    # Si la clé de version a disparu (cache purgé), on repart d'une valeur jamais utilisée
    return time.time_ns() // 1000


def _version():
    version = cache.get(VERSION_KEY)
    if version is None:
        cache.add(VERSION_KEY, _fresh_version(), timeout=None)
        version = cache.get(VERSION_KEY)
    return version


def cached_map_html(kind, key, builder):
    """HTML de la carte (iframe Folium), construit par builder() au premier appel."""
    digest = hashlib.sha256(str(key).encode()).hexdigest()[:32]
    cache_key = f'maps:{CODE_FINGERPRINT}:{_version()}:{kind}:{get_language()}:{digest}'
    html = cache.get(cache_key)
    if html is None:
        fmap = builder()
        html = fmap._repr_html_() if fmap is not None else ''
        cache.set(cache_key, html)
    return html or None


@receiver([post_save, post_delete], sender=Film)
@receiver([post_save, post_delete], sender=Actor)
@receiver([post_save, post_delete], sender=FilmActor)
@receiver([post_save, post_delete], sender=ShootingLocation)
def invalidate_maps(**kwargs):
    try:
        cache.incr(VERSION_KEY)
    except ValueError:  # clé absente (cache purgé)
        cache.set(VERSION_KEY, _fresh_version(), timeout=None)
