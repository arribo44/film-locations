"""
Pages d'erreur sur le thème du tournage : une réplique tirée au hasard à chaque affichage,
et sur la 404 un vrai lieu de tournage de la base pour repartir en repérage.
"""
import logging
import random

from django.db import DatabaseError
from django.db.models import Count
from django.http import HttpResponseServerError
from django.shortcuts import render
from django.template import loader
from django.utils.translation import gettext_lazy as _

from .context_processors import app_version
from .models import ShootingLocation

logger = logging.getLogger(__name__)

QUOTES_404 = [
    _("Le repéreur s'est encore trompé de continent."),
    _("Ce décor a été démonté hier soir."),
    _("Scène coupée au montage final."),
    _("Le GPS de l'équipe indiquait « tout droit » depuis trois jours."),
    _("Le producteur a refusé le budget pour ce lieu."),
    _("L'assistant a rangé la page du scénario dans le mauvais carton."),
]

QUOTES_500 = [
    _("Prise 37… l'acteur a encore oublié son texte."),
    _("Le perchman est entré dans le champ. Encore."),
    _("Fou rire général sur le plateau : on la refait."),
    _("Le chien devait s'asseoir. Il est parti avec le clap."),
    _("Quelqu'un a branché la machine à café sur le groupe électrogène."),
]

QUOTES_503 = [
    _("Le chef opérateur cherche encore la bonne lumière."),
    _("Les décorateurs finissent de repeindre le saloon."),
    _("Pause cantine : l'équipe revient après le dessert."),
]

QUOTES_403 = [
    _("Tournage à huis clos : seule l'équipe passe le cordon."),
    _("Le vigile ne vous trouve pas sur la feuille de service."),
    _("Badge « équipe technique » obligatoire au-delà de cette porte."),
]


def _random_location():
    """Un lieu géolocalisé de la base et son nombre de films ; None si la base ne répond pas."""
    try:
        loc = ShootingLocation.objects.exclude(latitude=None).select_related('film').order_by('?').first()
        if loc is None:
            return None
        films = (
            ShootingLocation.objects.filter(wikidata_id=loc.wikidata_id)
            .aggregate(n=Count('film', distinct=True))['n']
        )
        return {'location': loc, 'n_films': films}
    except DatabaseError:
        logger.warning("Page 404 : base indisponible, pas de lieu suggéré")
        return None


def render_not_found(request, missing=None):
    """
    Page 404 du site. `missing` décrit un film, acteur ou lieu demandé par son adresse
    (/film/Q…/) mais absent de la base : la page le dit et propose Wikidata ou l'import.
    Rendue directement par les vues concernées, elle s'affiche aussi en mode debug.
    """
    context = {
        'request_path': request.path,
        'quote': random.choice(QUOTES_404),
        'suggestion': _random_location(),
        'missing': missing,
    }
    return render(request, '404.html', context, status=404)


def page_not_found(request, exception):
    return render_not_found(request)


def permission_denied(request, exception):
    return render(request, '403.html', {'quote': random.choice(QUOTES_403)}, status=403)


def server_error(request):
    # Comme la vue par défaut de Django : aucun processeur de contexte, aucune requête en base.
    try:
        context = {'quote': random.choice(QUOTES_500), **app_version(request)}
        html = loader.get_template('500.html').render(context)
    except Exception:
        logger.exception("La page 500 elle-même n'a pas pu être affichée")
        html = '<h1>Server Error (500)</h1>'
    return HttpResponseServerError(html)
