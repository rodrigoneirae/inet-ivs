from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('anymarket', '0013_configuracioncanalinet_forma_pago_cupon'),
    ]

    operations = [
        migrations.AddField(
            model_name='configuracioncanalinet',
            name='boleta_si_falta_tipo',
            field=models.BooleanField(default=False),
        ),
    ]
