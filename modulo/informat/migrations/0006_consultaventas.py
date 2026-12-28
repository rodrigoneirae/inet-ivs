from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('informat', '0005_bodegainet_aplicacionbodegas')]

    operations = [
        migrations.CreateModel(
            name='ConsultaVentas',
            fields=[('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID'))],
            options={
                'managed': False,
                'default_permissions': (),
                'permissions': [('consultar_ventas', 'Puede consultar el estado de ventas en I-NET')],
                'verbose_name': 'consulta de ventas',
            },
        ),
    ]
