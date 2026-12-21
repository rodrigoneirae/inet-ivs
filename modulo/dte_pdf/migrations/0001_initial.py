import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name='DocumentoPdf',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('uuid', models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ('tipo_doc', models.CharField(max_length=3)),
                ('folio', models.CharField(max_length=20)),
                ('ruta_relativa', models.CharField(max_length=512, unique=True)),
                ('activo', models.BooleanField(default=True)),
                ('visto_en', models.UUIDField(default=uuid.uuid4, editable=False)),
            ],
            options={
                'indexes': [models.Index(fields=['tipo_doc', 'folio', 'activo'], name='dte_pdf_busqueda_idx')],
            },
        ),
    ]
