import random

from django.conf import settings
from django.shortcuts import render

from .errors import QUOTES_503

# Délai suggéré aux navigateurs et robots avant de revenir (en secondes)
MAINTENANCE_RETRY_AFTER = 120


class MaintenanceModeMiddleware:
    """
    Quand settings.MAINTENANCE_MODE est vrai, répond 503 avec la page « Tournage en pause ».
    L'admin Django, la page de connexion et le personnel connecté passent toujours,
    pour pouvoir travailler sur le site pendant la maintenance.
    """

    EXEMPT_PREFIXES = ('/admin/', '/login/', '/logout/', '/i18n/', '/static/')

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(settings, 'MAINTENANCE_MODE', False) and not self._exempt(request):
            response = render(request, '503.html', {'quote': random.choice(QUOTES_503)}, status=503)
            response['Retry-After'] = str(MAINTENANCE_RETRY_AFTER)
            return response
        return self.get_response(request)

    def _exempt(self, request):
        if request.path.startswith(self.EXEMPT_PREFIXES):
            return True
        user = getattr(request, 'user', None)
        return bool(user and user.is_authenticated and user.is_staff)
