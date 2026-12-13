from django.apps import AppConfig


class LocationsConfig(AppConfig):
    name = 'locations'

    def ready(self):
        from . import maps  # noqa: F401  (signaux d'invalidation du cache des cartes)
