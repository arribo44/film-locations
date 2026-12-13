from django.contrib.auth import views as auth_views
from django.urls import path, register_converter

from . import views


class WikidataIdConverter:
    """Identifiant Wikidata d'élément : Q suivi de chiffres (ex. Q25188)."""
    regex = 'Q[0-9]+'

    def to_python(self, value):
        return value

    def to_url(self, value):
        return value


register_converter(WikidataIdConverter, 'qid')

urlpatterns = [
    path('', views.home_view, name='home'),
    path('login/', auth_views.LoginView.as_view(template_name='locations/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),

    # Front office : recherches, puis adresses partageables
    path('film-map/', views.film_map_view, name='film_map'),
    path('actor-map/', views.actor_map_view, name='actor_map'),
    path('location-films/', views.location_films_view, name='location_films'),
    path('film/<qid:wikidata_id>/', views.film_detail, name='film_detail'),
    path('actor/<qid:wikidata_id>/', views.actor_detail, name='actor_detail'),
    path('location/<qid:wikidata_id>/', views.location_detail, name='location_detail'),
    path('lists/<str:kind>/', views.list_search, name='list_search'),
    path('film-autocomplete/', views.film_autocomplete, name='film_autocomplete'),
    path('actor-autocomplete/', views.actor_autocomplete, name='actor_autocomplete'),
    path('location-autocomplete/', views.location_autocomplete, name='location_autocomplete'),

    # Back office (personnel uniquement)
    path('admin-import/', views.admin_import_view, name='admin_import'),
    path('actor-import/', views.actor_import_view, name='actor_import'),
    path('film-delete/<int:pk>/', views.film_delete_view, name='film_delete'),
    path('actor-delete/<int:pk>/', views.actor_delete_view, name='actor_delete'),
    path('actor-filmography/<int:pk>/', views.actor_filmography_view, name='actor_filmography'),
    path('import-jobs/<int:pk>/', views.import_job_status, name='import_job_status'),
    path('wikidata-search/', views.wikidata_search_view, name='wikidata_search'),
]
