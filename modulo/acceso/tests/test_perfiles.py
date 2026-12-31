from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import TestCase


class ConfigurarPerfilesTests(TestCase):
    def test_crea_grupo_administrador_con_permisos_de_modulos(self) -> None:
        call_command('configurar_perfiles')

        grupo = Group.objects.get(name='Administrador')
        permisos = set(grupo.permissions.values_list('content_type__app_label', 'codename'))
        self.assertEqual(permisos, {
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
        })

    def test_actualiza_permisos_del_grupo_de_forma_idempotente(self) -> None:
        grupo = Group.objects.create(name='Administrador')
        grupo.permissions.add(Permission.objects.get(
            content_type__app_label='catalogo', codename='ver_catalogo',
        ))

        call_command('configurar_perfiles')
        call_command('configurar_perfiles')

        self.assertEqual(grupo.permissions.count(), 16)


class PerfilesEcommerceTests(TestCase):
    def test_crea_tres_perfiles_con_permisos_acotados(self) -> None:
        call_command('configurar_perfiles')

        esperados = {
            'Ecommerce Supervisor': {
                ('anymarket', 'view_pedido'),
                ('anymarket', 'ver_resumen_logistico'),
                ('anymarket', 'change_pedido'),
                ('anymarket', 'administrar_canales_inet'),
                ('shopify', 'consultar_shopify'),
                ('shopify', 'operar_shopify'),
            },
            'Ecommerce Operador': {
                ('anymarket', 'view_pedido'),
                ('anymarket', 'ver_resumen_logistico'),
                ('anymarket', 'change_pedido'),
                ('shopify', 'consultar_shopify'),
                ('shopify', 'operar_shopify'),
            },
            'Ecommerce Logístico': {
                ('anymarket', 'ver_resumen_logistico'),
                ('shopify', 'consultar_shopify'),
                ('shopify', 'operar_shopify'),
            },
        }
        for nombre, esperado in esperados.items():
            with self.subTest(perfil=nombre):
                grupo = Group.objects.get(name=f'Perfil: {nombre}')
                self.assertEqual(set(grupo.permissions.values_list(
                    'content_type__app_label', 'codename',
                )), esperado)
        self.assertFalse(Group.objects.filter(name='Perfil: Ecommerce').exists())

    def test_actualiza_perfiles_ecommerce_sin_duplicarlos(self) -> None:
        call_command('configurar_perfiles')
        call_command('configurar_perfiles')

        self.assertEqual(Group.objects.filter(name__startswith='Perfil: Ecommerce').count(), 3)
