import importlib
import json
import re
import uuid
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import Mock, patch

from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from modulo.inventario.models import (Asignacion, Bodega, Conteo, CorteInventario, Inventario, LineaCorte, ProductoBarra,
                                       ProductoSnapshot, TokenMovil, Ubicacion, ValidacionConteo, Zona)
from modulo.inventario.services.capturadores import huella
from modulo.inventario.services.catalogo import CatalogoNoDisponible


class InventarioApiTests(TestCase):
    def setUp(self) -> None:
        usuario = get_user_model()
        self.supervisor = usuario.objects.create_user(username='supervisor')
        self.a = usuario.objects.create_user(username='contador-a')
        self.b = usuario.objects.create_user(username='contador-b')
        permiso_supervisor = Permission.objects.get(codename='supervisar_inventario')
        permiso_contador = Permission.objects.get(codename='contar_inventario')
        self.supervisor.user_permissions.add(permiso_supervisor)
        self.a.user_permissions.add(permiso_contador)
        self.b.user_permissions.add(permiso_contador)
        self.bodega = Bodega.objects.create(codigo='01', nombre='Principal')
        self.zona = Zona.objects.create(bodega=self.bodega, codigo='Z', nombre='Zona')
        self.ubicacion = Ubicacion.objects.create(zona=self.zona, codigo='U')
        self.inventario = Inventario.objects.create(bodega=self.bodega, nombre='Ciclo 1', creado_por=self.supervisor)
        ProductoSnapshot.objects.create(codigo='SKU1', descripcion='Prueba', codigo_barra='BARRA')

    def post(self, user: object, url: str, data: dict[str, object]) -> object:
        client = Client()
        client.force_login(user)
        return client.post(url, data=json.dumps(data), content_type='application/json')

    def assign(self, user: object, tipo: str) -> Asignacion:
        return Asignacion.objects.create(inventario=self.inventario, ubicacion=self.ubicacion, usuario=user, tipo=tipo)

    def test_corte_fijo_permisos_y_paginacion(self) -> None:
        ruta = f'/api/v1/inventarios/{self.inventario.public_id}/corte/'
        cliente = Client()
        self.assertEqual(cliente.get(ruta).status_code, 401)
        cliente.force_login(self.a)
        self.assertEqual(cliente.get(ruta).status_code, 403)
        self.assertEqual(self.post(self.a, f'{ruta}tomar/', {}).status_code, 403)
        con_csrf = Client(enforce_csrf_checks=True)
        con_csrf.force_login(self.supervisor)
        self.assertEqual(con_csrf.post(f'{ruta}tomar/', data='{}', content_type='application/json').status_code, 403)
        cliente.force_login(self.supervisor)
        self.assertIsNone(cliente.get(ruta).json()['tomado_en'])
        self.assertEqual(cliente.get(f'{ruta}?pagina=no').status_code, 400)
        self.assertEqual(cliente.get(f'/api/v1/inventarios/{uuid.uuid4()}/corte/').status_code, 404)
        with patch('modulo.inventario.services.corte.connections') as conexiones, \
                patch('modulo.inventario.services.corte.settings') as config:
            config.DATABASES = {'sqlserver': {}}
            cursor = conexiones.__getitem__.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = (2026, 12)
            cursor.fetchmany.side_effect = [
                [('SKU1', '01', 'Principal', 'ALLEGRA HERMETICOS', 'Prueba',
                  Decimal('681.1550'), Decimal('-1.000')),
                 ('SKU2', '01', 'Principal', 'CASA', 'Otra', None, Decimal('3.000'))],
                [],
            ]
            respuesta = self.post(self.supervisor, f'{ruta}tomar/', {})
            self.assertEqual(respuesta.status_code, 201)
            sql = cursor.execute.call_args_list[-1].args[0]
            self.assertIn('EboStoAct', sql)
            self.assertIn('FROM StockSistema AS s', sql)
            self.assertNotIn('StockVirtual', sql)
            self.assertNotIn('ATECLIEN', sql)
            self.assertNotIn('AteCanVen', sql)
            self.assertIn('PrdCos', sql)
            self.assertIn('TABAD5', sql)
            self.assertIn('At5Nom', sql)
            self.assertIn('At5Cod = p.At5Cod', sql)
            self.assertNotIn('At2Nom', sql)
            self.assertEqual(cursor.execute.call_args_list[-1].args[1], [2026, 12, 1])
        self.assertEqual(self.post(self.supervisor, f'{ruta}tomar/', {}).status_code, 409)
        self.assertEqual(self.post(self.supervisor, f'{ruta}tomar/', {'confirmar_reemplazo': 'true'}).status_code, 409)
        primera = cliente.get(f'{ruta}?pagina=1&tamano=1').json()
        self.assertTrue(primera['hay_mas'])
        self.assertEqual(primera['lineas'][0]['stock'], '-1.000')
        self.assertEqual(primera['lineas'][0]['precio_costo'], '681.1550')
        self.assertEqual(primera['lineas'][0]['diferencia'], '1.000')
        self.assertEqual(primera['lineas'][0]['costo_corte'], '-681.1550000')
        self.assertEqual(primera['lineas'][0]['costo_conteo'], '0.0000000')
        self.assertEqual(primera['lineas'][0]['dif_costo'], '681.1550000')
        segunda = cliente.get(f'{ruta}?pagina=2&tamano=1').json()
        self.assertFalse(segunda['hay_mas'])
        self.assertIsNone(segunda['lineas'][0]['precio_costo'])
        self.assertEqual(segunda['lineas'][0]['diferencia'], '-3.000')
        self.assertIsNone(segunda['lineas'][0]['costo_corte'])
        self.assertIsNone(segunda['lineas'][0]['costo_conteo'])
        self.assertIsNone(segunda['lineas'][0]['dif_costo'])
        self.assertEqual([fila['producto'] for fila in cliente.get(
            f'{ruta}?linea=ALLEGRA HERMETICOS&buscar=prueba').json()['lineas']], ['SKU1'])
        self.assertEqual([fila['producto'] for fila in cliente.get(
            f'{ruta}?linea=casa&buscar=sku2').json()['lineas']], ['SKU2'])
        filtrada = cliente.get(f'{ruta}?linea=CASA&pagina=1&tamano=1').json()
        self.assertEqual([fila['producto'] for fila in filtrada['lineas']], ['SKU2'])
        self.assertFalse(filtrada['hay_mas'])
        self.assertEqual(filtrada['lineas_disponibles'], ['ALLEGRA HERMETICOS', 'CASA'])
        self.assertEqual(cliente.get(f'{ruta}?pagina=2&tamano=1').json()['lineas_disponibles'], [])
        self.assertEqual([fila['producto'] for fila in cliente.get(
            f'{ruta}?buscar=principal').json()['lineas']], ['SKU1', 'SKU2'])
        self.assertEqual([fila['producto'] for fila in cliente.get(
            f'{ruta}?buscar=otra').json()['lineas']], ['SKU2'])
        self.assertEqual(cliente.get(f'{ruta}?linea=inexistente').json()['lineas'], [])
        self.assertEqual(cliente.get(f'{ruta}?linea={"x" * 51}').status_code, 400)
        self.assertEqual(cliente.get(f'{ruta}?buscar={"x" * 121}').status_code, 400)
        self.assertEqual(CorteInventario.objects.count(), 1)
        self.assertEqual(LineaCorte.objects.count(), 2)
        otro = Inventario.objects.create(bodega=self.bodega, nombre='Otro', creado_por=self.supervisor)
        self.assertIsNone(cliente.get(f'/api/v1/inventarios/{otro.public_id}/corte/').json()['tomado_en'])

    def test_retomar_corte_reemplaza_atomico_solo_abierto_y_confirmado(self) -> None:
        corte = CorteInventario.objects.create(inventario=self.inventario, periodo_anio=2025, periodo_mes=11)
        anterior = timezone.now() - timedelta(days=2)
        CorteInventario.objects.filter(pk=corte.pk).update(tomado_en=anterior)
        LineaCorte.objects.create(corte=corte, bodega='01', bodega_nombre='Principal',
                                  linea='Anterior', producto='SKU1', stock=Decimal('10'),
                                  precio_costo=Decimal('2.0000'))
        ruta = f'/api/v1/inventarios/{self.inventario.public_id}/corte/tomar/'
        self.assertEqual(self.post(self.supervisor, ruta, {}).status_code, 409)
        with patch('modulo.inventario.services.corte.settings') as config, \
                patch('modulo.inventario.services.corte.connections') as conexiones:
            config.DATABASES = {'sqlserver': {}}
            cursor = conexiones.__getitem__.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = (2026, 12)
            cursor.fetchmany.side_effect = [
                [('SKU2', '01', 'Principal', 'ALLEGRA HERMETICOS', 'Nuevo',
                  Decimal('3.5000'), Decimal('7'))],
                DatabaseError('sin conexión'),
            ]
            self.assertEqual(self.post(self.supervisor, ruta, {'confirmar_reemplazo': True}).status_code, 503)
            corte.refresh_from_db()
            self.assertEqual(corte.tomado_en, anterior)
            self.assertEqual(corte.periodo_anio, 2025)
            self.assertEqual(list(corte.lineas.values_list('producto', 'stock')), [('SKU1', Decimal('10'))])
            cursor.fetchmany.side_effect = [
                [('SKU2', '01', 'Principal', 'ALLEGRA HERMETICOS', 'Nuevo',
                  Decimal('3.5000'), Decimal('7'))],
                [],
            ]
            self.assertEqual(self.post(self.supervisor, ruta, {'confirmar_reemplazo': True}).status_code, 200)
        corte.refresh_from_db()
        self.assertEqual(CorteInventario.objects.count(), 1)
        self.assertEqual(corte.periodo_anio, 2026)
        self.assertGreater(corte.tomado_en, anterior)
        self.assertEqual(list(corte.lineas.values_list('producto', 'stock', 'precio_costo')),
                         [('SKU2', Decimal('7'), Decimal('3.5000'))])
        self.inventario.estado = Inventario.Estado.CERRADO
        self.inventario.save(update_fields=['estado'])
        self.assertEqual(self.post(self.supervisor, ruta, {'confirmar_reemplazo': True}).status_code, 409)

    def test_corte_fallo_no_guarda_y_cerrado_no_permite(self) -> None:
        ruta = f'/api/v1/inventarios/{self.inventario.public_id}/corte/tomar/'
        with patch('modulo.inventario.services.corte.settings') as config, \
                patch('modulo.inventario.services.corte.connections') as conexiones:
            config.DATABASES = {'sqlserver': {}}
            cursor = conexiones.__getitem__.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = (2026, 12)
            # Fallo SQL real tras crear la cabecera: rollback completo.
            cursor.fetchmany.side_effect = [
                [('SKU1', '01', 'Principal', 'Línea', 'Prueba', None, Decimal('1'))],
                DatabaseError('sin conexión'),
            ]
            self.assertEqual(self.post(self.supervisor, ruta, {}).status_code, 503)
        self.assertFalse(CorteInventario.objects.exists())
        self.inventario.estado = Inventario.Estado.CERRADO
        self.inventario.save(update_fields=['estado'])
        self.assertEqual(self.post(self.supervisor, ruta, {}).status_code, 409)

    def test_conteo_corte_suma_coincidentes_y_validados_sin_duplicar_a_y_b(self) -> None:
        corte = CorteInventario.objects.create(inventario=self.inventario, periodo_anio=2026, periodo_mes=12)
        for producto in ('SKU1', 'SKU2', 'SKU3', 'SKU4'):
            LineaCorte.objects.create(corte=corte, bodega='01', bodega_nombre='Principal',
                                      producto=producto, stock=Decimal('10'),
                                      precio_costo=Decimal('2.5000'))
        ahora = timezone.now()
        a = Asignacion.objects.create(inventario=self.inventario, zona=self.zona,
                                      usuario=self.a, tipo='a', finalizada_en=ahora)
        b = Asignacion.objects.create(inventario=self.inventario, zona=self.zona,
                                      usuario=self.b, tipo='b', finalizada_en=ahora)
        ubicacion_2 = Ubicacion.objects.create(zona=self.zona, codigo='U2')
        zona_2 = Zona.objects.create(bodega=self.bodega, codigo='Z2', nombre='Segunda')
        ubicacion_3 = Ubicacion.objects.create(zona=zona_2, codigo='U3')
        unico = Asignacion.objects.create(inventario=self.inventario, zona=zona_2,
                                          usuario=self.a, tipo='unico', finalizada_en=ahora)
        for turno, ubicacion, producto, cantidad in (
            (a, self.ubicacion, 'SKU1', '2'), (b, self.ubicacion, 'SKU1', '2'),
            (a, ubicacion_2, 'SKU1', '1'), (b, ubicacion_2, 'SKU1', '1'),
            (unico, ubicacion_3, 'SKU1', '7'),
            (a, self.ubicacion, 'SKU2', '3'), (b, self.ubicacion, 'SKU2', '4'),
            (a, self.ubicacion, 'SKU3', '6'),
            (unico, ubicacion_3, 'SKU4', '9'),
        ):
            Conteo.objects.create(asignacion=turno, ubicacion=ubicacion,
                                 producto_codigo=producto, cantidad=Decimal(cantidad))
        # El turno único abierto aún no aporta al total final.
        unico.finalizada_en = None
        unico.save(update_fields=['finalizada_en'])
        cliente = Client()
        cliente.force_login(self.supervisor)
        ruta = f'/api/v1/inventarios/{self.inventario.public_id}/corte/?tamano=2'

        def pagina(numero: int) -> dict[str, str]:
            return {fila['producto']: fila['conteo']
                    for fila in cliente.get(f'{ruta}&pagina={numero}').json()['lineas']}

        self.assertEqual(pagina(1), {'SKU1': '3.000', 'SKU2': '0.000'})
        self.assertEqual(pagina(2), {'SKU3': '0.000', 'SKU4': '0.000'})
        unico.finalizada_en = ahora
        unico.save(update_fields=['finalizada_en'])
        respuesta = self.post(self.supervisor, f'/api/v1/inventarios/{self.inventario.public_id}/validar/',
                              {'ubicacion': str(self.ubicacion.public_id), 'producto': 'SKU2',
                               'origen': 'b', 'cantidad': '5'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(pagina(1), {'SKU1': '10.000', 'SKU2': '5.000'})
        self.assertEqual(pagina(2), {'SKU3': '0.000', 'SKU4': '9.000'})
        valorada = cliente.get(f'{ruta}&pagina=1').json()['lineas'][1]
        self.assertEqual(valorada['diferencia'], '-5.000')
        self.assertEqual(valorada['costo_corte'], '25.0000000')
        self.assertEqual(valorada['costo_conteo'], '12.5000000')
        self.assertEqual(valorada['dif_costo'], '-12.5000000')
        # Una validación invalidada por nuevos conteos no debe contaminar el total.
        Conteo.objects.create(asignacion=b, ubicacion=self.ubicacion,
                             producto_codigo='SKU2', cantidad=Decimal('2'))
        self.assertEqual(pagina(1), {'SKU1': '10.000', 'SKU2': '0.000'})
        self.assertEqual(cliente.get(f'{ruta}&pagina=1').json()['lineas'][1]['dif_costo'], '-25.0000000')

    def test_corregir_marcas_historicas_sin_alterar_existencias_ni_costos(self) -> None:
        corte = CorteInventario.objects.create(inventario=self.inventario, periodo_anio=2026, periodo_mes=12)
        fila = LineaCorte.objects.create(corte=corte, bodega='01', bodega_nombre='Principal',
                                         producto='55200009', linea='HERMETICO',
                                         stock=Decimal('8'), precio_costo=Decimal('681.1550'))
        otra_bodega = Bodega.objects.create(codigo='02', nombre='Segunda')
        otro = Inventario.objects.create(bodega=otra_bodega, nombre='Otro', creado_por=self.supervisor)
        otro_corte = CorteInventario.objects.create(inventario=otro)
        ajena = LineaCorte.objects.create(corte=otro_corte, bodega='02', bodega_nombre='Segunda',
                                         producto='55200009', linea='HERMETICO', stock=Decimal('3'))
        with patch('modulo.inventario.services.corte.settings') as config, \
                patch('modulo.inventario.services.corte.connections') as conexiones:
            config.DATABASES = {'sqlserver': {}}
            cursor = conexiones.__getitem__.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = [('55200009', 'ALLEGRA HERMETICOS')]
            salida = StringIO()
            call_command('corregir_marcas_corte', inventario=str(self.inventario.public_id),
                         dry_run=True, stdout=salida)
            self.assertIn('Filas simuladas: 1', salida.getvalue())
            fila.refresh_from_db()
            self.assertEqual(fila.linea, 'HERMETICO')
            call_command('corregir_marcas_corte', inventario=str(self.inventario.public_id),
                         stdout=StringIO())
            consulta = cursor.execute.call_args.args[0]
            self.assertIn('TABAD5', consulta)
            self.assertIn('At5Nom', consulta)
            self.assertNotIn('EboStoAct', consulta)
            salida = StringIO()
            call_command('corregir_marcas_corte', inventario=str(self.inventario.public_id),
                         stdout=salida)
            self.assertIn('Filas actualizadas: 0', salida.getvalue())
        fila.refresh_from_db()
        ajena.refresh_from_db()
        corte.refresh_from_db()
        self.assertEqual(fila.linea, 'ALLEGRA HERMETICOS')
        self.assertEqual(fila.stock, Decimal('8'))
        self.assertEqual(fila.precio_costo, Decimal('681.1550'))
        self.assertEqual(corte.periodo_anio, 2026)
        self.assertEqual(ajena.linea, 'HERMETICO')
        with self.assertRaises(CommandError):
            call_command('corregir_marcas_corte', inventario='invalido', stdout=StringIO())

    def create_device(self, nombre: str = 'Equipo', inventario: Inventario | None = None) -> dict[str, object]:
        response = self.post(self.supervisor, '/api/v1/inventarios/capturadores/crear/',
                             {'nombre': nombre, 'inventario': str((inventario or self.inventario).public_id)})
        self.assertEqual(response.status_code, 201)
        return response.json()

    @override_settings(INVENTARIO_APP_TOKEN='a' * 48,
                       CACHES={'api_rate_limit': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
    def test_vinculacion_capturador_turnos_aislamiento_y_revocacion(self) -> None:
        mobile = Client(enforce_csrf_checks=True)
        url = '/api/v1/inventarios/capturadores/crear/'
        self.assertEqual(Client().post(url, json.dumps({'nombre': 'Equipo'}), content_type='application/json').status_code, 401)
        self.assertEqual(mobile.post(url, json.dumps({'nombre': 'Equipo'}), content_type='application/json').status_code, 403)
        created = self.post(self.supervisor, url, {'nombre': 'Equipo', 'inventario': str(self.inventario.public_id)})
        self.assertEqual(created.status_code, 201)
        device_id = created.json()['id']
        device = TokenMovil.objects.get(public_id=device_id)
        self.assertIsNone(device.vinculacion_hash)
        self.assertEqual(device.usuario.has_usable_password(), False)
        qr_url = f'/api/v1/inventarios/capturadores/{device_id}/qr/'
        inventory_id = str(self.inventario.public_id)
        self.assertEqual(self.post(self.supervisor, qr_url, {'inventario': inventory_id}).status_code, 409)
        assign_url = f'/api/v1/inventarios/{inventory_id}/asignar/'
        self.assertEqual(self.post(self.supervisor, assign_url, {'dispositivo': device_id, 'tipo': 'unico'}).status_code, 400)
        turno = self.post(self.supervisor, assign_url, {'dispositivo': device_id, 'tipo': 'unico', 'zona': 'Z1'})
        self.assertEqual(turno.status_code, 201)
        qr = self.post(self.supervisor, qr_url, {'inventario': inventory_id})
        self.assertEqual(qr.status_code, 200)
        contenido = json.loads(qr.json()['contenido_qr'])
        self.assertEqual({key: contenido[key] for key in ('bodega', 'zona', 'usuario', 'tipo')},
                         {'bodega': '01', 'zona': 'Z1', 'usuario': 'Equipo', 'tipo': 'unico'})
        code = contenido['codigo']
        device.refresh_from_db()
        self.assertNotEqual(device.vinculacion_hash, code)
        device.vinculacion_vence = timezone.now() - timedelta(seconds=1)
        device.save(update_fields=['vinculacion_vence'])
        pairing = '/api/v1/inventarios/movil/vincular/'
        app_auth = {'HTTP_AUTHORIZATION': f"Bearer {'a' * 48}"}
        self.assertEqual(mobile.post(pairing, json.dumps({'codigo': code}),
                                     content_type='application/json', **app_auth).status_code, 400)
        renewed = self.post(self.supervisor, qr_url, {'inventario': inventory_id})
        self.assertEqual(renewed.status_code, 200)
        code = json.loads(renewed.json()['contenido_qr'])['codigo']
        self.assertNotEqual(code, contenido['codigo'])
        self.assertEqual(mobile.post(pairing, json.dumps({'codigo': 'inválido'}),
                                     content_type='application/json', **app_auth).status_code, 400)
        response = mobile.post(pairing, json.dumps({'codigo': code}),
                               content_type='application/json', **app_auth)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['configuracion']['zona'], 'Z1')
        self.assertEqual(response.json()['configuracion']['operador'], 'Equipo')
        self.assertEqual(response.json()['configuracion']['tipo_nombre'], 'Conteo único')
        # La re-emisión es válida: el equipo puede volver a vincularse.
        reemitido = self.post(self.supervisor, qr_url, {'inventario': inventory_id})
        self.assertEqual(reemitido.status_code, 200)
        nuevo_codigo = json.loads(reemitido.json()['contenido_qr'])['codigo']
        self.assertNotEqual(nuevo_codigo, code)
        token = response.json()['token']
        self.assertNotEqual(device.token_hash, token)
        self.assertEqual(mobile.post(pairing, json.dumps({'codigo': code}),
                                     content_type='application/json', **app_auth).status_code, 400)
        # El token del equipo sigue vigente tras reemitir el QR.
        headers = {'HTTP_AUTHORIZATION': f'Bearer {token}'}
        own_config = '/api/v1/inventarios/movil/equipo/'
        self.assertEqual(mobile.get(own_config).status_code, 401)
        self.assertEqual(mobile.get(own_config, **app_auth).status_code, 401)
        recovered = mobile.get(own_config, **headers)
        self.assertEqual(recovered.status_code, 200)
        self.assertEqual(recovered.json()['nombre'], 'Equipo')
        self.assertEqual(recovered.json()['configuracion'], response.json()['configuracion'])
        listing = '/api/v1/inventarios/movil/'
        self.assertEqual(mobile.get(listing, **headers).json()['inventarios'][0]['id'], inventory_id)
        self.assertEqual(Client().get('/api/v1/inventarios/capturadores/').status_code, 401)
        client = Client()
        client.force_login(self.supervisor)
        self.assertEqual(client.get(f'/api/v1/inventarios/{self.inventario.public_id}/')
                         .json()['asignaciones'][0]['usuario'], 'Equipo')
        other_inventory = Inventario.objects.create(bodega=self.bodega, nombre='Otro', creado_por=self.supervisor)
        other = self.post(self.supervisor, '/api/v1/inventarios/capturadores/crear/',
                          {'nombre': 'Otro', 'inventario': str(other_inventory.public_id)})
        self.assertEqual(self.post(self.supervisor, f'/api/v1/inventarios/{other_inventory.public_id}/asignar/',
                                   {'dispositivo': other.json()['id'], 'tipo': 'unico', 'zona': 'Z2'}).status_code, 201)
        other_qr = self.post(self.supervisor, f"/api/v1/inventarios/capturadores/{other.json()['id']}/qr/",
                             {'inventario': str(other_inventory.public_id)}).json()
        other_pair = mobile.post(pairing, json.dumps({'codigo': json.loads(other_qr['contenido_qr'])['codigo']}),
                                  content_type='application/json', **app_auth).json()['token']
        other_config = mobile.get(own_config, HTTP_AUTHORIZATION=f'Bearer {other_pair}')
        self.assertEqual(other_config.status_code, 200)
        self.assertEqual(other_config.json()['configuracion']['inventario'], str(other_inventory.public_id))
        self.assertEqual(mobile.get(listing, **headers).json()['inventarios'][0]['id'], str(self.inventario.public_id))
        self.assertEqual(mobile.get(listing, HTTP_AUTHORIZATION=f'Bearer {other_pair}').json()['inventarios'][0]['id'],
                         str(other_inventory.public_id))
        config = f'/api/v1/inventarios/movil/{self.inventario.public_id}/configuracion/'
        self.assertEqual(mobile.get(config, **headers).json()['turnos'][0]['id'], turno.json()['id'])
        self.assertEqual(mobile.get(config, HTTP_AUTHORIZATION=f'Bearer {other_pair}').status_code, 404)
        self.assertEqual(mobile.get(config, HTTP_AUTHORIZATION=f"Bearer {'a' * 48}",
                                    HTTP_X_CONTADOR=device.usuario.username).status_code, 403)
        event = {'evento': str(uuid.uuid4()), 'zona': 'Z1', 'ubicacion': 'U1', 'producto': 'SKU1', 'cantidad': '1'}
        sync = f"/api/v1/inventarios/movil/asignaciones/{turno.json()['id']}/sincronizar/"
        self.assertEqual(mobile.post(sync, json.dumps({'eventos': [event]}),
                                     content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {other_pair}').status_code, 404)
        self.assertEqual(mobile.post(sync, json.dumps({'eventos': [event]}),
                                      content_type='application/json', **headers).json()['confirmados'], [event['evento']])
        resultado = client.get(f'/api/v1/inventarios/{self.inventario.public_id}/').json()['resultados'][0]
        self.assertEqual(resultado['contador_unico'], 'Equipo')
        self.assertEqual(self.post(self.supervisor, f'/api/v1/inventarios/capturadores/{device_id}/revocar/', {}).status_code, 200)
        self.assertEqual(mobile.get(listing, **headers).status_code, 401)
        self.assertEqual(mobile.get(own_config, **headers).status_code, 401)
        self.assertEqual(mobile.post(sync, json.dumps({'eventos': [event]}),
                                     content_type='application/json', **headers).status_code, 401)

    def test_ficha_de_capturador_expone_la_configuracion(self) -> None:
        device = self.create_device()['id']
        url = f'/api/v1/inventarios/{self.inventario.public_id}/asignar/'
        turno = self.post(self.supervisor, url, {'dispositivo': device, 'tipo': 'a', 'zona': 'Z1'}).json()
        client = Client()
        client.force_login(self.supervisor)
        ficha = next(item for item in client.get('/api/v1/inventarios/capturadores/').json()['capturadores']
                     if item['id'] == device)
        self.assertEqual(ficha['nombre'], 'Equipo')
        self.assertEqual(ficha['vinculado'], False)
        self.assertEqual(len(ficha['turnos']), 1)
        configuracion = ficha['turnos'][0]
        self.assertEqual(configuracion['operador'], 'Equipo')
        self.assertEqual(configuracion['bodega'], '01')
        self.assertEqual(configuracion['bodega_nombre'], 'Principal')
        self.assertEqual(configuracion['zona'], 'Z1')
        self.assertEqual(configuracion['tipo'], 'a')
        self.assertEqual(configuracion['tipo_nombre'], 'Parte A')
        self.assertEqual(configuracion['inventario'], str(self.inventario.public_id))
        self.assertEqual(configuracion['turno'], turno['id'])
        self.assertEqual(ficha['inventario'], str(self.inventario.public_id))
        self.assertEqual(client.get('/api/v1/inventarios/capturadores/?inventario=invalido').status_code, 400)
        otro = Inventario.objects.create(bodega=self.bodega, nombre='Otro', creado_por=self.supervisor)
        self.assertEqual(client.get(f'/api/v1/inventarios/capturadores/?inventario={otro.public_id}')
                         .json()['capturadores'], [])

    def test_qr_por_turno_rechaza_un_turno_ajeno(self) -> None:
        device = self.create_device()['id']
        otro = self.create_device('Otro')['id']
        url = f'/api/v1/inventarios/{self.inventario.public_id}/asignar/'
        turno = self.post(self.supervisor, url, {'dispositivo': device, 'tipo': 'a', 'zona': 'Z1'}).json()
        ajeno = self.post(self.supervisor, url, {'dispositivo': otro, 'tipo': 'b', 'zona': 'Z1'}).json()
        qr_url = f'/api/v1/inventarios/capturadores/{device}/qr/'
        generado = self.post(self.supervisor, qr_url, {'inventario': str(self.inventario.public_id),
                                                        'asignacion': turno['id']})
        self.assertEqual(generado.status_code, 200)
        self.assertEqual(generado.json()['configuracion']['turno'], turno['id'])
        self.assertEqual(generado.json()['configuracion']['zona'], 'Z1')
        # El turno de otro capturador no habilita el QR de este equipo.
        self.assertEqual(self.post(self.supervisor, qr_url, {'inventario': str(self.inventario.public_id),
                                                              'asignacion': ajeno['id']}).status_code, 409)
        self.assertEqual(self.post(self.supervisor, qr_url, {'inventario': str(self.inventario.public_id),
                                                              'asignacion': 'no-uuid'}).status_code, 400)

    def test_reconfigurar_turno_zona_tipo_y_conflictos(self) -> None:
        device = self.create_device()['id']
        url = f'/api/v1/inventarios/{self.inventario.public_id}/asignar/'
        a = self.post(self.supervisor, url, {'dispositivo': device, 'tipo': 'a', 'zona': 'Z1'}).json()
        route = f'/api/v1/inventarios/asignaciones/{a["id"]}/turno/'
        # Solo el supervisor reconfigura.
        self.assertEqual(self.post(self.a, route, {'zona': 'Z2', 'tipo': 'a'}).status_code, 403)
        # Cambiar el tipo a uno ya usado en la misma zona es un conflicto.
        otro = self.create_device('Otro')['id']
        b = self.post(self.supervisor, url, {'dispositivo': otro, 'tipo': 'b', 'zona': 'Z1'}).json()
        self.assertEqual(self.post(self.supervisor, route, {'zona': 'Z1', 'tipo': 'b'}).status_code, 409)
        # Un conteo único no puede compartir zona con otro turno.
        self.assertEqual(self.post(self.supervisor, route, {'zona': 'Z1', 'tipo': 'unico'}).status_code, 409)
        # Mover la zona arrastra al turno homólogo: los A/B siguen compartiendo zona.
        movido = self.post(self.supervisor, route, {'zona': 'Z2', 'tipo': 'a'})
        self.assertEqual(movido.status_code, 200)
        self.assertEqual(movido.json()['zona'], 'Z2')
        self.assertEqual(movido.json()['turnos_movidos'], 2)
        self.assertEqual(Asignacion.objects.get(public_id=b['id']).zona.codigo, 'Z2')
        # La zona destino no puede repetir un tipo ya usado en ella.
        tercero = self.create_device('Tercero')['id']
        self.assertEqual(self.post(self.supervisor, url,
                                   {'dispositivo': tercero, 'tipo': 'a', 'zona': 'Z2'}).status_code, 409)
        # Con conteos registrados la configuración ya no se toca.
        evento = {'evento': str(uuid.uuid4()), 'zona': 'Z2', 'ubicacion': 'E1',
                  'producto': 'SKU1', 'cantidad': '1'}
        operador = TokenMovil.objects.get(public_id=device).usuario
        self.assertEqual(self.post(operador, f'/api/v1/inventarios/asignaciones/{a["id"]}/sincronizar/',
                                   {'eventos': [evento]}).status_code, 200)
        self.assertEqual(self.post(self.supervisor, route, {'zona': 'Z3', 'tipo': 'a'}).status_code, 409)
        self.assertEqual(self.post(self.supervisor, route, {'zona': '', 'tipo': 'a'}).status_code, 400)

    @override_settings(INVENTARIO_APP_TOKEN='d' * 48,
                       CACHES={'api_rate_limit': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
    def test_configuracion_movil_incluye_nombres_de_la_configuracion(self) -> None:
        device = self.create_device()['id']
        url = f'/api/v1/inventarios/{self.inventario.public_id}/asignar/'
        turno = self.post(self.supervisor, url, {'dispositivo': device, 'tipo': 'a', 'zona': 'Z1'}).json()
        qr_url = f'/api/v1/inventarios/capturadores/{device}/qr/'
        codigo = json.loads(self.post(self.supervisor, qr_url,
                                      {'inventario': str(self.inventario.public_id)}).json()['contenido_qr'])['codigo']
        mobile = Client()
        app_auth = {'HTTP_AUTHORIZATION': 'Bearer ' + 'd' * 48}
        respuesta = mobile.post('/api/v1/inventarios/movil/vincular/', json.dumps({'codigo': codigo}),
                                 content_type='application/json', **app_auth)
        self.assertEqual(respuesta.status_code, 200)
        token = respuesta.json()['token']
        headers = {'HTTP_AUTHORIZATION': f'Bearer {token}'}
        config = mobile.get(f'/api/v1/inventarios/movil/{self.inventario.public_id}/configuracion/', **headers)
        self.assertEqual(config.status_code, 200)
        datos = config.json()
        self.assertEqual(datos['inventario_nombre'], self.inventario.nombre)
        self.assertEqual(datos['bodega_nombre'], 'Principal')
        self.assertEqual(datos['contador'], 'Equipo')
        self.assertEqual(datos['turnos'][0]['tipo_nombre'], 'Parte A')
        self.assertEqual(datos['turnos'][0]['zona'], 'Z1')
        self.assertEqual(datos['turnos'][0]['id'], turno['id'])

    def test_eliminar_capturador_exige_supervisor_y_libera_su_historial(self) -> None:
        device = self.create_device()['id']
        url = f'/api/v1/inventarios/{self.inventario.public_id}/asignar/'
        turno = self.post(self.supervisor, url, {'dispositivo': device, 'tipo': 'a', 'zona': 'Z1'}).json()
        eliminar = f'/api/v1/inventarios/capturadores/{device}/eliminar/'
        self.assertEqual(self.post(self.a, eliminar, {}).status_code, 403)
        self.assertEqual(self.post(self.supervisor, eliminar, {}).status_code, 200)
        self.assertFalse(TokenMovil.objects.filter(public_id=device).exists())
        self.assertFalse(Asignacion.objects.filter(public_id=turno['id']).exists())
        self.assertEqual(self.post(self.supervisor, eliminar, {}).status_code, 404)

    def test_eliminar_capturador_con_qr_emitido(self) -> None:
        """El turno referenciado por el token no debe bloquear la eliminación."""
        url = '/api/v1/inventarios/capturadores/crear/'
        creado = self.post(self.supervisor, url, {'nombre': 'Equipo', 'inventario': str(self.inventario.public_id),
                                                  'zona': 'Z1', 'tipo': 'unico'}).json()
        qr = self.post(self.supervisor, f'/api/v1/inventarios/capturadores/{creado["id"]}/qr/',
                       {'inventario': str(self.inventario.public_id)})
        self.assertEqual(qr.status_code, 200)
        self.assertIsNotNone(TokenMovil.objects.get(public_id=creado['id']).vinculacion_asignacion_id)
        self.assertEqual(self.post(self.supervisor, f'/api/v1/inventarios/capturadores/{creado["id"]}/eliminar/',
                                   {}).status_code, 200)
        self.assertFalse(TokenMovil.objects.filter(public_id=creado['id']).exists())
        self.assertFalse(Asignacion.objects.filter(public_id=creado['turno']['id']).exists())

    def test_capturador_con_conteos_no_se_elimina(self) -> None:
        device = self.create_device()['id']
        url = f'/api/v1/inventarios/{self.inventario.public_id}/asignar/'
        turno = self.post(self.supervisor, url, {'dispositivo': device, 'tipo': 'a', 'zona': 'Z1'}).json()
        evento = {'evento': str(uuid.uuid4()), 'zona': 'Z1', 'ubicacion': 'U1',
                  'producto': 'SKU1', 'cantidad': '1'}
        operador = TokenMovil.objects.get(public_id=device).usuario
        self.assertEqual(self.post(operador, f'/api/v1/inventarios/asignaciones/{turno["id"]}/sincronizar/',
                                   {'eventos': [evento]}).status_code, 200)
        self.assertEqual(self.post(self.supervisor, f'/api/v1/inventarios/capturadores/{device}/eliminar/', {}).status_code, 409)
        self.assertTrue(TokenMovil.objects.filter(public_id=device).exists())

    def test_alta_de_capturador_asigna_turno_con_zona_y_tipo(self) -> None:
        url = '/api/v1/inventarios/capturadores/crear/'
        inventario = str(self.inventario.public_id)
        # El turno exige zona y tipo cuando se registra con inventario.
        self.assertEqual(self.post(self.supervisor, url,
                                   {'nombre': 'Equipo', 'inventario': inventario, 'tipo': 'a'}).status_code, 400)
        self.assertEqual(self.post(self.supervisor, url,
                                   {'nombre': 'Equipo', 'inventario': inventario, 'zona': 'Z1'}).status_code, 400)
        creado = self.post(self.supervisor, url,
                           {'nombre': 'Equipo', 'inventario': inventario, 'zona': 'Z1', 'tipo': 'a'})
        self.assertEqual(creado.status_code, 201)
        datos = creado.json()
        self.assertEqual(datos['turno']['zona'], 'Z1')
        self.assertEqual(datos['turno']['tipo'], 'a')
        self.assertEqual(datos['turno']['operador'], 'Equipo')
        self.assertEqual(datos['turno']['inventario'], inventario)
        turno = Asignacion.objects.get(public_id=datos['turno']['id'])
        self.assertEqual(turno.inventario, self.inventario)
        self.assertEqual(turno.zona.codigo, 'Z1')
        # Un segundo tipo A choca con la regla y no deja capturador huérfano.
        antes = TokenMovil.objects.count()
        choque = self.post(self.supervisor, url,
                           {'nombre': 'Choca', 'inventario': inventario, 'zona': 'Z1', 'tipo': 'a'})
        self.assertEqual(choque.status_code, 409)
        self.assertIn('Parte A', choque.json()['error'])
        self.assertEqual(TokenMovil.objects.count(), antes)
        # Sin inventario no se registra; sin turno conserva su inventario fijo.
        self.assertEqual(self.post(self.supervisor, url, {'nombre': 'Solo'}).status_code, 400)
        sin_turno = self.post(self.supervisor, url, {'nombre': 'Solo', 'inventario': inventario})
        self.assertEqual(sin_turno.status_code, 201)
        self.assertNotIn('turno', sin_turno.json())
        self.assertEqual(TokenMovil.objects.get(public_id=sin_turno.json()['id']).inventario, self.inventario)
        self.assertFalse(Asignacion.objects.filter(
            usuario__username__startswith='capturador_',
            usuario__capturador_inventario__nombre='Solo').exists())

    def test_capturador_no_puede_asignarse_a_otro_inventario(self) -> None:
        device = self.create_device()['id']
        otro = Inventario.objects.create(bodega=self.bodega, nombre='Otro', creado_por=self.supervisor)
        ruta = f'/api/v1/inventarios/{otro.public_id}/asignar/'
        respuesta = self.post(self.supervisor, ruta, {'dispositivo': device, 'tipo': 'unico', 'zona': 'Z1'})
        self.assertEqual(respuesta.status_code, 400)
        usuario = TokenMovil.objects.get(public_id=device).usuario
        self.assertEqual(self.post(self.supervisor, ruta, {'usuario': usuario.username,
                                                         'tipo': 'unico', 'zona': 'Z1'}).status_code, 409)
        self.assertEqual(self.post(self.supervisor, f'/api/v1/inventarios/capturadores/{device}/qr/',
                                   {'inventario': str(otro.public_id)}).status_code, 409)
        self.assertFalse(Asignacion.objects.filter(inventario=otro, usuario=usuario).exists())

    def test_token_de_equipo_no_accede_a_turnos_historicos_ajenos(self) -> None:
        dispositivo = TokenMovil.objects.create(nombre='Equipo', usuario=self.a, inventario=self.inventario,
                                                token_hash=huella('x' * 48))
        otro = Inventario.objects.create(bodega=self.bodega, nombre='Otro', creado_por=self.supervisor)
        turno = Asignacion.objects.create(inventario=otro, usuario=self.a, zona=self.zona, tipo='a')
        mobile = Client()
        headers = {'HTTP_AUTHORIZATION': f"Bearer {'x' * 48}"}
        self.assertEqual(mobile.get('/api/v1/inventarios/movil/', **headers).json()['inventarios'], [])
        self.assertEqual(mobile.get(f'/api/v1/inventarios/movil/{otro.public_id}/configuracion/',
                                    **headers).status_code, 404)
        sync = f'/api/v1/inventarios/movil/asignaciones/{turno.public_id}/sincronizar/'
        evento = {'evento': str(uuid.uuid4()), 'zona': 'Z', 'ubicacion': 'U',
                  'producto': 'SKU1', 'cantidad': '1'}
        self.assertEqual(mobile.post(sync, json.dumps({'eventos': [evento]}),
                                     content_type='application/json', **headers).status_code, 404)
        self.assertEqual(mobile.post(
            f'/api/v1/inventarios/movil/asignaciones/{turno.public_id}/finalizar/',
            content_type='application/json', **headers).status_code, 404)
        self.assertFalse(Conteo.objects.filter(asignacion=turno).exists())
        self.assertIsNone(dispositivo.vinculacion_asignacion_id)

    def test_migracion_revoca_multinventario_sin_borrar_conteos(self) -> None:
        otro = Inventario.objects.create(bodega=self.bodega, nombre='Otro', creado_por=self.supervisor)
        primero = Asignacion.objects.create(inventario=self.inventario, usuario=self.a,
                                            zona=self.zona, tipo='a')
        Asignacion.objects.create(inventario=otro, usuario=self.a, zona=self.zona, tipo='a')
        Conteo.objects.create(asignacion=primero, ubicacion=self.ubicacion,
                              producto_codigo='SKU1', cantidad=1)
        dispositivo = TokenMovil.objects.create(nombre='Equipo anterior', usuario=self.a,
                                                token_hash=huella('token-anterior'))
        migracion = importlib.import_module('modulo.inventario.migrations.0007_tokenmovil_inventario')
        migracion.vincular_inventarios(django_apps, None)
        dispositivo.refresh_from_db()
        self.assertFalse(dispositivo.activo)
        self.assertIsNone(dispositivo.inventario_id)
        self.assertEqual(Conteo.objects.filter(asignacion=primero).count(), 1)

    def test_migracion_vincula_inventario_unico_y_revoca_sin_turnos(self) -> None:
        Asignacion.objects.create(inventario=self.inventario, usuario=self.a, zona=self.zona, tipo='a')
        equipo = TokenMovil.objects.create(nombre='Con turno', usuario=self.a,
                                           token_hash=huella('anterior-a'))
        sin_turno = TokenMovil.objects.create(nombre='Sin turno', usuario=self.b,
                                              token_hash=huella('anterior-b'))
        migracion = importlib.import_module('modulo.inventario.migrations.0007_tokenmovil_inventario')
        migracion.vincular_inventarios(django_apps, None)
        equipo.refresh_from_db()
        sin_turno.refresh_from_db()
        self.assertEqual(equipo.inventario, self.inventario)
        self.assertTrue(equipo.activo)
        self.assertFalse(sin_turno.activo)
        self.assertIsNone(sin_turno.inventario_id)

    def test_importar_catalogo_movil_exige_token_de_equipo(self) -> None:
        """La importación desde I-NET se hace desde la app, no desde la web."""
        url = '/api/v1/inventarios/movil/catalogo/importar/'
        self.assertEqual(self.post(self.supervisor, url, {'pagina': 1}).status_code, 401)
        with override_settings(INVENTARIO_APP_TOKEN='a' * 48):
            aplicacion = Client(enforce_csrf_checks=True).post(
                url, json.dumps({'pagina': 1}), content_type='application/json',
                HTTP_AUTHORIZATION=f'Bearer {"a" * 48}',
            )
        self.assertEqual(aplicacion.status_code, 401)
        creado = self.create_device()
        token = 'k' * 48
        TokenMovil.objects.filter(public_id=creado['id']).update(token_hash=huella(token))
        client = Client(enforce_csrf_checks=True)
        auth = {'HTTP_AUTHORIZATION': f'Bearer {token}'}
        self.assertEqual(client.post(url, json.dumps({'pagina': 0}), content_type='application/json',
                                     **auth).status_code, 400)
        with patch('modulo.inventario.views.api.importar_pagina', Mock(return_value=(150, True))) as importar:
            respuesta = client.post(url, json.dumps({'pagina': 2, 'tamano': 150}),
                                    content_type='application/json', **auth)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json(), {'importados': 150, 'pagina': 2, 'hay_mas': True})
        importar.assert_called_once_with(2, 150)
        with patch('modulo.inventario.views.api.importar_pagina',
                   Mock(side_effect=CatalogoNoDisponible('No se pudo consultar I-NET.'))):
            caido = client.post(url, json.dumps({'pagina': 1}), content_type='application/json', **auth)
        self.assertEqual(caido.status_code, 503)
        self.assertEqual(caido.json()['error'], 'No se pudo consultar I-NET.')

    def test_permisos_y_asignacion_cruzada(self) -> None:
        url = f'/api/v1/inventarios/{self.inventario.public_id}/asignar/'
        body = {'usuario': self.a.username, 'tipo': 'a'}
        self.assertEqual(self.post(self.a, url, body).status_code, 403)
        self.assertEqual(self.post(self.supervisor, url, body).status_code, 201)
        self.assertEqual(self.post(self.supervisor, url, {**body, 'tipo': 'b'}).status_code, 409)
        self.assertEqual(self.post(self.supervisor, url, {**body, 'usuario': self.b.username, 'tipo': 'b'}).status_code, 201)
        self.assertEqual(self.post(self.supervisor, url, {**body, 'usuario': self.b.username, 'tipo': 'unico'}).status_code, 409)
        self.assertEqual(self.post(self.supervisor, url, {**body, 'usuario': ''}).status_code, 400)

    def test_capturador_exige_zona_y_cada_zona_admite_su_par(self) -> None:
        device = self.create_device()['id']
        url = f'/api/v1/inventarios/{self.inventario.public_id}/asignar/'
        self.assertEqual(self.post(self.supervisor, url, {'dispositivo': device, 'tipo': 'a'}).status_code, 400)
        self.assertEqual(self.post(self.supervisor, url, {'dispositivo': device, 'tipo': 'a', 'zona': 'Z1'}).status_code, 201)
        otro = self.create_device('Otro')['id']
        # Otra zona del mismo inventario admite su propio par A/B.
        self.assertEqual(self.post(self.supervisor, url, {'dispositivo': otro, 'tipo': 'b', 'zona': 'Z2'}).status_code, 201)
        # En la misma zona no se repite el tipo ya usado.
        tercero = self.create_device('Tercero')['id']
        self.assertEqual(self.post(self.supervisor, url, {'dispositivo': tercero, 'tipo': 'a', 'zona': 'Z1'}).status_code, 409)
        self.assertEqual(self.post(self.supervisor, url, {'dispositivo': tercero, 'tipo': 'b', 'zona': 'Z1'}).status_code, 201)
        self.assertEqual(Zona.objects.filter(codigo='Z1', bodega=self.bodega).count(), 1)
        self.assertEqual(Zona.objects.filter(codigo='Z2', bodega=self.bodega).count(), 1)

    def test_reintento_mismo_evento_y_conflicto(self) -> None:
        turno = self.assign(self.a, 'unico')
        url = f'/api/v1/inventarios/asignaciones/{turno.public_id}/sincronizar/'
        evento = {'evento': str(uuid.uuid4()), 'producto': 'BARRA', 'cantidad': '2.500'}
        self.assertEqual(self.post(self.a, url, {'eventos': [evento]}).status_code, 200)
        self.assertEqual(self.post(self.a, url, {'eventos': [evento]}).status_code, 200)
        self.assertEqual(Conteo.objects.count(), 1)
        self.assertEqual(self.post(self.b, url, {'eventos': [evento]}).status_code, 404)
        self.assertEqual(self.post(self.a, url, {'eventos': [{**evento, 'cantidad': '3'}]}).status_code, 409)
        self.assertEqual(self.post(self.a, url, {'eventos': [{**evento, 'evento': 'invalido'}]}).status_code, 400)

    def test_analisis_diferencias_faltantes_unico_y_cierre(self) -> None:
        a = self.assign(self.a, 'a')
        b = self.assign(self.b, 'b')
        for turno, user, quantity in ((a, self.a, '2'), (b, self.b, '3')):
            url = f'/api/v1/inventarios/asignaciones/{turno.public_id}/sincronizar/'
            self.assertEqual(self.post(user, url, {'eventos': [{'evento': str(uuid.uuid4()),
                                                                 'producto': 'SKU1', 'cantidad': quantity}]}).status_code, 200)
        detail = f'/api/v1/inventarios/{self.inventario.public_id}/'
        client = Client()
        client.force_login(self.supervisor)
        resultado = client.get(detail).json()['resultados'][0]
        self.assertEqual(resultado['estado'], 'pendiente')
        self.assertEqual(resultado['descripcion'], 'Prueba')
        self.assertEqual(resultado['contador_a'], self.a.username)
        self.assertEqual(resultado['contador_b'], self.b.username)
        self.assertIsNone(resultado['contador_unico'])
        self.assertEqual(self.post(self.supervisor, f'{detail}cerrar/', {}).status_code, 409)
        for turno, user in ((a, self.a), (b, self.b)):
            self.assertEqual(self.post(user, f'/api/v1/inventarios/asignaciones/{turno.public_id}/finalizar/', {}).status_code, 200)
        self.assertEqual(client.get(detail).json()['resultados'][0]['estado'], 'diferencia')
        self.assertEqual(self.post(self.supervisor, f'{detail}cerrar/', {}).status_code, 200)
        self.assertEqual(client.get(detail).json()['resultados'][0]['estado'], 'diferencia')
        self.assertEqual(self.post(self.a, f'/api/v1/inventarios/asignaciones/{a.public_id}/sincronizar/',
                                   {'eventos': [{'evento': str(uuid.uuid4()), 'producto': 'SKU1', 'cantidad': '1'}]}).status_code, 409)
        ProductoSnapshot.objects.filter(codigo='SKU1').delete()
        self.assertEqual(client.get(detail).json()['resultados'][0]['descripcion'], '')

    def test_solo_conteo_coincide_y_ausencia_en_b_es_faltante(self) -> None:
        solo = self.assign(self.a, 'unico')
        self.post(self.a, f'/api/v1/inventarios/asignaciones/{solo.public_id}/sincronizar/',
                  {'eventos': [{'evento': str(uuid.uuid4()), 'producto': 'SKU1', 'cantidad': '1'}]})
        self.post(self.a, f'/api/v1/inventarios/asignaciones/{solo.public_id}/finalizar/', {})
        client = Client()
        client.force_login(self.supervisor)
        url = f'/api/v1/inventarios/{self.inventario.public_id}/'
        self.assertEqual(client.get(url).json()['resultados'][0]['estado'], 'coincidente')
        second = Inventario.objects.create(bodega=self.bodega, nombre='Otro ciclo', creado_por=self.supervisor)
        a = Asignacion.objects.create(inventario=second, ubicacion=self.ubicacion, usuario=self.a, tipo='a')
        b = Asignacion.objects.create(inventario=second, ubicacion=self.ubicacion, usuario=self.b, tipo='b')
        self.post(self.a, f'/api/v1/inventarios/asignaciones/{a.public_id}/sincronizar/',
                  {'eventos': [{'evento': str(uuid.uuid4()), 'producto': 'SKU1', 'cantidad': '1'}]})
        for turno, user in ((a, self.a), (b, self.b)):
            self.post(user, f'/api/v1/inventarios/asignaciones/{turno.public_id}/finalizar/', {})
        self.assertEqual(client.get(f'/api/v1/inventarios/{second.public_id}/').json()['resultados'][0]['estado'], 'faltante')

    def test_supervisor_reabre_turno_finalizado_si_inventario_abierto(self) -> None:
        turno = self.assign(self.a, 'unico')
        sync = f'/api/v1/inventarios/asignaciones/{turno.public_id}/sincronizar/'
        finish = f'/api/v1/inventarios/asignaciones/{turno.public_id}/finalizar/'
        reopen = f'/api/v1/inventarios/asignaciones/{turno.public_id}/reabrir/'
        primero = {'evento': str(uuid.uuid4()), 'producto': 'SKU1', 'cantidad': '1'}
        segundo = {'evento': str(uuid.uuid4()), 'producto': 'SKU1', 'cantidad': '2'}
        self.assertEqual(self.post(self.a, sync, {'eventos': [primero]}).status_code, 200)
        self.assertEqual(self.post(self.a, finish, {}).status_code, 200)
        self.assertEqual(self.post(self.a, sync, {'eventos': [segundo]}).status_code, 409)
        self.assertEqual(self.post(self.a, reopen, {}).status_code, 403)
        self.assertEqual(Client().post(reopen, json.dumps({}), content_type='application/json').status_code, 401)
        respuesta = self.post(self.supervisor, reopen, {})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json(), {'reabierto': True, 'finalizado': False})
        turno.refresh_from_db()
        self.assertIsNone(turno.finalizada_en)
        cliente = Client()
        cliente.force_login(self.supervisor)
        detalle = cliente.get(f'/api/v1/inventarios/{self.inventario.public_id}/').json()
        self.assertEqual(detalle['asignaciones'][0]['finalizado'], False)
        self.assertEqual(self.post(self.a, sync, {'eventos': [segundo]}).status_code, 200)
        self.assertEqual(Conteo.objects.filter(asignacion=turno).count(), 2)
        self.assertEqual(self.post(self.supervisor, reopen, {}).status_code, 200)
        self.assertEqual(self.post(self.a, finish, {}).status_code, 200)
        turno.refresh_from_db()
        self.assertIsNotNone(turno.finalizada_en)
        self.assertEqual(self.post(self.supervisor, f'/api/v1/inventarios/asignaciones/{uuid.uuid4()}/reabrir/',
                                   {}).status_code, 404)
        self.inventario.estado = Inventario.Estado.CERRADO
        self.inventario.save(update_fields=['estado'])
        self.assertEqual(self.post(self.supervisor, reopen, {}).status_code, 409)
        turno.refresh_from_db()
        self.assertIsNotNone(turno.finalizada_en)

    @patch('modulo.inventario.views.api.buscar_bodega')
    def test_csrf_y_bodega_de_inet(self, buscar: Mock) -> None:
        buscar.return_value = {'codigo': '2', 'nombre': 'Bodega I-NET'}
        url = '/api/v1/inventarios/crear/'
        self.assertEqual(self.post(self.supervisor, url, {'nombre': 'Otro', 'bodega': '2'}).status_code, 201)
        self.assertEqual(Bodega.objects.get(codigo='2').nombre, 'Bodega I-NET')
        buscar.assert_called_once_with('2')
        buscar.return_value = None
        self.assertEqual(self.post(self.supervisor, url, {'nombre': 'Inválido', 'bodega': '3'}).status_code, 400)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.supervisor)
        self.assertEqual(client.post(url, json.dumps({
            'nombre': 'Sin CSRF', 'bodega': '1',
        }), content_type='application/json').status_code, 403)

    @patch('modulo.inventario.views.api.buscar_bodega')
    def test_varias_bodegas_para_stock_no_dividen_el_conteo(self, buscar: Mock) -> None:
        buscar.side_effect = lambda codigo: {'codigo': codigo, 'nombre': f'Bodega {codigo}'}
        url = '/api/v1/inventarios/crear/'
        datos = {'nombre': 'Ciclo múltiple', 'bodegas': ['01', '02']}
        self.assertEqual(self.post(self.supervisor, url, {**datos, 'bodegas': []}).status_code, 400)
        self.assertEqual(self.post(self.supervisor, url, {**datos, 'bodegas': ['01', '01']}).status_code, 400)
        creado = self.post(self.supervisor, url, datos)
        self.assertEqual(creado.status_code, 201)
        inventario = Inventario.objects.get(public_id=creado.json()['id'])
        self.assertEqual(set(inventario.bodegas.values_list('codigo', flat=True)), {'01', '02'})
        cliente = Client()
        cliente.force_login(self.supervisor)
        detalle = cliente.get(f'/api/v1/inventarios/{inventario.public_id}/').json()
        self.assertEqual({b['codigo'] for b in detalle['bodegas']}, {'01', '02'})
        self.assertEqual(Inventario.objects.filter(pk=inventario.pk).count(), 1)
        asignado = self.post(self.supervisor, f'/api/v1/inventarios/{inventario.public_id}/asignar/',
                             {'usuario': self.a.username, 'tipo': 'unico', 'zona': 'Z1'})
        self.assertEqual(asignado.status_code, 201)
        self.assertEqual(Asignacion.objects.filter(inventario=inventario).count(), 1)

    def test_migracion_bodegas_stock_preserva_inventario_anterior(self) -> None:
        migracion = importlib.import_module('modulo.inventario.migrations.0008_inventario_bodegas')
        migracion.asociar_bodegas(django_apps, Mock(connection=Mock(alias='default')))
        self.assertEqual(list(self.inventario.bodegas.values_list('codigo', flat=True)), ['01'])
        self.assertEqual(self.inventario.bodega, self.bodega)

    def test_sincronizacion_todo_o_nada_y_codigo_barra_ambiguo(self) -> None:
        turno = self.assign(self.a, 'unico')
        url = f'/api/v1/inventarios/asignaciones/{turno.public_id}/sincronizar/'
        valid = {'evento': str(uuid.uuid4()), 'producto': 'SKU1', 'cantidad': '1'}
        invalid = {'evento': str(uuid.uuid4()), 'producto': 'DESCONOCIDO', 'cantidad': '1'}
        self.assertEqual(self.post(self.a, url, {'eventos': [valid, invalid]}).status_code, 400)
        self.assertEqual(Conteo.objects.count(), 0)
        ProductoSnapshot.objects.create(codigo='SKU2', descripcion='Otro', codigo_barra='BARRA')
        self.assertEqual(self.post(self.a, url, {'eventos': [{**valid, 'producto': 'BARRA'}]}).status_code, 409)
        self.assertEqual(Conteo.objects.count(), 0)
        ProductoBarra.objects.create(producto_id='SKU1', codigo_barra='DUPLICADO')
        ProductoBarra.objects.create(producto_id='SKU2', codigo_barra='DUPLICADO')
        self.assertEqual(
            self.post(self.a, url, {'eventos': [{**valid, 'producto': 'DUPLICADO'}]}).status_code,
            409,
        )
        self.assertEqual(Conteo.objects.count(), 0)

    def test_catalogo_expone_codigos_alternativos_y_embalaje(self) -> None:
        ProductoSnapshot.objects.filter(codigo='SKU1').update(embalaje=Decimal('12'))
        ProductoBarra.objects.create(producto_id='SKU1', codigo_barra='7702147235378')
        client = Client()
        client.force_login(self.a)
        pagina = client.get('/api/v1/inventarios/catalogo/?pagina=1&tamano=10').json()
        fila = next(producto for producto in pagina['productos'] if producto['codigo'] == 'SKU1')
        self.assertEqual(fila['embalaje'], '12')
        self.assertIn('7702147235378', fila['barras'])
        self.assertIn('BARRA', fila['barras'])
        turno = self.assign(self.a, 'unico')
        url = f'/api/v1/inventarios/asignaciones/{turno.public_id}/sincronizar/'
        event = {'evento': str(uuid.uuid4()), 'producto': '7702147235378', 'cantidad': '1'}
        self.assertEqual(self.post(self.a, url, {'eventos': [event]}).status_code, 200)
        self.assertEqual(Conteo.objects.get().producto_codigo, 'SKU1')

    @override_settings(INVENTARIO_APP_TOKEN='a' * 48)
    def test_token_env_conteo_zona_y_revocacion_por_configuracion(self) -> None:
        headers = {'HTTP_AUTHORIZATION': f"Bearer {'a' * 48}", 'HTTP_X_CONTADOR': self.a.username}
        mobile = Client(enforce_csrf_checks=True)
        self.assertEqual(mobile.get('/api/v1/inventarios/movil/', **headers).status_code, 200)
        self.assertEqual(mobile.get('/api/v1/inventarios/movil/').status_code, 401)
        turno = Asignacion.objects.create(inventario=self.inventario, usuario=self.a, tipo='unico')
        config = mobile.get(f'/api/v1/inventarios/movil/{self.inventario.public_id}/configuracion/', **headers)
        self.assertIsNone(config.json()['turnos'][0]['zona'])
        url = f'/api/v1/inventarios/movil/asignaciones/{turno.public_id}/sincronizar/'
        event = {'evento': str(uuid.uuid4()), 'zona': 'NUEVA-ZONA', 'ubicacion': 'ESCANEADA',
                 'producto': 'SKU1', 'cantidad': '2'}
        self.assertEqual(mobile.post(url, json.dumps({'eventos': [event]}), content_type='application/json', **headers).status_code, 200)
        self.assertEqual(Conteo.objects.get().ubicacion.codigo, 'ESCANEADA')
        self.assertEqual(Conteo.objects.get().ubicacion.zona.codigo, 'NUEVA-ZONA')
        self.assertEqual(Conteo.objects.get().ubicacion.zona.bodega, self.bodega)
        self.assertEqual(mobile.post(url, json.dumps({'eventos': [event]}), content_type='application/json', **headers).status_code, 200)
        other = {**headers, 'HTTP_X_CONTADOR': self.b.username}
        self.assertEqual(mobile.post(url, json.dumps({'eventos': [event]}), content_type='application/json', **other).status_code, 404)
        with override_settings(INVENTARIO_APP_TOKEN='b' * 48):
            self.assertEqual(mobile.get('/api/v1/inventarios/movil/', **headers).status_code, 401)
        with override_settings(INVENTARIO_APP_TOKEN=''):
            self.assertEqual(mobile.get('/api/v1/inventarios/movil/', **headers).status_code, 401)

    def test_zona_compara_ubicaciones_escaneadas_sin_registrarlas_previamente(self) -> None:
        a = Asignacion.objects.create(inventario=self.inventario, zona=self.zona, usuario=self.a, tipo='a')
        b = Asignacion.objects.create(inventario=self.inventario, zona=self.zona, usuario=self.b, tipo='b')
        self.assertFalse(Ubicacion.objects.filter(codigo='NUEVA').exists())
        for turno, user, location, amount in ((a, self.a, 'NUEVA', '2'),
                                              (b, self.b, 'NUEVA', '2'),
                                              (a, self.a, 'FALTA', '1')):
            url = f'/api/v1/inventarios/asignaciones/{turno.public_id}/sincronizar/'
            event = {'evento': str(uuid.uuid4()), 'ubicacion': location, 'producto': 'SKU1', 'cantidad': amount}
            self.assertEqual(self.post(user, url, {'eventos': [event]}).status_code, 200)
        for turno, user in ((a, self.a), (b, self.b)):
            self.post(user, f'/api/v1/inventarios/asignaciones/{turno.public_id}/finalizar/', {})
        client = Client()
        client.force_login(self.supervisor)
        rows = client.get(f'/api/v1/inventarios/{self.inventario.public_id}/').json()['resultados']
        self.assertEqual({row['ubicacion_codigo']: row['estado'] for row in rows},
                         {'NUEVA': 'coincidente', 'FALTA': 'faltante'})
        por_ubicacion = {row['ubicacion_codigo']: row for row in rows}
        self.assertEqual(por_ubicacion['NUEVA']['contador_a'], self.a.username)
        self.assertEqual(por_ubicacion['NUEVA']['contador_b'], self.b.username)
        self.assertIsNone(por_ubicacion['FALTA']['contador_b'])

    def test_lote_invalido_no_crea_ubicacion(self) -> None:
        a = Asignacion.objects.create(inventario=self.inventario, zona=self.zona, usuario=self.a, tipo='unico')
        url = f'/api/v1/inventarios/asignaciones/{a.public_id}/sincronizar/'
        event = {'evento': str(uuid.uuid4()), 'ubicacion': 'NO-GUARDAR',
                 'producto': 'DESCONOCIDO', 'cantidad': '1'}
        self.assertEqual(self.post(self.a, url, {'eventos': [event]}).status_code, 400)
        self.assertFalse(Ubicacion.objects.filter(codigo='NO-GUARDAR').exists())

    @override_settings(INVENTARIO_APP_TOKEN='c' * 48)
    def test_turnos_globales_comparan_zona_ubicacion_y_producto(self) -> None:
        ruta = f'/api/v1/inventarios/{self.inventario.public_id}/asignar/'
        self.assertEqual(self.post(self.supervisor, ruta, {'usuario': self.a.username, 'tipo': 'a'}).status_code, 201)
        self.assertEqual(self.post(self.supervisor, ruta, {'usuario': self.b.username, 'tipo': 'b'}).status_code, 201)
        turnos = {turno.tipo: turno for turno in Asignacion.objects.filter(inventario=self.inventario)}
        mobile = Client(enforce_csrf_checks=True)
        for tipo, usuario, zona, ubicacion, cantidad in (
            ('a', self.a, 'Z1', 'E1', '2'), ('b', self.b, 'Z1', 'E1', '2'),
            ('a', self.a, 'Z2', 'E1', '1'), ('b', self.b, 'Z2', 'E2', '1'),
        ):
            headers = {'HTTP_AUTHORIZATION': f"Bearer {'c' * 48}", 'HTTP_X_CONTADOR': usuario.username}
            url = f'/api/v1/inventarios/movil/asignaciones/{turnos[tipo].public_id}/sincronizar/'
            event = {'evento': str(uuid.uuid4()), 'zona': zona, 'ubicacion': ubicacion,
                     'producto': 'SKU1', 'cantidad': cantidad}
            self.assertEqual(mobile.post(url, json.dumps({'eventos': [event]}), content_type='application/json',
                                         **headers).status_code, 200)
        client = Client()
        client.force_login(self.supervisor)
        detalle = f'/api/v1/inventarios/{self.inventario.public_id}/'
        self.assertTrue(all(row['estado'] == 'pendiente' for row in client.get(detalle).json()['resultados']))
        for tipo, usuario in (('a', self.a), ('b', self.b)):
            headers = {'HTTP_AUTHORIZATION': f"Bearer {'c' * 48}", 'HTTP_X_CONTADOR': usuario.username}
            url = f'/api/v1/inventarios/movil/asignaciones/{turnos[tipo].public_id}/finalizar/'
            self.assertEqual(mobile.post(url, '{}', content_type='application/json', **headers).status_code, 200)
        resultados = client.get(detalle).json()['resultados']
        self.assertEqual({(r['zona'], r['ubicacion_codigo']): r['estado'] for r in resultados}, {
            ('Z1', 'E1'): 'coincidente', ('Z2', 'E1'): 'faltante', ('Z2', 'E2'): 'faltante',
        })
        self.assertEqual(self.post(self.supervisor, f'{detalle}cerrar/', {}).status_code, 200)

    def test_usuario_no_puede_tomar_dos_turnos_globales(self) -> None:
        ruta = f'/api/v1/inventarios/{self.inventario.public_id}/asignar/'
        self.assertEqual(self.post(self.supervisor, ruta, {'usuario': self.a.username, 'tipo': 'a'}).status_code, 201)
        self.assertEqual(self.post(self.supervisor, ruta, {'usuario': self.a.username, 'tipo': 'b'}).status_code, 409)

    def _dos_conteos_finalizados(self, cantidad_a: str | None, cantidad_b: str | None) -> Asignacion:
        a = self.assign(self.a, 'a')
        b = self.assign(self.b, 'b')
        for turno, usuario, cantidad in ((a, self.a, cantidad_a), (b, self.b, cantidad_b)):
            if cantidad is not None:
                url = f'/api/v1/inventarios/asignaciones/{turno.public_id}/sincronizar/'
                evento = {'evento': str(uuid.uuid4()), 'producto': 'SKU1', 'cantidad': cantidad}
                self.assertEqual(self.post(usuario, url, {'eventos': [evento]}).status_code, 200)
        for turno, usuario in ((a, self.a), (b, self.b)):
            self.assertEqual(self.post(usuario, f'/api/v1/inventarios/asignaciones/{turno.public_id}/finalizar/',
                                       {}).status_code, 200)
        return a

    def test_validar_no_coincidente_lo_deja_coincidente(self) -> None:
        self._dos_conteos_finalizados('2', '3')
        detalle = f'/api/v1/inventarios/{self.inventario.public_id}/'
        client = Client()
        client.force_login(self.supervisor)
        fila = client.get(detalle).json()['resultados'][0]
        self.assertEqual(fila['estado'], 'diferencia')
        self.assertFalse(fila['validado'])
        validar = f'{detalle}validar/'
        base = {'ubicacion': fila['ubicacion'], 'producto': fila['producto']}
        self.assertEqual(Client().post(validar, json.dumps({**base, 'origen': 'a'}),
                                       content_type='application/json').status_code, 401)
        self.assertEqual(self.post(self.a, validar, {**base, 'origen': 'a'}).status_code, 403)
        self.assertEqual(self.post(self.supervisor, validar, {'ubicacion': 'invalid', 'producto': 'SKU1'}).status_code, 400)
        self.assertEqual(self.post(self.supervisor, validar,
                                   {'ubicacion': str(uuid.uuid4()), 'producto': 'SKU1'}).status_code, 404)
        self.assertEqual(self.post(self.supervisor, validar,
                                   {'ubicacion': fila['ubicacion'], 'producto': 'OTRO'}).status_code, 404)
        # En una diferencia el supervisor debe indicar qué conteo corresponde.
        self.assertEqual(self.post(self.supervisor, validar, base).status_code, 400)
        self.assertEqual(self.post(self.supervisor, validar, {**base, 'origen': 'unico'}).status_code, 400)
        cuerpo = {**base, 'origen': 'b'}
        respuesta = self.post(self.supervisor, validar, cuerpo)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['estado'], 'coincidente')
        self.assertTrue(respuesta.json()['resultado']['validado'])
        self.assertEqual(respuesta.json()['resultado']['origen_validado'], 'b')
        self.assertEqual(respuesta.json()['resultado']['cantidad_validada'], '3.000')
        validada = client.get(detalle).json()['resultados'][0]
        self.assertEqual(validada['estado'], 'coincidente')
        self.assertEqual(validada['estado_original'], 'diferencia')
        self.assertTrue(validada['validado'])
        self.assertEqual(validada['validado_por'], 'supervisor')
        self.assertEqual(validada['a'], '2.000')
        self.assertEqual(validada['b'], '3.000')
        self.assertEqual(validada['origen_validado'], 'b')
        self.assertEqual(validada['cantidad_validada'], '3.000')
        # Repetir la validación es idempotente y no duplica el registro.
        self.assertEqual(self.post(self.supervisor, validar, cuerpo).status_code, 200)
        self.assertEqual(ValidacionConteo.objects.count(), 1)

    def test_validar_con_cantidad_corregida(self) -> None:
        self._dos_conteos_finalizados('45', '46')
        detalle = f'/api/v1/inventarios/{self.inventario.public_id}/'
        client = Client()
        client.force_login(self.supervisor)
        fila = client.get(detalle).json()['resultados'][0]
        validar = f'{detalle}validar/'
        base = {'ubicacion': fila['ubicacion'], 'producto': fila['producto']}
        # El conteo original de los capturadores nunca se modifica.
        conteos_originales = list(Conteo.objects.order_by('pk').values_list('public_id', 'cantidad'))
        # La cantidad corregida se guarda y el resultado queda coincidente.
        respuesta = self.post(self.supervisor, validar, {**base, 'origen': 'b', 'cantidad': '47'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['resultado']['cantidad_corregida'], '47.000')
        self.assertEqual(respuesta.json()['resultado']['cantidad_validada'], '46.000')
        self.assertEqual(
            list(Conteo.objects.order_by('pk').values_list('public_id', 'cantidad')),
            conteos_originales,
        )
        validada = client.get(detalle).json()['resultados'][0]
        self.assertEqual(validada['estado'], 'coincidente')
        self.assertEqual(validada['cantidad_corregida'], '47.000')
        # El análisis sigue mostrando los conteos originales de cada lado.
        self.assertEqual(validada['a'], '45.000')
        self.assertEqual(validada['b'], '46.000')
        self.assertEqual(ValidacionConteo.objects.get().cantidad_corregida, Decimal('47'))
        # Revalidar es idempotente: conserva la corrección ya registrada.
        otro = self.post(self.supervisor, validar, {**base, 'origen': 'b'})
        self.assertEqual(otro.status_code, 200)
        self.assertEqual(otro.json()['resultado']['cantidad_corregida'], '47.000')
        self.assertEqual(ValidacionConteo.objects.count(), 1)
        # Cantidades inválidas se rechazan en la primera validación.
        self.assertEqual(self.post(self.supervisor, validar,
                                   {**base, 'origen': 'b', 'cantidad': '-2'}).status_code, 400)
        self.assertEqual(self.post(self.supervisor, validar,
                                   {**base, 'origen': 'b', 'cantidad': '1.5'}).status_code, 400)
        self.assertEqual(self.post(self.supervisor, validar,
                                   {**base, 'origen': 'b', 'cantidad': 'muchos'}).status_code, 400)

    def test_validar_cantidad_corregida_cero(self) -> None:
        """La cantidad real puede ser 0 (conteo erróneo o código equivocado)."""
        self._dos_conteos_finalizados('45', '46')
        detalle = f'/api/v1/inventarios/{self.inventario.public_id}/'
        client = Client()
        client.force_login(self.supervisor)
        fila = client.get(detalle).json()['resultados'][0]
        base = {'ubicacion': fila['ubicacion'], 'producto': fila['producto']}
        respuesta = self.post(self.supervisor, f'{detalle}validar/', {**base, 'origen': 'b', 'cantidad': '0'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['resultado']['cantidad_corregida'], '0.000')
        self.assertEqual(ValidacionConteo.objects.get().cantidad_corregida, Decimal('0'))

    def test_validar_cantidad_corregida_sin_correccion_no_registra(self) -> None:
        self._dos_conteos_finalizados('45', '46')
        detalle = f'/api/v1/inventarios/{self.inventario.public_id}/'
        client = Client()
        client.force_login(self.supervisor)
        fila = client.get(detalle).json()['resultados'][0]
        validar = f'{detalle}validar/'
        base = {'ubicacion': fila['ubicacion'], 'producto': fila['producto']}
        respuesta = self.post(self.supervisor, validar, {**base, 'origen': 'b'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIsNone(respuesta.json()['resultado']['cantidad_corregida'])
        self.assertIsNone(ValidacionConteo.objects.get().cantidad_corregida)
        # Una cantidad igual a la registrada tampoco cuenta como corrección.
        repetida = self.post(self.supervisor, validar, {**base, 'origen': 'b', 'cantidad': '46'})
        self.assertEqual(repetida.status_code, 200)
        self.assertIsNone(repetida.json()['resultado']['cantidad_corregida'])

    def test_validar_faltante_y_rechazos_pendiente_o_coincidente(self) -> None:
        self._dos_conteos_finalizados('4', None)
        detalle = f'/api/v1/inventarios/{self.inventario.public_id}/'
        client = Client()
        client.force_login(self.supervisor)
        fila = client.get(detalle).json()['resultados'][0]
        self.assertEqual(fila['estado'], 'faltante')
        self.assertIsNone(fila['b'])
        base = {'ubicacion': fila['ubicacion'], 'producto': fila['producto']}
        self.assertEqual(self.post(self.supervisor, f'{detalle}validar/', {**base, 'origen': 'b'}).status_code, 400)
        validado = self.post(self.supervisor, f'{detalle}validar/', base)
        self.assertEqual(validado.status_code, 200)
        fila_validada = client.get(detalle).json()['resultados'][0]
        self.assertEqual(fila_validada['estado'], 'coincidente')
        self.assertEqual(fila_validada['origen_validado'], 'a')
        self.assertEqual(fila_validada['cantidad_validada'], '4.000')
        # Pendiente: falta finalizar un turno.
        otro = Inventario.objects.create(bodega=self.bodega, nombre='Pendiente', creado_por=self.supervisor)
        a = Asignacion.objects.create(inventario=otro, ubicacion=self.ubicacion, usuario=self.a, tipo='a')
        b = Asignacion.objects.create(inventario=otro, ubicacion=self.ubicacion, usuario=self.b, tipo='b')
        for turno, usuario, cantidad in ((a, self.a, '1'), (b, self.b, '1')):
            self.post(usuario, f'/api/v1/inventarios/asignaciones/{turno.public_id}/sincronizar/',
                      {'eventos': [{'evento': str(uuid.uuid4()), 'producto': 'SKU1', 'cantidad': cantidad}]})
        ruta_otro = f'/api/v1/inventarios/{otro.public_id}/'
        pendiente = client.get(ruta_otro).json()['resultados'][0]
        self.assertEqual(pendiente['estado'], 'pendiente')
        rechazo = self.post(self.supervisor, f'{ruta_otro}validar/',
                            {'ubicacion': pendiente['ubicacion'], 'producto': 'SKU1'})
        self.assertEqual(rechazo.status_code, 409)
        for turno, usuario in ((a, self.a), (b, self.b)):
            self.post(usuario, f'/api/v1/inventarios/asignaciones/{turno.public_id}/finalizar/', {})
        coincidente = client.get(ruta_otro).json()['resultados'][0]
        self.assertEqual(coincidente['estado'], 'coincidente')
        self.assertEqual(self.post(self.supervisor, f'{ruta_otro}validar/',
                                   {'ubicacion': coincidente['ubicacion'], 'producto': 'SKU1'}).status_code, 409)
        # Inventario cerrado: no admite validaciones.
        self.assertEqual(self.post(self.supervisor, f'{ruta_otro}cerrar/', {}).status_code, 200)
        self.assertEqual(self.post(self.supervisor, f'{ruta_otro}validar/',
                                   {'ubicacion': coincidente['ubicacion'], 'producto': 'SKU1'}).status_code, 409)

    def test_validacion_queda_obsoleta_si_el_conteo_cambia(self) -> None:
        self._dos_conteos_finalizados('2', '3')
        detalle = f'/api/v1/inventarios/{self.inventario.public_id}/'
        client = Client()
        client.force_login(self.supervisor)
        fila = client.get(detalle).json()['resultados'][0]
        cuerpo = {'ubicacion': fila['ubicacion'], 'producto': 'SKU1', 'origen': 'a'}
        self.assertEqual(self.post(self.supervisor, f'{detalle}validar/', cuerpo).status_code, 200)
        b = Asignacion.objects.get(inventario=self.inventario, tipo='b')
        self.assertEqual(self.post(self.supervisor, f'/api/v1/inventarios/asignaciones/{b.public_id}/reabrir/',
                                   {}).status_code, 200)
        self.assertEqual(self.post(self.b, f'/api/v1/inventarios/asignaciones/{b.public_id}/sincronizar/',
                                   {'eventos': [{'evento': str(uuid.uuid4()), 'producto': 'SKU1',
                                                 'cantidad': '1'}]}).status_code, 200)
        self.assertEqual(self.post(self.b, f'/api/v1/inventarios/asignaciones/{b.public_id}/finalizar/',
                                   {}).status_code, 200)
        actualizada = client.get(detalle).json()['resultados'][0]
        self.assertEqual(actualizada['estado'], 'diferencia')
        self.assertFalse(actualizada['validado'])
        self.assertEqual(actualizada['b'], '4.000')
        self.assertEqual(self.post(self.supervisor, f'{detalle}validar/', cuerpo).status_code, 200)
        self.assertEqual(ValidacionConteo.objects.count(), 1)
        self.assertEqual(ValidacionConteo.objects.get().cantidad_b, Decimal('4'))
        self.assertEqual(ValidacionConteo.objects.get().cantidad_validada, Decimal('2'))

    def test_limpiar_validaciones_de_zona(self) -> None:
        self._dos_conteos_finalizados('2', '3')
        detalle = f'/api/v1/inventarios/{self.inventario.public_id}/'
        client = Client()
        client.force_login(self.supervisor)
        fila = client.get(detalle).json()['resultados'][0]
        base = {'ubicacion': fila['ubicacion'], 'producto': 'SKU1', 'origen': 'a'}
        self.assertEqual(self.post(self.supervisor, f'{detalle}validar/', base).status_code, 200)
        self.assertEqual(ValidacionConteo.objects.count(), 1)
        conteos_antes = list(Conteo.objects.order_by('pk').values_list('pk', 'cantidad'))
        # Solo supervisor.
        self.assertEqual(self.post(self.a, f'{detalle}validaciones/limpiar/', {'zona': self.zona.codigo}).status_code, 403)
        respuesta = self.post(self.supervisor, f'{detalle}validaciones/limpiar/', {'zona': self.zona.codigo})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['zona'], self.zona.codigo)
        self.assertEqual(respuesta.json()['eliminadas'], 1)
        self.assertEqual(ValidacionConteo.objects.count(), 0)
        # No toca Conteo.
        self.assertEqual(list(Conteo.objects.order_by('pk').values_list('pk', 'cantidad')), conteos_antes)
        # La fila vuelve a quedar pendiente de validar.
        actual = client.get(detalle).json()['resultados'][0]
        self.assertEqual(actual['estado'], 'diferencia')
        self.assertFalse(actual['validado'])

    def test_informe_pdf_por_zona_y_ubicacion(self) -> None:
        self._dos_conteos_finalizados('2', '3')
        detalle = f'/api/v1/inventarios/{self.inventario.public_id}/'
        client = Client()
        client.force_login(self.supervisor)
        fila = client.get(detalle).json()['resultados'][0]
        self.post(self.supervisor, f'{detalle}validar/',
                  {'ubicacion': fila['ubicacion'], 'producto': 'SKU1', 'origen': 'b'})
        url = f'{detalle}informe.pdf'
        self.assertEqual(Client().get(url).status_code, 401)
        sin_permiso = Client()
        sin_permiso.force_login(self.a)
        self.assertEqual(sin_permiso.get(url).status_code, 403)
        self.assertEqual(client.get(f'/api/v1/inventarios/{uuid.uuid4()}/informe.pdf').status_code, 404)
        respuesta = client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'application/pdf')
        self.assertIn('attachment', respuesta['Content-Disposition'])
        self.assertTrue(respuesta.content.startswith(b'%PDF'))
        self.assertGreater(len(respuesta.content), 1000)
        # Página vertical: la altura del MediaBox supera el ancho.
        caja = re.search(rb'/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)', respuesta.content)
        self.assertIsNotNone(caja)
        self.assertLess(float(caja.group(1)), float(caja.group(2)))

    def test_informe_pdf_incluye_faltantes_con_ambas_columnas(self) -> None:
        self._dos_conteos_finalizados('4', None)
        client = Client()
        client.force_login(self.supervisor)
        base = f'/api/v1/inventarios/{self.inventario.public_id}/informe.pdf'
        self.assertEqual(client.get(f'{base}?estado=otro').status_code, 400)
        respuesta = client.get(f'{base}?estado=faltante')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'application/pdf')
        self.assertIn('faltante', respuesta['Content-Disposition'])
        self.assertTrue(respuesta.content.startswith(b'%PDF'))
        distinta = client.get(f'{base}?estado=diferencia')
        self.assertEqual(distinta.status_code, 200)
        self.assertNotEqual(respuesta.content, distinta.content)

    def test_informe_filtra_por_zona(self) -> None:
        zona2 = Zona.objects.create(bodega=self.bodega, codigo='Z2', nombre='Norte')
        ubicacion2 = Ubicacion.objects.create(zona=zona2, codigo='U2')
        ahora = timezone.now()
        a = Asignacion.objects.create(inventario=self.inventario, usuario=self.a, tipo='a', finalizada_en=ahora)
        b = Asignacion.objects.create(inventario=self.inventario, usuario=self.b, tipo='b', finalizada_en=ahora)
        for turno, cantidad in ((a, '2'), (b, '3')):
            Conteo.objects.create(asignacion=turno, ubicacion=self.ubicacion, producto_codigo='SKU1',
                                  cantidad=cantidad)
            Conteo.objects.create(asignacion=turno, ubicacion=ubicacion2, producto_codigo='SKU1',
                                  cantidad='5')
        client = Client()
        client.force_login(self.supervisor)
        url = f'/api/v1/inventarios/{self.inventario.public_id}/informe.pdf'
        completa = client.get(url)
        self.assertEqual(completa.status_code, 200)
        filtrada = client.get(f'{url}?zona=Z2')
        self.assertEqual(filtrada.status_code, 200)
        self.assertEqual(filtrada['Content-Type'], 'application/pdf')
        self.assertIn('Z2', filtrada['Content-Disposition'])
        self.assertTrue(filtrada.content.startswith(b'%PDF'))
        self.assertNotEqual(filtrada.content, completa.content)
        self.assertEqual(client.get(f'{url}?zona=inexistente').status_code, 200)
        self.assertEqual(client.get(f'{url}?zona={"Z" * 31}').status_code, 400)
