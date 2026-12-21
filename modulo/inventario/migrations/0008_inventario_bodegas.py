from django.db import migrations, models


def asociar_bodegas(apps: object, schema_editor: object) -> None:
    Inventario = apps.get_model('inventario', 'Inventario')
    alias = schema_editor.connection.alias
    for inventario in Inventario.objects.using(alias).iterator():
        inventario.bodegas.add(inventario.bodega_id)


class Migration(migrations.Migration):
    dependencies = [
        ('inventario', '0007_tokenmovil_inventario'),
    ]

    operations = [
        migrations.AddField(
            model_name='inventario',
            name='bodegas',
            field=models.ManyToManyField(blank=True, related_name='inventarios', to='inventario.bodega'),
        ),
        migrations.RunPython(asociar_bodegas, migrations.RunPython.noop),
    ]
