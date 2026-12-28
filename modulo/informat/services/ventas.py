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
    filtros: list[str] = []
    parametros_filtro: list[Any] = []
    if busqueda:
        numero_buscado = int(busqueda) if busqueda.isdecimal() else None
        if numero_buscado is not None and numero_buscado <= 2_147_483_647:
            filtros.append('(a.AteNumRea = %s OR a.AteNum = %s OR a.AteRefNum = %s'
                           ' OR a.AteOrdCom = %s)')
            parametros_filtro.extend([numero_buscado] * 3 + [busqueda])
        else:
            patron = f'%{busqueda.replace("[", "[[]").replace("%", "[%]").replace("_", "[_]")}%'
            filtros.append('(a.AteOrdCom LIKE %s OR a.AteCvaNom LIKE %s OR a.AteGlo LIKE %s)')
            parametros_filtro.extend([patron] * 3)
    if documento is not None:
        filtros.append('a.DocCod = %s')
        parametros_filtro.append(documento)
    filtros_extra = ''.join(f' AND {filtro}' for filtro in filtros)
    candidatos = pagina * tamano + 1
    limite = hasta + timedelta(days=1)
    # Ordenar cada origen por su fecha indexada antes de mezclarlos evita ordenar
    # toda ATECLIEN por un CASE; cada rama aporta solo los candidatos necesarios.
    with connections['sqlserver'].cursor() as cursor:
        cursor.execute(f"""
            WITH origen_cero AS (
                SELECT TOP (%s) a.CajCod, a.DocCod, a.AteNumRea, a.AteFchAte AS fecha
                FROM dbo.ATECLIEN AS a
                WHERE a.AteOri = 0 AND a.AteFchAte >= %s AND a.AteFchAte < %s{filtros_extra}
                ORDER BY a.AteFchAte DESC, a.AteNumRea DESC, a.CajCod DESC, a.DocCod DESC
            ), origen_dos AS (
                SELECT TOP (%s) a.CajCod, a.DocCod, a.AteNumRea, a.AteFchCPe AS fecha
                FROM dbo.ATECLIEN AS a
                WHERE a.AteOri = 2 AND a.AteFchCPe >= %s AND a.AteFchCPe < %s{filtros_extra}
                ORDER BY a.AteFchCPe DESC, a.AteNumRea DESC, a.CajCod DESC, a.DocCod DESC
            ), candidatos AS (
                SELECT * FROM origen_cero UNION ALL SELECT * FROM origen_dos
            )
            SELECT a.AteNum, a.AteNumFel, a.AteOrdCom, a.DocCod, t.DocNom, t.DOCCODSII, a.AteEstPed,
                   c.fecha, a.AteGlo, a.CliCod, a.CliSec,
                   a.AteCvaNom, v.AnaNom, a.AteNumRea, a.CajCod,
                   a.AteRefNum, a.AteRefDoc, a.AteOri
            FROM candidatos AS c
            JOIN dbo.ATECLIEN AS a
              ON a.CajCod = c.CajCod AND a.DocCod = c.DocCod AND a.AteNumRea = c.AteNumRea
            LEFT JOIN dbo.TIPDOC AS t ON t.DocCod = a.DocCod
            LEFT JOIN dbo.ANACTA AS v
              ON v.AnaTip = a.VenTip AND v.AnaCod = a.VenCod AND v.AnaSec = a.VenSec
            ORDER BY c.fecha DESC, a.AteNumRea DESC, a.CajCod DESC, a.DocCod DESC
            OFFSET %s ROWS FETCH NEXT %s ROWS ONLY
        """, [candidatos, desde, limite, *parametros_filtro,
              candidatos, desde, limite, *parametros_filtro,
              (pagina - 1) * tamano, tamano + 1])
        filas = cursor.fetchall()
    ventas = [{
        'oc': (oc or '').strip(),
        'tipo': tipo,
        'documento': (documento or '').strip(),
        'estado': ESTADOS.get(estado, str(estado) if estado is not None else 'Sin estado'),
        'tipo_sii': tipo_sii,
        # AteNumFel puede estar reservado aunque el ERP aún muestre N.º Docto. 0.
        'folio_sii': int(folio) if numero is not None and numero > 0
        and folio is not None and folio > 0 and tipo_sii else None,
        'documento_referencia': referencia if referencia is not None and referencia > 0 else None,
        'tipo_referencia': tipo_referencia if referencia is not None and referencia > 0 else None,
        'fecha': fecha.date().isoformat() if fecha else None,
        'ingreso': (ingreso or '').strip(),
        'cliente_codigo': str(cliente_codigo) if cliente_codigo is not None else '',
        'sucursal': sucursal,
        'cliente': (cliente or '').strip(),
        'vendedor': (vendedor or '').strip(),
        'pedido': numero if origen == 2 and numero is not None and numero > 0 else None,
        'numero_documento': numero if origen == 0 and numero is not None and numero > 0 else None,
        'atencion': atencion if origen == 0 else None,
        '_caja': caja,
    } for numero, folio, oc, tipo, documento, tipo_sii, estado, fecha, ingreso,
         cliente_codigo, sucursal, cliente, vendedor, atencion, caja,
         referencia, tipo_referencia, origen in filas[:tamano]]
    return {'ventas': ventas, 'pagina': pagina, 'tamano': tamano, 'hay_mas': len(filas) > tamano}
