import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('anymarket', '0009_configuracioncanalinet_documentos'),
    ]

    operations = [
        migrations.AddField(
            model_name='configuracioncanalinet', name='bodega',
            field=models.PositiveIntegerField(
                blank=True, null=True,
                validators=[django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(99999)],
            ),
        ),
        migrations.AddField(
            model_name='configuracioncanalinet', name='sucursal',
            field=models.PositiveSmallIntegerField(
                blank=True, null=True, editable=False,
                validators=[django.core.validators.MaxValueValidator(99)],
            ),
        ),
        migrations.AddConstraint(
            model_name='configuracioncanalinet',
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(bodega__isnull=True, sucursal__isnull=True)
                    | models.Q(bodega__isnull=False, bodega__gte=1, bodega__lte=99999,
                               sucursal__isnull=False, sucursal__gte=0, sucursal__lte=99)
                ),
                name='anymarket_canal_bodega_sucursal_valida',
            ),
        ),
    ]
