import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('anymarket', '0008_configuracioncanalinet_vendedor'),
    ]

    operations = [
        migrations.AddField(
            model_name='configuracioncanalinet',
            name='documento_boleta',
            field=models.PositiveSmallIntegerField(
                blank=True, null=True,
                validators=[django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(999)],
            ),
        ),
        migrations.AddField(
            model_name='configuracioncanalinet',
            name='documento_factura',
            field=models.PositiveSmallIntegerField(
                blank=True, null=True,
                validators=[django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(999)],
            ),
        ),
        migrations.AddConstraint(
            model_name='configuracioncanalinet',
            constraint=models.CheckConstraint(
                condition=models.Q(documento_boleta__isnull=True) | models.Q(documento_boleta__gte=1, documento_boleta__lte=999),
                name='anymarket_canal_boleta_valida',
            ),
        ),
        migrations.AddConstraint(
            model_name='configuracioncanalinet',
            constraint=models.CheckConstraint(
                condition=models.Q(documento_factura__isnull=True) | models.Q(documento_factura__gte=1, documento_factura__lte=999),
                name='anymarket_canal_factura_valida',
            ),
        ),
    ]
