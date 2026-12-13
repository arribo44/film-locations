import html
from datetime import date
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from . import maps, views
from .errors import server_error
from .importer import import_film, start_filmography_job
from .models import Actor, Film, FilmActor, ImportJob, ShootingLocation
from .wikidata_service import search_wikidata

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


@override_settings(CACHES=LOCMEM, IMPORT_JOBS_ASYNC=False)
class BaseTestCase(TestCase):
    def setUp(self):
        cache.clear()

    def make_film(self, qid='Q1', title='Inception', locations=(('Q90', 'Paris', 'France', 48.85, 2.35),)):
        film = Film.objects.create(wikidata_id=qid, title=title, release_date=date(2010, 7, 8))
        for loc_id, name, country, lat, lon in locations:
            ShootingLocation.objects.create(
                wikidata_id=loc_id, name=name, country=country, latitude=lat, longitude=lon, film=film,
            )
        return film

    def login_staff(self):
        user = User.objects.create_user('chef', password='x', is_staff=True)
        self.client.force_login(user)
        return user


# --- Pages d'erreur ------------------------------------------------------------------

class ErrorPagesTests(BaseTestCase):
    def test_404_suggests_a_real_location(self):
        self.make_film()
        response = self.client.get('/ce-decor-nexiste-pas/')
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')
        self.assertContains(response, '0° N', status_code=404)
        self.assertContains(response, reverse('location_detail', args=['Q90']), status_code=404)
        self.assertIn(response.context['quote'], [str(q) for q in __import__('locations.errors').errors.QUOTES_404])

    def test_404_without_locations(self):
        response = self.client.get('/rien/')
        self.assertEqual(response.status_code, 404)
        self.assertIsNone(response.context['suggestion'])

    def test_unknown_film_url_is_404(self):
        self.assertEqual(self.client.get('/film/Q999/').status_code, 404)

    @override_settings(DEBUG=True)
    def test_unknown_film_shows_themed_page_even_in_debug(self):
        response = self.client.get('/film/Q186026755/')
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')
        self.assertContains(response, 'Q186026755', status_code=404)
        self.assertContains(response, 'https://www.wikidata.org/wiki/Q186026755', status_code=404)
        # Pas de bouton d'import pour le public
        self.assertNotContains(response, '/admin-import/?wikidata_id=', status_code=404)

    def test_unknown_actor_and_location_pages(self):
        for url, kind in (('/actor/Q123/', 'actor'), ('/location/Q456/', 'location')):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.context['missing']['kind'], kind)

    def test_staff_gets_prefilled_import_link(self):
        self.login_staff()
        response = self.client.get('/film/Q186026755/')
        self.assertContains(response, '/admin-import/?wikidata_id=Q186026755', status_code=404)
        form_page = self.client.get('/admin-import/?wikidata_id=Q186026755')
        self.assertContains(form_page, 'value="Q186026755"')

    def test_500_renders_without_database_or_context(self):
        response = server_error(RequestFactory().get('/'))
        self.assertEqual(response.status_code, 500)
        self.assertIn(b'500', response.content)
        self.assertIn(b'burn', response.content)

    @override_settings(MAINTENANCE_MODE=True)
    def test_maintenance_returns_503_for_public(self):
        response = self.client.get('/film-map/')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response['Retry-After'], '120')
        self.assertTemplateUsed(response, '503.html')

    @override_settings(MAINTENANCE_MODE=True)
    def test_maintenance_lets_login_and_staff_through(self):
        self.assertEqual(self.client.get('/login/').status_code, 200)
        self.login_staff()
        self.assertEqual(self.client.get('/film-map/').status_code, 200)

    def test_no_maintenance_by_default(self):
        self.assertEqual(self.client.get('/film-map/').status_code, 200)


# --- Sécurité ----------------------------------------------------------------------------

EVIL_HTML = '<img src=x onerror=alert(1)>'
EVIL_JS = '`+alert(2)+`${alert(3)}'


class MapXssTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.film = self.make_film(title=EVIL_HTML + EVIL_JS, locations=[('Q2', EVIL_HTML, EVIL_JS, 48.8, 2.3)])
        FilmActor.objects.create(film=self.film, actor=Actor.objects.create(wikidata_id='Q3', name='Acteur'))

    def assert_inert(self, document):
        """Le document de la carte (contenu de l'iframe) ne contient aucune donnée active."""
        self.assertNotIn('<img src=x', document)
        self.assertNotIn('`+alert', document)
        self.assertNotIn('${alert', document)

    def test_film_map(self):
        self.assert_inert(maps.build_film_map(self.film).get_root().render())

    def test_actor_map(self):
        films = Film.objects.prefetch_related('locations')
        self.assert_inert(maps.build_actor_map(films).get_root().render())

    def test_location_and_world_maps(self):
        sls = ShootingLocation.objects.select_related('film')
        self.assert_inert(maps.build_location_map(list(sls), [self.film]).get_root().render())
        self.assert_inert(maps.build_world_map().get_root().render())

    def test_rendered_page(self):
        response = self.client.get(reverse('location_detail', args=['Q2']))
        self.assertEqual(response.status_code, 200)
        # La page échappe une fois pour l'attribut srcdoc : on retire cette couche avant de vérifier
        self.assert_inert(html.unescape(response.context['map_html']))


class BackOfficeAccessTests(BaseTestCase):
    def test_anonymous_is_sent_to_login(self):
        response = self.client.get(reverse('admin_import'))
        self.assertRedirects(response, reverse('login') + '?next=' + reverse('admin_import'))

    def test_non_staff_gets_403(self):
        self.client.force_login(User.objects.create_user('figurant', password='x'))
        for name in ('admin_import', 'actor_import', 'wikidata_search'):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 403, name)
        self.assertTemplateUsed(response, '403.html')

    def test_delete_requires_post(self):
        film = self.make_film()
        self.login_staff()
        self.assertEqual(self.client.get(reverse('film_delete', args=[film.pk])).status_code, 405)
        self.client.post(reverse('film_delete', args=[film.pk]))
        self.assertFalse(Film.objects.exists())

    def test_login_lockout_after_five_failures(self):
        User.objects.create_user('chef', password='le-bon')
        for _ in range(5):
            self.client.post(reverse('login'), {'username': 'chef', 'password': 'faux'})
        response = self.client.post(reverse('login'), {'username': 'chef', 'password': 'le-bon'})
        self.assertEqual(response.status_code, 429)
        self.assertTemplateUsed(response, 'errors/lockout.html')

    def test_security_headers(self):
        response = self.client.get(reverse('film_map'))
        csp = response['Content-Security-Policy']
        self.assertIn("object-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertEqual(response['X-Frame-Options'], 'DENY')


class WikidataSearchTests(BaseTestCase):
    def test_search_text_is_sanitized(self):
        with mock.patch('locations.wikidata_service._search_ids', return_value=[]) as search:
            search_wikidata('Skyfall" haswbstatement:P31=Q5 OR }', 'film')
        query = search.call_args[0][0]
        self.assertNotIn('"', query)
        self.assertNotIn('}', query)
        self.assertTrue(query.endswith('haswbstatement:P31=Q11424'))

    def test_search_view_marks_films_in_db(self):
        self.make_film(qid='Q4941', title='Skyfall')
        self.login_staff()
        results = [{'wikidata_id': 'Q4941', 'label': 'Skyfall', 'description': 'film de 2012'},
                   {'wikidata_id': 'Q2', 'label': 'Autre', 'description': ''}]
        with mock.patch('locations.views.search_wikidata', return_value=results):
            data = self.client.get(reverse('wikidata_search'), {'kind': 'film', 'q': 'skyfall'}).json()
        self.assertEqual([r['in_db'] for r in data['results']], [True, False])


# --- Fonctionnel -------------------------------------------------------------------------

class ShareableUrlTests(BaseTestCase):
    def test_detail_pages(self):
        film = self.make_film()
        actor = Actor.objects.create(wikidata_id='Q5', name='Marion Cotillard')
        FilmActor.objects.create(film=film, actor=actor)
        for url in ('/film/Q1/', '/actor/Q5/', '/location/Q90/'):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertIsNotNone(response.context['map_html'], url)

    def test_old_query_links_redirect(self):
        self.make_film()
        Actor.objects.create(wikidata_id='Q5', name='Marion Cotillard')
        self.assertRedirects(self.client.get('/film-map/?wikidata_id=q1'), '/film/Q1/')
        self.assertRedirects(self.client.get('/actor-map/?actor_id=Q5'), '/actor/Q5/', target_status_code=200)
        self.assertRedirects(self.client.get('/location-films/?location_id=Q90'), '/location/Q90/')

    def test_ambiguous_title_lists_candidates(self):
        self.make_film(qid='Q10', title='Batman', locations=[])
        self.make_film(qid='Q11', title='Batman Begins', locations=[])
        self.make_film(qid='Q12', title='The Batman', locations=[])
        # Titre exact unique : on y va directement
        self.assertRedirects(self.client.get('/film-map/', {'query': 'batman'}), '/film/Q10/')
        response = self.client.get('/film-map/', {'query': 'batma'})
        self.assertEqual(len(response.context['candidates']), 3)
        self.assertContains(response, '/film/Q12/')

    def test_single_partial_match_redirects(self):
        self.make_film(qid='Q20', title='Le Fabuleux Destin d’Amélie Poulain')
        self.assertRedirects(self.client.get('/film-map/', {'query': 'fabuleux'}), '/film/Q20/')


class ListTests(BaseTestCase):
    def test_long_lists_are_truncated_and_searchable(self):
        Film.objects.bulk_create(Film(wikidata_id=f'Q{1000 + i}', title=f'Film {i:03d}') for i in range(views.LIST_LIMIT + 20))
        Film.objects.create(wikidata_id='Q9', title='Écosse secrète')
        response = self.client.get(reverse('film_map'))
        self.assertEqual(len(response.context['all_films']), views.LIST_LIMIT)
        self.assertEqual(response.context['all_films_total'], views.LIST_LIMIT + 21)
        # Recherche serveur sans accents ni casse
        fragment = self.client.get(reverse('list_search', args=['films']), {'q': 'ecosse'})
        self.assertContains(fragment, '/film/Q9/')
        self.assertNotContains(fragment, '/film/Q1000/')

    def test_selected_item_is_always_shown(self):
        Film.objects.bulk_create(Film(wikidata_id=f'Q{1000 + i}', title=f'A{i:03d}') for i in range(views.LIST_LIMIT))
        self.make_film(qid='Q2', title='Zorro')
        response = self.client.get('/film/Q2/')
        self.assertIn('Q2', [f.wikidata_id for f in response.context['all_films']])

    def test_unknown_list_kind(self):
        self.assertEqual(self.client.get('/lists/secrets/').status_code, 404)


class HomeTests(BaseTestCase):
    def test_home_shows_stats_and_world_map(self):
        self.make_film(locations=[('Q90', 'Paris', 'France', 48.85, 2.35), ('Q220', 'Rome', 'Italie', 41.9, 12.5)])
        self.make_film(qid='Q2', title='Ratatouille')
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['stats'], {'films': 2, 'actors': 0, 'locations': 2, 'countries': 2})
        self.assertEqual(response.context['top_countries'][0]['country'], 'France')
        self.assertIsNotNone(response.context['map_html'])

    def test_empty_home(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['map_html'])


