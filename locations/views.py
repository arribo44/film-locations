import logging
import unicodedata
from functools import wraps

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Max, Min, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _, ngettext
from django.views.decorators.http import require_POST

from . import maps
from .errors import render_not_found
from .forms import ActorImportForm, ActorSearchForm, AdminImportForm, FilmSearchForm, LocationSearchForm
from .importer import import_actor, import_film, link_actor_to_db_films, start_filmography_job
from .models import Actor, Film, ImportJob, ShootingLocation
from .wikidata_service import search_wikidata

logger = logging.getLogger(__name__)

# Nombre d'entrées affichées d'emblée dans les listes « en base » ; le filtre interroge
# le serveur au-delà, pour ne pas envoyer des milliers de lignes à chaque page.
LIST_LIMIT = 100
# Résultats proposés quand une recherche par nom correspond à plusieurs films ou acteurs
CANDIDATES_LIMIT = 20


def staff_required(view):
    """Back office : connexion obligatoire, puis réservé au personnel (sinon page 403)."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def _norm(text):
    """Minuscules sans accents : « Écosse » → « ecosse »."""
    return unicodedata.normalize('NFD', text or '').encode('ascii', 'ignore').decode().casefold()


# --- Listes « en base » -----------------------------------------------------------

def _films_list():
    return Film.objects.annotate(n_locations=Count('locations')).order_by('title')


def _actors_list():
    return Actor.objects.annotate(n_films=Count('actor_films')).order_by('name')


def _all_locations():
    """Lieux distincts en base (un par identifiant Wikidata) avec leur nombre de films, triés par nom."""
    locations = (
        ShootingLocation.objects
        .values('wikidata_id')
        .annotate(name=Min('name'), country=Max('country'), n_films=Count('film', distinct=True))
    )
    # Tri en Python pour ignorer accents et casse (« Écosse » avec les E, pas après Z)
    return sorted(locations, key=lambda loc: _norm(loc['name']))


def _limited(items, active=None, key=lambda item: item):
    """Les LIST_LIMIT premiers éléments, plus l'élément actif s'il est plus loin dans la liste."""
    items = list(items)
    shown = items[:LIST_LIMIT]
    if active is not None and active not in [key(i) for i in shown]:
        shown = [i for i in items if key(i) == active][:1] + shown
    return shown, len(items)


LIST_KINDS = {
    'films': (_films_list, lambda f: f.title, 'includes/list_films.html'),
    'actors': (_actors_list, lambda a: a.name, 'includes/list_actors.html'),
    'locations': (_all_locations, lambda l: f"{l['name']} {l['country']}", 'includes/list_locations.html'),
}


def list_search(request, kind):
    """Filtre d'une liste « en base » côté serveur (quand elle dépasse LIST_LIMIT) : fragment HTML."""
    if kind not in LIST_KINDS:
        raise Http404
    source, text, template = LIST_KINDS[kind]
    q = _norm(request.GET.get('q', '').strip())
    items = [item for item in source() if q in _norm(text(item))]
    return render(request, template, {
        'items': items[:LIST_LIMIT],
        'more': max(0, len(items) - LIST_LIMIT),
        'active': request.GET.get('active', ''),
    })


def _list_context(name, items, total, kind):
    return {name: items, f'{name}_total': total, f'{name}_url': reverse('list_search', args=[kind])}


# --- Autocomplétion ----------------------------------------------------------------

def location_autocomplete(request):
    q = request.GET.get('q', '').strip()
    if len(q) < 2:
        return JsonResponse([], safe=False)

    names = (
        ShootingLocation.objects
        .filter(name__icontains=q)
        .values_list('name', flat=True)
        .distinct().order_by('name')[:8]
    )
    countries = (
        ShootingLocation.objects
        .filter(country__icontains=q)
        .exclude(country='')
        .values_list('country', flat=True)
        .distinct().order_by('country')[:5]
    )
    results = (
        [{'label': n, 'value': n} for n in names] +
        [{'label': _('%(country)s (pays)') % {'country': c}, 'value': c} for c in countries]
    )
    return JsonResponse(results, safe=False)


