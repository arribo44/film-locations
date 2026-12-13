from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase, override_settings
from django.views.defaults import server_error


class ErrorPagesTests(TestCase):
    def test_404_uses_film_themed_page(self):
        response = self.client.get('/ce-decor-nexiste-pas/')
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')
        self.assertContains(response, '404', status_code=404)
        self.assertContains(response, 'href="/film-map/"', status_code=404)

    def test_500_renders_without_context(self):
        response = server_error(RequestFactory().get('/'))
        self.assertEqual(response.status_code, 500)
        self.assertIn(b'500', response.content)

    @override_settings(MAINTENANCE_MODE=True)
    def test_maintenance_returns_503_for_public(self):
        response = self.client.get('/film-map/')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response['Retry-After'], '120')
        self.assertTemplateUsed(response, '503.html')

    @override_settings(MAINTENANCE_MODE=True)
    def test_maintenance_lets_login_and_staff_through(self):
        self.assertEqual(self.client.get('/login/').status_code, 200)
        staff = User.objects.create_user('chef', password='x', is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get('/film-map/').status_code, 200)

    def test_no_maintenance_by_default(self):
        self.assertEqual(self.client.get('/film-map/').status_code, 200)


from .models import Actor, Film, FilmActor, ShootingLocation
from .views import _build_actor_map, _build_map

# Libellés piégés, comme on pourrait en trouver sur Wikidata (modifiable par tous)
EVIL_HTML = '<img src=x onerror=alert(1)>'
EVIL_JS = '`+alert(2)+`${alert(3)}'


class MapXssTests(TestCase):
    def setUp(self):
        self.film = Film.objects.create(wikidata_id='Q1', title=EVIL_HTML + EVIL_JS)
        ShootingLocation.objects.create(
            wikidata_id='Q2', name=EVIL_HTML, country=EVIL_JS, latitude=48.8, longitude=2.3, film=self.film,
        )
        actor = Actor.objects.create(wikidata_id='Q3', name='Acteur')
        FilmActor.objects.create(film=self.film, actor=actor)

    def assert_inert(self, html):
        """Le document de la carte (contenu de l'iframe) ne contient aucune donnée active."""
        self.assertNotIn('<img src=x', html)
        self.assertNotIn('`+alert', html)
        self.assertNotIn('${alert', html)

    def test_film_map_escapes_popup_and_tooltip(self):
        self.assert_inert(_build_map(self.film.locations.all()).get_root().render())

    def test_actor_map_escapes_popup_tooltip_and_legend(self):
        self.assert_inert(_build_actor_map(Film.objects.all()).get_root().render())

    def test_location_films_map_escapes_everything(self):
        response = self.client.get('/location-films/', {'location_id': 'Q2'})
        self.assertEqual(response.status_code, 200)
        # La page échappe une fois pour l'attribut srcdoc : on retire cette couche avant de vérifier
        import html
        self.assert_inert(html.unescape(response.context['map_html']))
