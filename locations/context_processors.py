from film_locations import RELEASES_URL, __version__


def app_version(request):
    """Version affichée en bas à droite de chaque page, liée à sa release GitHub."""
    return {'app_version': __version__, 'app_release_url': f'{RELEASES_URL}/tag/v{__version__}'}