class MapOptionsTests(BaseTestCase):
    def test_world_is_not_repeated(self):
        js = maps.build_film_map(self.make_film()).get_root().render()
        map_options = js[js.index('L.map('):js.index('L.tileLayer(')].replace('\n', '')
        tile_options = js[js.index('L.tileLayer('):]
        self.assertIn('"minZoom": 2', map_options)
        self.assertIn('"maxBounds": [[-85,-180,],[85,180,],]', map_options)
        self.assertIn('"maxBoundsViscosity": 1.0', map_options)
        self.assertIn('"worldCopyJump": false', map_options)
        self.assertIn('"noWrap": true', tile_options)


class MapCacheTests(BaseTestCase):
    def test_map_is_cached_and_invalidated_on_change(self):
        film = self.make_film()
        with mock.patch('locations.maps.build_film_map', wraps=maps.build_film_map) as build:
            self.client.get('/film/Q1/')
            self.client.get('/film/Q1/')
            self.assertEqual(build.call_count, 1)
            ShootingLocation.objects.create(wikidata_id='Q84', name='Londres', latitude=51.5, longitude=-0.1, film=film)
            response = self.client.get('/film/Q1/')
            self.assertEqual(build.call_count, 2)
        self.assertIn('Londres', html.unescape(response.context['map_html']))

    def test_cache_depends_on_map_code(self):
        self.make_film()
        with mock.patch('locations.maps.build_film_map', wraps=maps.build_film_map) as build:
            self.client.get('/film/Q1/')
            with mock.patch('locations.maps.CODE_FINGERPRINT', 'nouveau-code'):
                self.client.get('/film/Q1/')
            self.assertEqual(build.call_count, 2)

    def test_cache_depends_on_language(self):
        self.make_film()
        with mock.patch('locations.maps.build_film_map', wraps=maps.build_film_map) as build:
            self.client.get('/film/Q1/', HTTP_ACCEPT_LANGUAGE='fr')
            self.client.get('/film/Q1/', HTTP_ACCEPT_LANGUAGE='en')
            self.assertEqual(build.call_count, 2)

    def test_actor_map_query_count_does_not_grow_with_films(self):
        actor = Actor.objects.create(wikidata_id='Q5', name='Acteur')
        for i in range(8):
            film = self.make_film(qid=f'Q{100 + i}', title=f'Film {i}', locations=[(f'Q{200 + i}', f'Lieu {i}', 'France', 45, i)])
            FilmActor.objects.create(film=film, actor=actor)
        films = Film.objects.filter(film_actors__actor=actor).prefetch_related('locations')
        with self.assertNumQueries(2):
            maps.build_actor_map(films)


