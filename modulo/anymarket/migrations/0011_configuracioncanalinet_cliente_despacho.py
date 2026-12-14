from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('anymarket', '0010_configuracioncanalinet_bodega')]

    operations = [
        migrations.AddField(
            model_name='configuracioncanalinet',
            name='producto_despacho',
            field=models.CharField(blank=True, default='', max_length=30),
        ),
        migrations.AddField(
            model_name='configuracioncanalinet',
            name='modo_cliente',
            field=models.CharField(
                choices=[('actual', 'Comportamiento actual'), ('generico', 'RUT genérico'),
                         ('api', 'Comprador por API')],
                default='actual', max_length=10,
            ),
        ),
    ]
