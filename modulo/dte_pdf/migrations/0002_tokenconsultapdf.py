import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('dte_pdf', '0001_initial')]

    operations = [
        migrations.CreateModel(
            name='TokenConsultaPdf',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('uuid', models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ('nombre', models.CharField(max_length=80)),
                ('token_hash', models.CharField(editable=False, max_length=64, unique=True)),
                ('activo', models.BooleanField(default=True)),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
                ('expira_en', models.DateTimeField()),
            ],
        ),
    ]
