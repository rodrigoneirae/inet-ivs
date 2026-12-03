"""Importación limitada desde el contrato PostgreSQL histórico."""

import os
from argparse import ArgumentParser
from typing import Any

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction

from modulo.pedidos_inet.models import DetPedidoApi, EncPedidoApi
from modulo.pedidos_inet.services.importacion_pruebas import (
    CAMPOS_ENCABEZADO_COMPLETOS, campos_disponibles, preparar_copia, uuid_importacion,
)


class Command(BaseCommand):
    help = 'Importa una muestra anonimizada y retenida de apps_satventas (simula por defecto).'

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument('--limite', type=int, default=10)
        parser.add_argument('--documento', type=int, help='Filtrar el código de documento en el origen.')
        parser.add_argument('--datos-completos', action='store_true',
                            help='Conservar datos comerciales e identidad; actualizar copias retenidas existentes.')
        parser.add_argument('--aplicar', action='store_true')
        parser.add_argument('--confirmar-desarrollo', action='store_true')

    def handle(self, *args: Any, **options: Any) -> None:
        limite: int = options['limite']
        if not 1 <= limite <= 100:
            raise CommandError('El límite debe estar entre 1 y 100.')
        documento: int | None = options['documento']
        if documento is not None and not 1 <= documento <= 999:
            raise CommandError('El código de documento debe estar entre 1 y 999.')
        if not settings.DEBUG:
            raise CommandError('La importación de pruebas solo está disponible en desarrollo.')
        if options['aplicar'] and not options['confirmar_desarrollo']:
            raise CommandError('Confirma la base de destino con --confirmar-desarrollo.')
        variables = ('APPDB', 'APPUSER', 'APPPASSWORD', 'APPHOST', 'APPPORT')
        faltantes = [nombre for nombre in variables if not os.environ.get(nombre)]
        if faltantes:
            raise CommandError('Faltan variables de origen: ' + ', '.join(faltantes))
        origen = '|'.join(os.environ[nombre] for nombre in ('APPHOST', 'APPPORT', 'APPDB'))
        try:
            with psycopg.connect(
                dbname=os.environ['APPDB'], user=os.environ['APPUSER'],
                password=os.environ['APPPASSWORD'], host=os.environ['APPHOST'],
                port=os.environ['APPPORT'], connect_timeout=5, row_factory=dict_row,
            ) as conexion:
                with conexion.cursor() as cursor:
                    cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                    # Compatible con PgBouncer: no enviar opciones de sesión
                    # como parámetros de inicio de conexión.
                    cursor.execute("SET LOCAL statement_timeout = '15s'")
                    copias = self._leer_muestra(
                        cursor, limite, origen, documento=documento,
                        completos=options['datos_completos'],
                    )
            creados = 0
            actualizados = 0
            if options['aplicar']:
                with transaction.atomic():
                    for pedido, lineas in copias:
                        existente = EncPedidoApi.objects.select_for_update().filter(uuid=pedido.uuid).first()
                        if existente is not None and not options['datos_completos']:
                            continue
                        if existente is not None:
                            if (existente.estado_envio != 'R' or existente.solicitud_cifrada
                                    or existente.respuesta_cifrada or existente.api_documento_numero
                                    or existente.api_documento_atencion):
                                raise CommandError('Una copia ya fue procesada o publicada. Se canceló el lote sin cambios.')
                            for campo in CAMPOS_ENCABEZADO_COMPLETOS:
                                setattr(existente, campo, getattr(pedido, campo))
                            existente.save(update_fields=[*sorted(CAMPOS_ENCABEZADO_COMPLETOS), 'updated_at'])
                            existente.detalles.all().delete()
                            pedido = existente
                            actualizados += 1
                        else:
                            pedido.save(force_insert=True)
                            creados += 1
                        for linea in lineas:
                            linea.enc_pedido = pedido
                        DetPedidoApi.objects.bulk_create(lineas)
            accion = 'Importación finalizada' if options['aplicar'] else 'Simulación sin escrituras'
            pedidos = sum(p.documento_origen == 2 for p, _ in copias)
            atenciones = sum(p.documento_origen == 0 for p, _ in copias)
            self.stdout.write(
                f'{accion}: {len(copias)} documentos seleccionados '
                f'({pedidos} pedidos, {atenciones} atenciones), '
                f'{sum(len(lineas) for _, lineas in copias)} detalles. Estado R; sin envío. '
                f'Creados: {creados}; actualizados: {actualizados}.'
            )
        except (psycopg.Error, DatabaseError):
            # No imprimir excepciones de BD: pueden incluir credenciales o datos.
            raise CommandError('No se pudo completar la importación; revisa conexión y esquema. No se guardaron cambios parciales.') from None

    def _leer_muestra(
        self, cursor: Any, limite: int, origen: str, *, documento: int | None = None,
        completos: bool = False,
    ) -> list[tuple[EncPedidoApi, list[DetPedidoApi]]]:
        columnas: dict[str, list[str]] = {}
        for modelo in (EncPedidoApi, DetPedidoApi):
            tabla = modelo._meta.db_table
            cursor.execute(sql.SQL('SELECT * FROM {} LIMIT 0').format(sql.Identifier(tabla)))
            disponibles = {columna.name for columna in cursor.description}
            requeridos = {'id', 'documento_origen', 'documento_a_generar'} if modelo is EncPedidoApi else {
                'enc_pedido_id', 'nro_linea', 'producto_ventas', 'cantidad', 'precio_neto', 'total_linea',
            }
            if not requeridos <= disponibles:
                raise CommandError('Las tablas de origen no cumplen el contrato esperado.')
            columnas[tabla] = campos_disponibles(modelo, disponibles, completos=completos)
        seleccion = sql.SQL(', ').join(sql.Identifier(c) for c in ['id', *columnas['inet_encpedidoapi']])
        detalle = sql.SQL(', ').join(sql.Identifier(c) for c in columnas['inet_detpedidoapi'])
        copias: list[tuple[EncPedidoApi, list[DetPedidoApi]]] = []
        vistos: set[int] = set()
        # Alternar tipos da hasta cinco de cada uno para la muestra habitual.
        # El recorrido se limita para no escanear todo el historial.
        candidatos: dict[int, list[dict[str, Any]]] = {}
        filtro = sql.SQL(' AND documento_a_generar = %s') if documento is not None else sql.SQL('')
        for tipo in (0, 2):
            parametros = (tipo, documento, limite * 10) if documento is not None else (tipo, limite * 10)
            cursor.execute(sql.SQL(
                'SELECT {} FROM inet_encpedidoapi WHERE documento_origen = %s{} '
                'ORDER BY id DESC LIMIT %s'
            ).format(seleccion, filtro), parametros)
            candidatos[tipo] = cursor.fetchall()
        for indice in range(limite * 10):
            for tipo in (0, 2):
                if indice >= len(candidatos[tipo]) or len(copias) >= limite:
                    continue
                encabezado = candidatos[tipo][indice]
                identificador = encabezado['id']
                if identificador in vistos:
                    continue
                vistos.add(identificador)
                uuid = uuid_importacion(origen, identificador)
                if not completos and EncPedidoApi.objects.filter(uuid=uuid).exists():
                    continue
                cursor.execute(sql.SQL(
                    'SELECT {} FROM inet_detpedidoapi WHERE enc_pedido_id = %s '
                    'ORDER BY nro_linea LIMIT 1001'
                ).format(detalle), (identificador,))
                lineas = cursor.fetchall()
                numeros = [fila['nro_linea'] for fila in lineas]
                if not lineas or len(lineas) > 1000 or len(set(numeros)) != len(numeros):
                    continue
                copias.append(preparar_copia(encabezado, lineas, uuid=uuid, completos=completos))
        return copias
