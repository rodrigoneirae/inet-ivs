from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('anymarket', '0019_configuracioncanalinet_condicion_venta')]

    operations = [
        migrations.AlterModelOptions(
            name='pedido',
            options={'permissions': [('ver_resumen_logistico', 'Consultar resumen logístico ecommerce')]},
        ),
    ]
