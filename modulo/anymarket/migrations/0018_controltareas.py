import datetime

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('anymarket', '0017_pedido_auto_inet_reintento_reservado'),
    ]

    operations = [
        migrations.CreateModel(
            name='ControlTareas',
            fields=[
                ('clave', models.CharField(default='anymarket', editable=False, max_length=16, primary_key=True, serialize=False)),
                ('importacion_pausada', models.BooleanField(default=False)),
                ('emision_pausada', models.BooleanField(default=False)),
                ('importar_desde', models.DateField(default=datetime.date(2026, 10, 27))),
            ],
        ),
    ]
