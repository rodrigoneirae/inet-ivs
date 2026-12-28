import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('informat', '0006_consultaventas')]

    operations = [
        migrations.CreateModel(
            name='ReferenciaVentaInet',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('public_id', models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ('cajcod', models.SmallIntegerField()),
                ('doccod', models.SmallIntegerField()),
                ('atenumrea', models.IntegerField()),
            ],
        ),
        migrations.AddConstraint(
            model_name='referenciaventainet',
            constraint=models.UniqueConstraint(
                fields=('cajcod', 'doccod', 'atenumrea'), name='informat_venta_erp_unica',
            ),
        ),
    ]
