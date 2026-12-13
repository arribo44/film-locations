from django.db import migrations
from django.db.models import Value
from django.db.models.functions import Replace

OLD, NEW = 'http://commons.wikimedia.org/', 'https://commons.wikimedia.org/'


def to_https(apps, schema_editor):
    # Images servies en HTTPS : évite le contenu mixte, et la CSP n'autorise que https: pour les images
    for model, field in (('Film', 'poster_url'), ('Actor', 'photo_url')):
        Model = apps.get_model('locations', model)
        Model.objects.filter(**{f'{field}__startswith': OLD}).update(**{field: Replace(field, Value(OLD), Value(NEW))})


class Migration(migrations.Migration):
    dependencies = [('locations', '0003_importjob')]
    operations = [migrations.RunPython(to_https, migrations.RunPython.noop)]
