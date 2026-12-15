from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('anymarket', '0014_configuracioncanalinet_boleta_si_falta_tipo')]

    operations = [
        migrations.AddField(
            model_name='configuracioncanalinet',
            name='formas_pago',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
