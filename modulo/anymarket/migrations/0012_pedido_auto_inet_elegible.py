from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('anymarket', '0011_configuracioncanalinet_cliente_despacho'),
    ]

    operations = [
        migrations.AddField(
            model_name='pedido',
            name='auto_inet_elegible',
            field=models.BooleanField(default=False),
        ),
    ]
