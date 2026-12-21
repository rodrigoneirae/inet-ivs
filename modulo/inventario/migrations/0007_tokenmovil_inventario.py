from django.db import migrations, models
import django.db.models.deletion


def vincular_inventarios(apps: object, schema_editor: object) -> None:
    TokenMovil = apps.get_model('inventario', 'TokenMovil')
    Asignacion = apps.get_model('inventario', 'Asignacion')
    for dispositivo in TokenMovil.objects.exclude(usuario_id__isnull=True).iterator():
        inventarios = list(Asignacion.objects.filter(usuario_id=dispositivo.usuario_id)
                           .values_list('inventario_id', flat=True).distinct()[:2])
        if len(inventarios) == 1:
            TokenMovil.objects.filter(pk=dispositivo.pk).update(inventario_id=inventarios[0])
        else:
            # Sin dueño único no puede vincularse. Conservar turnos y conteos históricos.
            TokenMovil.objects.filter(pk=dispositivo.pk).update(activo=False)


class Migration(migrations.Migration):
    dependencies = [
        ('inventario', '0006_productosnapshot_embalaje_productobarra'),
    ]

    operations = [
        migrations.AddField(
            model_name='tokenmovil',
            name='inventario',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name='capturadores', to='inventario.inventario'),
        ),
        migrations.RunPython(vincular_inventarios, migrations.RunPython.noop),
    ]