def actor_autocomplete(request):
    q = request.GET.get('q', '').strip()
    results = []
    if len(q) >= 2:
        actors = Actor.objects.filter(name__icontains=q).order_by('name')[:10]
        results = [{'name': a.name} for a in actors]
    return JsonResponse(results, safe=False)


def film_autocomplete(request):
    q = request.GET.get('q', '').strip()
    results = []
    if len(q) >= 2:
        films = Film.objects.filter(title__icontains=q).order_by('title')[:10]
        results = [{'title': f.title, 'wikidata_id': f.wikidata_id} for f in films]
    return JsonResponse(results, safe=False)


# --- Accueil -------------------------------------------------------------------------

def home_view(request):
    located = ShootingLocation.objects.exclude(latitude=None)
    context = {
        'page_title': _('Les lieux de tournage du cinéma'),
        'active_page': 'home',
        'stats': {
            'films': Film.objects.count(),
            'actors': Actor.objects.count(),
            'locations': located.values('wikidata_id').distinct().count(),
            'countries': ShootingLocation.objects.exclude(country='').values('country').distinct().count(),
        },
        'top_countries': (
            ShootingLocation.objects.exclude(country='')
            .values('country').annotate(n_films=Count('film', distinct=True)).order_by('-n_films', 'country')[:6]
        ),
        'recent_films': Film.objects.annotate(n_locations=Count('locations')).order_by('-created_at')[:6],
        'map_html': maps.cached_map_html('world', 'all', maps.build_world_map) if located.exists() else None,
    }
    return render(request, 'locations/home.html', context)


# --- Carte d'un film ---------------------------------------------------------------

def _render_film_map(request, form, film=None, error=None, candidates=()):
    locations = film.locations.all() if film else []
    films, total = _limited(_films_list(), active=film.pk if film else None, key=lambda f: f.pk)
    context = {
        'form': form,
        'film': film,
        'locations': locations,
        'map_html': maps.cached_map_html('film', film.wikidata_id, lambda: maps.build_film_map(film)) if film else None,
        'error': error,
        'candidates': candidates,
        'page_title': _('Carte des lieux de tournage'),
        'active_page': 'film_map',
        **_list_context('all_films', films, total, 'films'),
    }
    return render(request, 'locations/film_map.html', context)


def film_map_view(request):
    form = FilmSearchForm(request.GET or None)
    error, candidates = None, []

    if form.is_valid():
        wikidata_id = form.cleaned_data.get('wikidata_id', '').strip().upper()
        query = form.cleaned_data.get('query', '').strip()

        if wikidata_id:
            if Film.objects.filter(wikidata_id=wikidata_id).exists():
                return redirect('film_detail', wikidata_id)
            error = _("Le film %(id)s n'est pas encore dans la base de données. Utilisez la page d'import pour l'ajouter.") % {'id': wikidata_id}
        elif query:
            films_qs = Film.objects.filter(title__icontains=query).order_by('title', 'release_date')
            exact = list(films_qs.filter(title__iexact=query)[:2])
            matches = list(films_qs[:CANDIDATES_LIMIT + 1])
            if len(exact) == 1 or len(matches) == 1:
                return redirect('film_detail', (exact or matches)[0].wikidata_id)
            if matches:
                candidates = matches
            else:
                error = _("Aucun film trouvé pour « %(query)s ». Importez d'abord le film via la page d'import admin.") % {'query': query}

    return _render_film_map(request, form, error=error, candidates=candidates)


def _missing(request, kind, wikidata_id, import_view=None):
    """404 sur le thème du site pour un film, acteur ou lieu absent de la base."""
    can_import = import_view and request.user.is_authenticated and request.user.is_staff
    return render_not_found(request, missing={
        'kind': kind,
        'wikidata_id': wikidata_id,
        'wikidata_url': f'https://www.wikidata.org/wiki/{wikidata_id}',
        'import_url': f"{reverse(import_view)}?wikidata_id={wikidata_id}" if can_import else None,
    })


