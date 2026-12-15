from django.db import migrations, models
from django.db.models import Q
import django.core.validators


class Migration(migrations.Migration):
    dependencies = [
        ('anymarket', '0012_pedido_auto_inet_elegible'),
    ]

    operations = [
        migrations.AddField(
            model_name='configuracioncanalinet',
            name='forma_pago_cupon',
            field=models.PositiveSmallIntegerField(
                blank=True, null=True,
                validators=[django.core.validators.MaxValueValidator(9999)],
            ),
        ),
        migrations.AddConstraint(
            model_name='configuracioncanalinet',
            constraint=models.CheckConstraint(
                condition=Q(forma_pago_cupon__isnull=True)
                | Q(forma_pago_cupon__gte=0, forma_pago_cupon__lte=9999),
                name='anymarket_canal_cupon_valido',
            ),
        ),
    ]
