from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError


PERMISOS_ADMINISTRADOR = (
    ('anymarket', 'view_pedido'),
    ('anymarket', 'ver_resumen_logistico'),
    ('dte_pdf', 'view_documentopdf'),
    ('anymarket', 'change_pedido'),
    ('anymarket', 'administrar_canales_inet'),
    ('pedidos_inet', 'view_encpedidoapi'),
    ('pedidos_inet', 'view_detpedidoapi'),
    ('pedidos_inet', 'change_encpedidoapi'),
    ('informat', 'consultar_stock'),
    ('informat', 'consultar_ventas'),
    ('informat', 'consultar_productos_inet'),
    ('informat', 'administrar_token'),
    ('catalogo', 'ver_catalogo'),
    ('catalogo', 'descargar_catalogo'),
    ('shopify', 'consultar_shopify'),
    ('shopify', 'operar_shopify'),
)

PERFILES_ECOMERCE: dict[str, tuple[tuple[str, str], ...]] = {
    'Ecommerce Supervisor': (
        ('anymarket', 'view_pedido'),
        ('anymarket', 'ver_resumen_logistico'),
        ('anymarket', 'change_pedido'),
        ('anymarket', 'administrar_canales_inet'),
        ('shopify', 'consultar_shopify'),
        ('shopify', 'operar_shopify'),
    ),
    'Ecommerce Operador': (
        ('anymarket', 'view_pedido'),
        ('anymarket', 'ver_resumen_logistico'),
        ('anymarket', 'change_pedido'),
        ('shopify', 'consultar_shopify'),
        ('shopify', 'operar_shopify'),
    ),
    'Ecommerce Logístico': (
        ('anymarket', 'ver_resumen_logistico'),
        ('shopify', 'consultar_shopify'),
        ('shopify', 'operar_shopify'),
    ),
}


def _permisos(definicion: tuple[tuple[str, str], ...]) -> list[Permission]:
    permisos: list[Permission] = []
    for app_label, codename in definicion:
        try:
            permisos.append(Permission.objects.get(
                content_type__app_label=app_label,
                codename=codename,
            ))
        except Permission.DoesNotExist as exc:
            raise CommandError(
                f'No existe el permiso {app_label}.{codename}; ejecuta primero las migraciones.'
            ) from exc
    return permisos


class Command(BaseCommand):
    help = 'Crea o actualiza el grupo Administrador y los perfiles de ecommerce.'

    def handle(self, *args: object, **options: object) -> None:
        permisos = _permisos(PERMISOS_ADMINISTRADOR)
        grupo, creado = Group.objects.get_or_create(name='Administrador')
        grupo.permissions.set(permisos)
        accion = 'Creado' if creado else 'Actualizado'
        self.stdout.write(self.style.SUCCESS(
            f'{accion} el grupo Administrador con {len(permisos)} permisos operativos.'
        ))
        for nombre, definicion in PERFILES_ECOMERCE.items():
            grupo, creado = Group.objects.get_or_create(name=f'Perfil: {nombre}')
            grupo.permissions.set(_permisos(definicion))
            accion = 'Creado' if creado else 'Actualizado'
            self.stdout.write(self.style.SUCCESS(
                f'{accion} el perfil {nombre} con {len(definicion)} permisos.'
            ))
