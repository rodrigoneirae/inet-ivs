import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('anymarket', '0007_configuracioncanalinet'),
    ]

    operations = [
        migrations.AddField(
            model_name='configuracioncanalinet',
            name='vendedor',
            field=models.PositiveBigIntegerField(
                blank=True, null=True,
                validators=[django.core.validators.MaxValueValidator(999999999999)],
            ),
        ),
        migrations.AddConstraint(
            model_name='configuracioncanalinet',
            constraint=models.CheckConstraint(
                condition=models.Q(vendedor__isnull=True) | models.Q(vendedor__gte=0, vendedor__lte=999999999999),
                name='anymarket_canal_vendedor_valido',
            ),
        ),
    ]