FILM_DATA = {
    'title': 'Skyfall', 'release_date': '2012-10-23', 'poster_url': '',
    'locations': [{'wikidata_id': 'Q84', 'name': 'Londres', 'latitude': 51.5, 'longitude': -0.1, 'country': 'Royaume-Uni'}],
    'cast_ids': {'Q4547'},
}


class ImportTests(BaseTestCase):
    @mock.patch('locations.importer.fetch_film_data', return_value=FILM_DATA)
    def test_import_film_links_known_actors(self, _fetch):
        Actor.objects.create(wikidata_id='Q4547', name='Daniel Craig')
        result = import_film('Q4941')
        self.assertTrue(result.created)
        self.assertEqual((result.locations, result.actors_linked), (1, 1))
        self.assertEqual(result.film.release_date, date(2012, 10, 23))

    @mock.patch('locations.importer.fetch_film_data', side_effect=Exception('boum'))
    def test_unexpected_error_is_not_shown_to_user(self, _fetch):
        self.login_staff()
        response = self.client.post(reverse('admin_import'), {'wikidata_id': 'Q4941'}, follow=True)
        self.assertNotContains(response, 'boum')
        self.assertContains(response, 'journaux')

    @mock.patch('locations.importer.JOB_PAUSE_SECONDS', 0)
    @mock.patch('locations.importer.fetch_film_data', return_value=FILM_DATA)
    @mock.patch('locations.importer.fetch_filmography_ids', return_value=['Q4941', 'Q1'])
    def test_filmography_job(self, _ids, _fetch):
        actor = Actor.objects.create(wikidata_id='Q4547', name='Daniel Craig')
        self.make_film(qid='Q1', title='Casino Royale')
        job, created = start_filmography_job(actor)
        job.refresh_from_db()
        self.assertTrue(created)
        self.assertEqual((job.status, job.total, job.done, job.imported, job.errors), ('done', 2, 2, 1, 0))
        self.assertEqual(set(actor.actor_films.values_list('film__wikidata_id', flat=True)), {'Q4941', 'Q1'})

        self.login_staff()
        status = self.client.get(reverse('import_job_status', args=[job.pk])).json()
        self.assertEqual((status['percent'], status['active']), (100, False))

    @mock.patch('locations.importer.JOB_PAUSE_SECONDS', 0)
    @mock.patch('locations.importer.time.sleep')
    @mock.patch('locations.importer.fetch_filmography_ids', return_value=['Q4941'])
    def test_filmography_job_waits_when_rate_limited(self, _ids, sleep):
        actor = Actor.objects.create(wikidata_id='Q4547', name='Daniel Craig')
        limited = RuntimeError('429 Client Error: Too Many Requests')
        with mock.patch('locations.importer.fetch_film_data', side_effect=[limited, FILM_DATA]):
            job, _created = start_filmography_job(actor)
        job.refresh_from_db()
        self.assertEqual((job.imported, job.errors), (1, 0))
        sleep.assert_any_call(45)

    def test_filmography_job_is_not_started_twice(self):
        actor = Actor.objects.create(wikidata_id='Q4547', name='Daniel Craig')
        running = ImportJob.objects.create(actor=actor, status=ImportJob.Status.RUNNING)
        job, created = start_filmography_job(actor)
        self.assertEqual((job.pk, created), (running.pk, False))


class AppVersionTests(BaseTestCase):
    def test_version_is_semver(self):
        from film_locations import __version__
        self.assertRegex(__version__, r'^\d+\.\d+\.\d+$')

    def test_version_shown_on_every_kind_of_page(self):
        from film_locations import __version__
        label = f'v{__version__}'
        release = f'/releases/tag/v{__version__}'
        for response in (
            self.client.get('/'),
            self.client.get(reverse('login')),
            self.client.get('/nulle-part/'),
            server_error(RequestFactory().get('/')),
        ):
            content = response.content.decode()
            self.assertIn(label, content)
            self.assertIn(release, content)
