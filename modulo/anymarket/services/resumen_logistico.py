"""Atenciones ecommerce emitidas en I-NET, de solo lectura."""

import re
from datetime import date, timedelta
from typing import Any

from django.conf import settings
from django.db import connections

from modulo.anymarket.models import ConfiguracionCanalInet, Pedido
from modulo.anymarket.services.canales import codigo_canal, nombre_canal
from modulo.informat.services.referencias_ventas import referencias_publicas


def clasificar_despacho(observacion: str | None, direccion_erp: str | None) -> str:
    """Conserva la regla de retiro del sistema anterior y la dirección de esta tienda."""
    if ((direccion_erp or '').strip().casefold() == 'retiro en tienda'
            or (observacion or '').strip().casefold() == 'retiro en tienda'
            or re.search(r'\bpedro\s+fontova[\s,#º°]*6350\b', observacion or '', flags=re.I)):
        return 'Retiro en tienda'
    return 'Normal'


def canales_por_condicion() -> dict[int, str]:
    """Solo condiciones explícitas, distintas de la general y de un único canal."""
    general = int(settings.INET_PEDIDO_CONDICION)
    candidatos: dict[int, set[str]] = {}
    for canal, codigo in ConfiguracionCanalInet.objects.filter(
        activa=True, condicion_venta__isnull=False,
    ).values_list('canal', 'condicion_venta'):
        if codigo != general:
            candidatos.setdefault(codigo, set()).add(nombre_canal(canal))
    return {codigo: next(iter(canales)) for codigo, canales in candidatos.items()
            if len(canales) == 1}


def documento_pdf_logistico(caja: int, tipo: int, atencion: int) -> tuple[str, str] | None:
    """Comprueba el ámbito ecommerce y el folio actual antes de servir un DTE."""
    with connections['sqlserver'].cursor() as cursor:
        cursor.execute("""
            SELECT a.AteNumFel, t.DOCCODSII
            FROM dbo.ATECLIEN AS a
            JOIN dbo.TIPDOC AS t ON t.DocCod = a.DocCod
            WHERE a.CajCod = %s AND a.DocCod = %s AND a.AteNumRea = %s
              AND a.AteOri = 0 AND a.AteRefKey LIKE %s
              AND a.AteNum > 0 AND a.AteNumFel > 0
              AND t.DOCCODSII BETWEEN 1 AND 999
        """, [caja, tipo, atencion, 'ANYMARKET-%'])
        fila = cursor.fetchone()
    return (str(int(fila[1])), str(int(fila[0]))) if fila else None


def consultar_resumen(desde: date, hasta: date, pagina: int, tamano: int = 20) -> dict[str, Any]:
    """Solo documentos de atenciones AnyMarket con número y folio SII confirmados."""
    limite = hasta + timedelta(days=1)
    with connections['sqlserver'].cursor() as cursor:
        cursor.execute("""
            SELECT COUNT_BIG(*)
            FROM dbo.ATECLIEN AS a
            JOIN dbo.TIPDOC AS t ON t.DocCod = a.DocCod
            WHERE a.AteOri = 0 AND a.AteFchAte >= %s AND a.AteFchAte < %s
              AND a.AteRefKey LIKE %s
              AND a.AteNum > 0 AND a.AteNumFel > 0
              AND t.DOCCODSII BETWEEN 1 AND 999
        """, [desde, limite, 'ANYMARKET-%'])
        total = int(cursor.fetchone()[0])
        cursor.execute("""
            SELECT a.AteFchAte, RTRIM(a.AteRefKey), RTRIM(a.AteOrdCom),
                   RTRIM(a.AteCvaNom), RTRIM(a.AteDirDes), RTRIM(a.AteComDes),
                    RTRIM(a.AteCiuDes), RTRIM(a.AteCvaTel), a.AteObsDos,
                   a.AteNum, a.AteNumFel, t.DOCCODSII, RTRIM(t.DocNom),
                   a.DocCod, a.AteNumRea, a.CajCod,
                    (SELECT COUNT(*) FROM dbo.ATECLI2 AS d
                     WHERE d.CajCod = a.CajCod AND d.DocCod = a.DocCod
                       AND d.AteNumRea = a.AteNumRea), a.AteCoVCod
            FROM dbo.ATECLIEN AS a
            JOIN dbo.TIPDOC AS t ON t.DocCod = a.DocCod
            WHERE a.AteOri = 0 AND a.AteFchAte >= %s AND a.AteFchAte < %s
              AND a.AteRefKey LIKE %s
              AND a.AteNum > 0 AND a.AteNumFel > 0
              AND t.DOCCODSII BETWEEN 1 AND 999
            ORDER BY a.AteFchAte DESC, a.AteNumRea DESC, a.CajCod DESC, a.DocCod DESC
            OFFSET %s ROWS FETCH NEXT %s ROWS ONLY
        """, [desde, limite, 'ANYMARKET-%', (pagina - 1) * tamano, tamano])
        filas = cursor.fetchall()

    ids: set[int] = set()
    for fila in filas:
        referencia = fila[1] or ''
        sufijo = referencia.removeprefix('ANYMARKET-')
        if referencia.startswith('ANYMARKET-') and sufijo.isdecimal():
            ids.add(int(sufijo))
    pedidos = {pedido.anymarket_id: pedido for pedido in Pedido.objects.filter(anymarket_id__in=ids)}
    condiciones = canales_por_condicion()
    claves = [(fila[15], fila[13], fila[14]) for fila in filas[:tamano]]
    referencias = referencias_publicas(claves)
    resultados: list[dict[str, Any]] = []
    for (fecha, referencia, oc, cliente, direccion, _comuna, _ciudad, telefono, observacion_dos,
         numero, folio, tipo_sii, documento, tipo, atencion, _caja, items, condicion) in filas[:tamano]:
        sufijo = (referencia or '').removeprefix('ANYMARKET-')
        pedido = pedidos.get(int(sufijo)) if sufijo.isdecimal() else None
        canal = ''
        if pedido and referencia == f'ANYMARKET-{pedido.anymarket_id}':
            canal = nombre_canal(codigo_canal(pedido.datos))
        if not canal:
            canal = condiciones.get(condicion, '')
        # En las OC Shopify, estos prefijos los escribe nuestra integración.
        # P_ no es inequívoco: también es el prefijo por defecto de otras tiendas.
        if not canal and (oc or '').startswith(('Y_', 'W_')):
            canal = {'Y_': 'YAKU', 'W_': 'WENS'}[(oc or '')[:2]]
        url_pdf = f'/api/v1/ecommerce/resumen-logistico/{referencias[(_caja, tipo, atencion)]}/pdf/'
        resultados.append({
            'fecha': fecha.date().isoformat() if fecha else None,
            'canal': canal or 'Sin canal identificado',
            'cliente': (cliente or '').strip(),
            'oc': (oc or '').strip(),
            'documento': (documento or '').strip(),
            'folio_sii': int(folio),
            'atencion': atencion,
            'tipo_sii': int(tipo_sii),
            'despacho': clasificar_despacho(observacion_dos, direccion),
            'direccion': observacion_dos if observacion_dos is not None else (direccion or ''),
            'telefono': (telefono or '').strip(),
            'items': items,
            'pdf_url': url_pdf,
            # La atención es el número comercial; la clave compuesta sigue oculta.
        })
    paginas = max(1, (total + tamano - 1) // tamano)
    return {'resultados': resultados, 'pagina': pagina, 'paginas': paginas,
            'total': total, 'hay_mas': pagina < paginas}
