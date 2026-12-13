from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('i18n/', include('django.conf.urls.i18n')),
    path('', include('locations.urls')),
]

# Pages d'erreur sur le thème du tournage (actives quand DEBUG est faux)
handler403 = 'locations.errors.permission_denied'
handler404 = 'locations.errors.page_not_found'
handler500 = 'locations.errors.server_error'
