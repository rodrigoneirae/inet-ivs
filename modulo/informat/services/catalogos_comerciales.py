from typing import TypedDict

from django.db import connections


class OpcionComercial(TypedDict):
    codigo: int
    nombre: str


class BodegaComercial(OpcionComercial):
    sucursal: int | None


def sucursal_para_bodega(bodega: int, lista: int) -> int:
    """Valida los maestros al guardar; nunca modifica el ERP."""
    with connections['sqlserver'].cursor() as cursor:
        cursor.execute('SELECT BodSucCod FROM dbo.BODEGAS WHERE BodCod = %s', [bodega])
        fila = cursor.fetchone()
        if fila is None or fila[0] is None:
            raise ValueError('La bodega no existe o no tiene una sucursal asignada en I-NET.')
        sucursal = int(fila[0])
        if not 0 <= sucursal <= 99:
            raise ValueError('La sucursal de la bodega está fuera del rango permitido.')
        cursor.execute('SELECT SucCod FROM dbo.LISTPREC WHERE LisCod = %s', [lista])
        fila = cursor.fetchone()
        if fila is None:
            raise ValueError('La lista de precios no existe en I-NET.')
        if fila[0] not in (None, 0, sucursal):
            raise ValueError('La lista de precios pertenece a otra sucursal. Selecciona una lista compatible con la bodega.')
    return sucursal


def consultar_catalogos_comerciales() -> dict[str, list[OpcionComercial] | list[BodegaComercial]]:
    """Maestros de I-NET; RDCodigo usa TIPCANCE y CondicionVenta usa CONDVENT."""
    with connections['sqlserver'].cursor() as cursor:
        cursor.execute("""
            SELECT LisCod, LisNom FROM dbo.LISTPREC
            WHERE LisCod BETWEEN 1 AND 9999 ORDER BY LisCod
        """)
        listas: list[OpcionComercial] = [
            {'codigo': codigo, 'nombre': (nombre or '').strip()}
            for codigo, nombre in cursor.fetchall()
        ]
        cursor.execute("""
            SELECT TCcCod, TCcNom FROM dbo.TIPCANCE
            WHERE TCcCod BETWEEN 0 AND 9999 AND COALESCE(TccInacti, 0) = 0
            ORDER BY TCcCod
        """)
        pagos: list[OpcionComercial] = [
            {'codigo': codigo, 'nombre': (nombre or '').strip()}
            for codigo, nombre in cursor.fetchall()
        ]
        cursor.execute("""
            SELECT CoVCod, CoVNom FROM dbo.CONDVENT
            WHERE CoVCod BETWEEN 0 AND 9999 ORDER BY CoVCod
        """)
        condiciones: list[OpcionComercial] = [
            {'codigo': codigo, 'nombre': (nombre or '').strip()}
            for codigo, nombre in cursor.fetchall()
        ]
        # La integración emite VendedorSec=0; no ofrecer otras secuencias.
        cursor.execute("""
            SELECT v.VenCod, a.AnaNom
            FROM dbo.VENDORES AS v
            LEFT JOIN dbo.ANACTA AS a
              ON a.AnaTip = v.VenTip AND a.AnaCod = v.VenCod AND a.AnaSec = v.VenSec
            WHERE v.VenTip = 1 AND v.VenSec = 0 AND v.VenEst = 'A'
              AND v.VenCod BETWEEN 0 AND 999999999999
            ORDER BY v.VenCod
        """)
        vendedores: list[OpcionComercial] = [
            {'codigo': int(codigo), 'nombre': (nombre or '').strip()}
            for codigo, nombre in cursor.fetchall()
        ]
        # La integración actual calcula IVA: no ofrecer documentos exentos.
        cursor.execute("""
            SELECT DocCod, DocNom, DOCCODSII FROM dbo.TIPDOC
            WHERE DocCod BETWEEN 1 AND 999 AND DocEst = 1 AND DOCCODSII IN (33, 39)
            ORDER BY DocCod
        """)
        boletas: list[OpcionComercial] = []
        facturas: list[OpcionComercial] = []
        for codigo, nombre, sii in cursor.fetchall():
            destino = boletas if sii == 39 else facturas
            destino.append({'codigo': codigo, 'nombre': (nombre or '').strip()})
        cursor.execute("""
            SELECT BodCod, BodNom, BodSucCod FROM dbo.BODEGAS
            WHERE BodCod BETWEEN 1 AND 99999 ORDER BY BodCod
        """)
        bodegas: list[BodegaComercial] = [
            {'codigo': codigo, 'nombre': (nombre or '').strip(), 'sucursal': sucursal}
            for codigo, nombre, sucursal in cursor.fetchall()
        ]
    return {'listas_precio': listas, 'formas_pago': pagos, 'condiciones_venta': condiciones, 'vendedores': vendedores,
            'documentos_boleta': boletas, 'documentos_factura': facturas, 'bodegas': bodegas}