def film_detail(request, wikidata_id):
    film = Film.objects.filter(wikidata_id=wikidata_id).first()
    if film is None:
        return _missing(request, 'film', wikidata_id, 'admin_import')
    return _render_film_map(request, FilmSearchForm(), film=film)


# --- Carte d'un acteur --------------------------------------------------------------

def _render_actor_map(request, form, actor=None, error=None, candidates=()):
    films, locations, map_html = [], [], None
    if actor:
        films = Film.objects.filter(film_actors__actor=actor)
        locations = ShootingLocation.objects.filter(film__in=films).select_related('film')
        films_with_locs = films.filter(locations__latitude__isnull=False).distinct().prefetch_related('locations')
        if films_with_locs.exists():
            map_html = maps.cached_map_html(
                'actor', actor.wikidata_id, lambda: maps.build_actor_map(films_with_locs),
            )
        else:
            error = _("Aucun lieu de tournage trouvé pour %(name)s. Vérifiez que ses films ont été importés avec leurs lieux.") % {'name': actor.name}

    actors, total = _limited(_actors_list(), active=actor.pk if actor else None, key=lambda a: a.pk)
    context = {
        'form': form,
        'actor': actor,
        'films': films,
        'locations': locations,
        'map_html': map_html,
        'error': error,
        'candidates': candidates,
        'page_title': _("Carte des tournages d'un acteur"),
        'active_page': 'actor_map',
        **_list_context('all_actors', actors, total, 'actors'),
    }
    return render(request, 'locations/actor_map.html', context)


def actor_map_view(request):
    form = ActorSearchForm(request.GET or None)
    error, candidates = None, []

    if form.is_valid():
        actor_name = form.cleaned_data.get('actor_name', '').strip()
        # Anciens liens : l'identifiant mène maintenant à l'adresse partageable /actor/Q…/
        actor_id = request.GET.get('actor_id', '').strip().upper()

        if actor_id and Actor.objects.filter(wikidata_id=actor_id).exists():
            return redirect('actor_detail', actor_id)
        if actor_name and not actor_id:
            actors_qs = Actor.objects.filter(name__icontains=actor_name).order_by('name')
            exact = list(actors_qs.filter(name__iexact=actor_name)[:2])
            matches = list(actors_qs[:CANDIDATES_LIMIT + 1])
            if len(exact) == 1 or len(matches) == 1:
                return redirect('actor_detail', (exact or matches)[0].wikidata_id)
            if matches:
                candidates = matches
        if (actor_id or actor_name) and not candidates:
            error = _("Acteur « %(name)s » non trouvé dans la base de données. Importez d'abord ses films via la page d'import admin.") % {'name': actor_name or actor_id}

    return _render_actor_map(request, form, error=error, candidates=candidates)


def actor_detail(request, wikidata_id):
    actor = Actor.objects.filter(wikidata_id=wikidata_id).first()
    if actor is None:
        return _missing(request, 'actor', wikidata_id, 'actor_import')
    return _render_actor_map(request, ActorSearchForm(), actor=actor)


# --- Films par lieu -----------------------------------------------------------------

def _render_location_films(request, form, sls=None, cache_key=None, location_id='', error=None):
    films, map_html = [], None
    if sls is not None:
        sls = list(sls.select_related('film').order_by('name', 'film__title'))
        # Films trouvés, du plus récent au plus ancien (même ordre que la carte d'un acteur)
        films = sorted(
            {sl.film for sl in sls},
            key=lambda f: (f.release_date is None, -(f.release_date.toordinal() if f.release_date else 0), f.title),
        )
        map_html = maps.cached_map_html('location', cache_key, lambda: maps.build_location_map(sls, films))

    locations, total = _limited(_all_locations(), active=location_id or None, key=lambda l: l['wikidata_id'])
    context = {
        'form': form,
        'films': films,
        'map_html': map_html,
        'error': error,
        'page_title': _('Films par lieu de tournage'),
        'active_page': 'location_films',
        'location_id': location_id,
        **_list_context('all_locations', locations, total, 'locations'),
    }
    return render(request, 'locations/location_films.html', context)


