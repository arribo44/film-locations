"""
Import des films et acteurs depuis Wikidata, partagé par les pages d'import
et par l'import de filmographie en tâche de fond.
"""
import logging
import threading
import time
from dataclasses import dataclass
from datetime import date, timedelta

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from .models import Actor, Film, FilmActor, ImportJob, ShootingLocation
from .wikidata_service import fetch_actor_data, fetch_actor_films_in_db, fetch_film_data, fetch_filmography_ids

logger = logging.getLogger(__name__)

# Un import qui n'a pas avancé depuis ce délai est considéré comme interrompu (serveur redémarré…)
JOB_STALE_AFTER = timedelta(minutes=10)
# Pause entre deux films, par politesse envers l'API Wikidata
JOB_PAUSE_SECONDS = 1.5
# Quand Wikidata limite le débit (HTTP 429, souvent « revenez dans 40 s »), on patiente
# puis on réessaie le même film : en tâche de fond, on a le temps.
JOB_RETRY_WAITS = (45, 90)


def parse_wikidata_date(value):
    """'1975-06-01' ou '1975' → date ; None si absente ou invalide."""
    if not value:
        return None
    try:
        parts = value.split('-')
        if len(parts) == 3:
            return date(int(parts[0]), int(parts[1]), int(parts[2]))
        if len(parts) == 1:
            return date(int(parts[0]), 1, 1)
    except (ValueError, IndexError):
        pass
    return None


def _non_empty(values):
    """Retire les valeurs vides : un ré-import n'efface jamais une donnée déjà en base."""
    return {k: v for k, v in values.items() if v is not None and v != ''}


@dataclass
class FilmImport:
    film: Film
    created: bool
    locations: int
    actors_linked: int


def import_film(wikidata_id):
    """Importe ou met à jour un film, ses lieux, et le lie aux acteurs déjà en base."""
    data = fetch_film_data(wikidata_id)
    film, created = Film.objects.update_or_create(
        wikidata_id=wikidata_id,
        defaults=_non_empty({
            'title': data['title'],
            'release_date': parse_wikidata_date(data.get('release_date')),
            'poster_url': data.get('poster_url', ''),
        }),
    )
    for loc in data.get('locations', []):
        ShootingLocation.objects.update_or_create(
            wikidata_id=loc['wikidata_id'],
            film=film,
            defaults=_non_empty({
                'name': loc['name'],
                'latitude': loc.get('latitude'),
                'longitude': loc.get('longitude'),
                'country': loc.get('country', ''),
            }),
        )
    actors_linked = 0
    cast_ids = data.get('cast_ids') or set()
    for actor in Actor.objects.filter(wikidata_id__in=cast_ids):
        _link, link_created = FilmActor.objects.get_or_create(film=film, actor=actor)
        actors_linked += link_created
    return FilmImport(film, created, len(data.get('locations', [])), actors_linked)


def import_actor(wikidata_id):
    """Importe ou met à jour un acteur (sans ses films). Retourne (acteur, créé)."""
    data = fetch_actor_data(wikidata_id)
    return Actor.objects.update_or_create(
        wikidata_id=wikidata_id,
        defaults=_non_empty({
            'name': data['name'],
            'birth_date': parse_wikidata_date(data.get('birth_date')),
            'photo_url': data.get('photo_url', ''),
        }),
    )


def link_actor_to_db_films(actor):
    """Lie l'acteur aux films en base où il figure au casting. Lève RuntimeError si Wikidata échoue."""
    matched = fetch_actor_films_in_db(actor.wikidata_id, list(Film.objects.values_list('wikidata_id', flat=True)))
    created = 0
    for film in Film.objects.filter(wikidata_id__in=matched):
        _link, link_created = FilmActor.objects.get_or_create(film=film, actor=actor)
        created += link_created
    return created


# --- Filmographie en tâche de fond -------------------------------------------------

def active_job(actor):
    """Import en cours pour cet acteur, s'il y en a un qui avance encore."""
    return (
        ImportJob.objects
        .filter(actor=actor, status__in=[ImportJob.Status.PENDING, ImportJob.Status.RUNNING],
                updated_at__gte=timezone.now() - JOB_STALE_AFTER)
        .first()
    )


def start_filmography_job(actor):
    """Crée et lance l'import ; si un import est déjà en cours pour l'acteur, le renvoie."""
    job = active_job(actor)
    if job:
        return job, False
    job = ImportJob.objects.create(actor=actor)
    if getattr(settings, 'IMPORT_JOBS_ASYNC', True):
        threading.Thread(target=_run_in_thread, args=(job.pk,), daemon=True, name=f'import-job-{job.pk}').start()
    else:
        run_filmography_job(job.pk)
    return job, True


def _run_in_thread(job_id):
    try:
        run_filmography_job(job_id)
    finally:
        close_old_connections()


def _is_rate_limited(error):
    return '429' in str(error) or 'Too Many Requests' in str(error)


def _import_with_retries(job, film_id):
    for wait in (*JOB_RETRY_WAITS, None):
        try:
            return import_film(film_id).film
        except RuntimeError as e:
            if wait is None or not _is_rate_limited(e):
                raise
            logger.info("Wikidata limite le débit : pause de %ss avant de réessayer %s", wait, film_id)
            # Le statut reste « en cours » et l'horodatage avance : l'import n'est pas jugé interrompu
            job.save(update_fields=['updated_at'])
            time.sleep(wait)


def run_filmography_job(job_id):
    job = ImportJob.objects.select_related('actor').get(pk=job_id)
    actor = job.actor
    job.status = ImportJob.Status.RUNNING
    job.save(update_fields=['status', 'updated_at'])
    try:
        film_ids = fetch_filmography_ids(actor.wikidata_id)
    except RuntimeError as e:
        job.status, job.message = ImportJob.Status.FAILED, str(e)
        job.save(update_fields=['status', 'message', 'updated_at'])
        return job

    known = set(Film.objects.filter(wikidata_id__in=film_ids).values_list('wikidata_id', flat=True))
    job.total = len(film_ids)
    job.save(update_fields=['total', 'updated_at'])

    for film_id in film_ids:
        try:
            if film_id in known:
                film = Film.objects.get(wikidata_id=film_id)
            else:
                film = _import_with_retries(job, film_id)
                job.imported += 1
                time.sleep(JOB_PAUSE_SECONDS)
            FilmActor.objects.get_or_create(film=film, actor=actor)
            job.current = film.title
        except Exception:
            logger.exception("Import de %s (filmographie de %s) impossible", film_id, actor.wikidata_id)
            job.errors += 1
        job.done += 1
        job.save(update_fields=['done', 'imported', 'errors', 'current', 'updated_at'])

    # Le résumé est composé à l'affichage, dans la langue du visiteur (le thread n'en a pas)
    job.status = ImportJob.Status.DONE
    job.current = ''
    job.save(update_fields=['status', 'current', 'updated_at'])
    return job
