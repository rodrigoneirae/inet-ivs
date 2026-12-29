from django.core.validators import MaxValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('anymarket', '0018_controltareas')]

    operations = [
        migrations.AddField(
            model_name='configuracioncanalinet',
            name='condicion_venta',
            field=models.PositiveSmallIntegerField(
                blank=True, null=True, validators=[MaxValueValidator(9999)],
            ),
        ),
        migrations.AddConstraint(
            model_name='configuracioncanalinet',
            constraint=models.CheckConstraint(
                condition=models.Q(condicion_venta__isnull=True)
                | models.Q(condicion_venta__gte=0, condicion_venta__lte=9999),
                name='anymarket_canal_condicion_valida',
            ),
        ),
    ]
