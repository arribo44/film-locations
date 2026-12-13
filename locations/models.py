from django.db import models
from django.utils.translation import gettext_lazy as _


class Film(models.Model):
    wikidata_id = models.CharField(max_length=20, unique=True)
    title = models.CharField(max_length=500)
    release_date = models.DateField(null=True, blank=True)
    poster_url = models.URLField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)  # dernier import ou ré-import

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = _('Film')
        verbose_name_plural = _('Films')
        ordering = ['-release_date']


class Actor(models.Model):
    wikidata_id = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=300)
    birth_date = models.DateField(null=True, blank=True)
    photo_url = models.URLField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)  # dernier import ou ré-import

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = _('Acteur')
        verbose_name_plural = _('Acteurs')
        ordering = ['name']


class FilmActor(models.Model):
    film = models.ForeignKey(Film, on_delete=models.CASCADE, related_name='film_actors')
    actor = models.ForeignKey(Actor, on_delete=models.CASCADE, related_name='actor_films')

    def __str__(self):
        return _("%(actor)s dans %(film)s") % {'actor': self.actor.name, 'film': self.film.title}

    class Meta:
        unique_together = ('film', 'actor')
        verbose_name = _('Film-Acteur')
        verbose_name_plural = _('Films-Acteurs')


class ShootingLocation(models.Model):
    wikidata_id = models.CharField(max_length=20)
    name = models.CharField(max_length=500)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    country = models.CharField(max_length=200, blank=True)
    film = models.ForeignKey(Film, on_delete=models.CASCADE, related_name='locations')

    def __str__(self):
        return f"{self.name} ({self.film.title})"

    class Meta:
        unique_together = ('wikidata_id', 'film')
        verbose_name = _('Lieu de tournage')
        verbose_name_plural = _('Lieux de tournage')


class ImportJob(models.Model):
    """Import d'une filmographie en tâche de fond, suivi par une barre de progression."""

    class Status(models.TextChoices):
        PENDING = 'pending', _('En attente')
        RUNNING = 'running', _('En cours')
        DONE = 'done', _('Terminé')
        FAILED = 'failed', _('Échec')

    actor = models.ForeignKey(Actor, on_delete=models.CASCADE, related_name='import_jobs')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    total = models.PositiveIntegerField(default=0)
    done = models.PositiveIntegerField(default=0)
    imported = models.PositiveIntegerField(default=0)   # films nouveaux en base
    errors = models.PositiveIntegerField(default=0)
    current = models.CharField(max_length=500, blank=True)  # film en cours de traitement
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_active(self):
        return self.status in (self.Status.PENDING, self.Status.RUNNING)

    @property
    def percent(self):
        return int(100 * self.done / self.total) if self.total else (100 if self.status == self.Status.DONE else 0)

    def __str__(self):
        return f"{self.actor.name} ({self.get_status_display()})"

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('Import de filmographie')
        verbose_name_plural = _('Imports de filmographie')
