from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('anymarket', '0015_configuracioncanalinet_formas_pago'),
    ]

    operations = [
        migrations.AddField(
            model_name='pedido',
            name='auto_inet_reservado',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='pedido',
            name='auto_inet_revisable',
            field=models.BooleanField(default=False),
        ),
    ]
