"""Listado de pedidos creados en I-NET (sin modificar el ERP)."""

from datetime import date, timedelta
from typing import Any

from django.db import connections


ESTADOS = {0: 'Activo', 1: 'Retenido', 2: 'Pendiente', 3: 'Cumplido', 9: 'Ingresado'}


def consultar_documentos_venta() -> list[dict[str, int | str]]:
    """Tipos de documento del maestro ERP para el selector de la tabla."""
    with connections['sqlserver'].cursor() as cursor:
        cursor.execute("""
            SELECT DocCod, DocNom FROM dbo.TIPDOC
            WHERE DocCod > 0 ORDER BY DocNom, DocCod
        """)
        return [{'codigo': codigo, 'nombre': (nombre or '').strip() or f'Documento {codigo}'}
                for codigo, nombre in cursor.fetchall()]


def consultar_ventas(desde: date, hasta: date, busqueda: str, pagina: int, tamano: int,
                     documento: int | None = None) -> dict[str, Any]:
    # Las atenciones de origen 0 no informan AteFchCPe; su fecha es AteFchAte.
    fecha_venta = 'CASE WHEN a.AteOri = 0 THEN a.AteFchAte ELSE a.AteFchCPe END'
    filtros = ['a.AteOri IN (0, 2)', f'{fecha_venta} >= %s', f'{fecha_venta} < %s']
    parametros: list[Any] = [desde, hasta + timedelta(days=1)]
    if busqueda:
        patron = f'%{busqueda.replace("[", "[[]").replace("%", "[%]").replace("_", "[_]")}%'
        filtros.append("""(a.AteOrdCom LIKE %s OR a.AteCvaNom LIKE %s
            OR a.AteGlo LIKE %s OR CONVERT(varchar(20), a.AteNumRea) LIKE %s)""")
        parametros.extend([patron] * 4)
    if documento is not None:
        filtros.append('a.DocCod = %s')
        parametros.append(documento)
    where = ' AND '.join(filtros)
    # Se pagina en SQL Server antes de resolver nombres; no se lee toda ATECLIEN.
    with connections['sqlserver'].cursor() as cursor:
        cursor.execute(f"""
            SELECT a.AteNum, a.AteNumFel, a.AteOrdCom, a.DocCod, t.DocNom, t.DOCCODSII, a.AteEstPed,
                    {fecha_venta}, a.AteGlo, a.CliCod, a.CliSec,
                   a.AteCvaNom, v.AnaNom, a.AteNumRea, a.CajCod
            FROM dbo.ATECLIEN AS a
            LEFT JOIN dbo.TIPDOC AS t ON t.DocCod = a.DocCod
            LEFT JOIN dbo.ANACTA AS v
              ON v.AnaTip = a.VenTip AND v.AnaCod = a.VenCod AND v.AnaSec = a.VenSec
            WHERE {where}
             ORDER BY {fecha_venta} DESC, a.AteNumRea DESC, a.CajCod DESC, a.DocCod DESC
            OFFSET %s ROWS FETCH NEXT %s ROWS ONLY
        """, [*parametros, (pagina - 1) * tamano, tamano + 1])
        filas = cursor.fetchall()
    ventas = [{
        'oc': (oc or '').strip(),
        'tipo': tipo,
        'documento': (documento or '').strip(),
        'estado': ESTADOS.get(estado, str(estado) if estado is not None else 'Sin estado'),
        'tipo_sii': tipo_sii,
        'folio_sii': int(folio) if folio is not None and folio > 0 and tipo_sii else None,
        'fecha': fecha.date().isoformat() if fecha else None,
        'ingreso': (ingreso or '').strip(),
        'cliente_codigo': str(cliente_codigo) if cliente_codigo is not None else '',
        'sucursal': sucursal,
        'cliente': (cliente or '').strip(),
        'vendedor': (vendedor or '').strip(),
        'pedido': numero if numero is not None and numero > 0 else None,
        'atencion': atencion,
        '_caja': caja,
    } for numero, folio, oc, tipo, documento, tipo_sii, estado, fecha, ingreso,
         cliente_codigo, sucursal, cliente, vendedor, atencion, caja in filas[:tamano]]
    return {'ventas': ventas, 'pagina': pagina, 'tamano': tamano, 'hay_mas': len(filas) > tamano}