def location_films_view(request):
    form = LocationSearchForm(request.GET or None)

    if form.is_valid():
        location_name = form.cleaned_data.get('location_name', '').strip()
        location_id = request.GET.get('location_id', '').strip().upper()

        if location_id and ShootingLocation.objects.filter(wikidata_id=location_id).exists():
            return redirect('location_detail', location_id)
        if location_name and not location_id:
            sls = ShootingLocation.objects.filter(Q(name__icontains=location_name) | Q(country__icontains=location_name))
            if sls.exists():
                return _render_location_films(request, form, sls, cache_key=('name', _norm(location_name)))
        if location_name or location_id:
            error = _("Aucun lieu de tournage trouvé pour « %(name)s ».") % {'name': location_name or location_id}
            return _render_location_films(request, form, error=error)

    return _render_location_films(request, form)


def location_detail(request, wikidata_id):
    sls = ShootingLocation.objects.filter(wikidata_id=wikidata_id)
    if not sls.exists():
        return _missing(request, 'location', wikidata_id)
    return _render_location_films(request, LocationSearchForm(), sls, cache_key=('id', wikidata_id), location_id=wikidata_id)


# --- Back office ----------------------------------------------------------------------

def _unexpected_error(request, message):
    """Le détail technique va dans les journaux, pas dans la page."""
    logger.exception("Import Wikidata : erreur inattendue")
    messages.error(request, message)


@staff_required
def admin_import_view(request):
    form = AdminImportForm(request.POST or None, initial={'wikidata_id': request.GET.get('wikidata_id', '')[:20]})
    imported_film = None
    import_stats = {}

    if request.method == 'POST' and form.is_valid():
        try:
            result = import_film(form.cleaned_data['wikidata_id'])
            film = imported_film = result.film
            import_stats = {
                'film_created': result.created,
                'locations': result.locations,
                'actors_linked': result.actors_linked,
            }
            if result.created:
                msg = _("Film « %(title)s » importé avec succès !") % {'title': film.title}
            else:
                msg = _("Film « %(title)s » mis à jour avec succès !") % {'title': film.title}
            msg += " " + ngettext(
                "%(count)d lieu enregistré.",
                "%(count)d lieux enregistrés.",
                result.locations,
            ) % {'count': result.locations}
            if result.actors_linked:
                msg += " " + ngettext(
                    "%(count)d acteur déjà en base lié automatiquement.",
                    "%(count)d acteurs déjà en base liés automatiquement.",
                    result.actors_linked,
                ) % {'count': result.actors_linked}
            messages.success(request, msg)
            form = AdminImportForm()
        except (ValueError, RuntimeError) as e:
            messages.error(request, str(e))
        except Exception:
            _unexpected_error(request, _("Erreur inattendue lors de l'import. Le détail a été enregistré dans les journaux."))

    context = {
        'form': form,
        'imported_film': imported_film,
        'import_stats': import_stats,
        'page_title': _("Import de données Wikidata"),
        'active_page': 'admin_import',
        'section': 'back',
        'recent_films': Film.objects.annotate(n_locations=Count('locations')).order_by('-updated_at', '-created_at')[:10],
        'search_kind': 'film',
    }
    return render(request, 'locations/admin_import.html', context)


@staff_required
def actor_import_view(request):
    form = ActorImportForm(request.POST or None, initial={'wikidata_id': request.GET.get('wikidata_id', '')[:20]})
    imported_actor = None
    import_stats = {}

    if request.method == 'POST' and form.is_valid():
        try:
            actor, actor_created = import_actor(form.cleaned_data['wikidata_id'])
            imported_actor = actor

            # Croiser avec le casting des films déjà en base
            links_checked = True
            try:
                links_created = link_actor_to_db_films(actor)
            except RuntimeError as e:
                links_created, links_checked = 0, False
                messages.warning(request, _(
                    "Les films de « %(name)s » n'ont pas pu être vérifiés (%(error)s). Relancez le ré-import plus tard."
                ) % {'name': actor.name, 'error': e})

            import_stats = {'actor_created': actor_created, 'films_linked': links_created}
            if actor_created:
                msg = _("Acteur « %(name)s » importé avec succès !") % {'name': actor.name}
            else:
                msg = _("Acteur « %(name)s » mis à jour avec succès !") % {'name': actor.name}
            if links_created:
                msg += " " + ngettext(
                    "%(count)d film en base lié.",
                    "%(count)d films en base liés.",
                    links_created,
                ) % {'count': links_created}
            elif links_checked and not actor.actor_films.exists():
                msg += " " + _("Aucun film en base ne correspond à sa filmographie.")
            messages.success(request, msg)
            form = ActorImportForm()
        except (ValueError, RuntimeError) as e:
            messages.error(request, str(e))
        except Exception:
            _unexpected_error(request, _("Erreur inattendue lors de l'import. Le détail a été enregistré dans les journaux."))

    context = {
        'form': form,
        'imported_actor': imported_actor,
        'import_stats': import_stats,
        'page_title': _("Import acteur Wikidata"),
        'active_page': 'actor_import',
        'section': 'back',
        'recent_actors': Actor.objects.annotate(n_films=Count('actor_films')).order_by('-updated_at', '-id')[:10],
        'jobs': ImportJob.objects.select_related('actor')[:5],
        'search_kind': 'actor',
    }
    return render(request, 'locations/actor_import.html', context)


@staff_required
@require_POST
def actor_filmography_view(request, pk):
    actor = get_object_or_404(Actor, pk=pk)
    _job, created = start_filmography_job(actor)
    if created:
        messages.info(request, _("Import de la filmographie de « %(name)s » lancé.") % {'name': actor.name})
    else:
        messages.info(request, _("La filmographie de « %(name)s » est déjà en cours d'import.") % {'name': actor.name})
    return redirect(reverse('actor_import') + '#jobs')


def _job_summary(job):
    if job.status == ImportJob.Status.FAILED:
        return _("Échec : %(error)s") % {'error': job.message}
    if job.status != ImportJob.Status.DONE:
        return job.current
    summary = ngettext(
        "%(count)d nouveau film importé.", "%(count)d nouveaux films importés.", job.imported,
    ) % {'count': job.imported}
    if job.errors:
        summary += " " + ngettext(
            "%(count)d film n'a pas pu être importé.", "%(count)d films n'ont pas pu être importés.", job.errors,
        ) % {'count': job.errors}
    return summary


@staff_required
def import_job_status(request, pk):
    job = get_object_or_404(ImportJob, pk=pk)
    return JsonResponse({
        'status': job.status,
        'status_label': job.get_status_display(),
        'active': job.is_active,
        'percent': job.percent,
        'done': job.done,
        'total': job.total,
        'summary': _job_summary(job),
    })


@staff_required
def wikidata_search_view(request):
    """Recherche par nom sur Wikidata, pour trouver l'identifiant à importer."""
    kind = request.GET.get('kind', '')
    q = request.GET.get('q', '').strip()[:100]
    if kind not in ('film', 'actor') or len(q) < 2:
        return JsonResponse({'results': []})
    try:
        results = search_wikidata(q, kind)
    except Exception:
        logger.exception("Recherche Wikidata impossible")
        return JsonResponse({'error': _("Wikidata ne répond pas, réessayez dans un instant.")}, status=502)
    known = set((Film if kind == 'film' else Actor).objects.filter(
        wikidata_id__in=[r['wikidata_id'] for r in results]).values_list('wikidata_id', flat=True))
    for r in results:
        r['in_db'] = r['wikidata_id'] in known
    return JsonResponse({'results': results})


@staff_required
@require_POST
def film_delete_view(request, pk):
    film = Film.objects.filter(pk=pk).first()
    if film:
        title = film.title
        film.delete()
        messages.success(request, _("Film « %(title)s » supprimé.") % {'title': title})
    return redirect('admin_import')


@staff_required
@require_POST
def actor_delete_view(request, pk):
    actor = Actor.objects.filter(pk=pk).first()
    if actor:
        name = actor.name
        actor.delete()
        messages.success(request, _("Acteur « %(name)s » supprimé.") % {'name': name})
    return redirect('actor_import')
