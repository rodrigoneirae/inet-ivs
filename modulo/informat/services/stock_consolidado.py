from collections.abc import Iterable
from decimal import Decimal
from typing import TypedDict

from django.conf import settings
from django.db import DatabaseError, connections


class StockConsolidadoNoDisponible(Exception):
    """No se pudo consultar el stock consolidado en I-NET."""


class BodegaConsolidada(TypedDict):
    codigo: str
    nombre: str


class ProductoConsolidado(TypedDict):
    producto: str
    descripcion: str
    bodega: str
    bodega_nombre: str
    stock_sistema: int | float
    stock_virtual: int | float
    stock_disponible: int | float


class ConsolidadoStock(TypedDict):
    periodo: dict[str, int] | None
    bodegas: list[BodegaConsolidada]
    productos: list[ProductoConsolidado]


# El stock por sistema es la existencia actual del último período cerrado en
# EstExi1 (EboStoAct). Las atenciones aún no emitidas (AteEst = 0) todavía no
# generan movimientos en INVMOV, por lo que su cantidad pendiente es stock
# virtual que se descuenta para obtener el disponible real de cada producto
# en cada bodega.
_PERIODO_SQL = """
SELECT TOP (1) EstAno, EstMes
FROM dbo.EstExi1
ORDER BY EstAno DESC, EstMes DESC;
"""

_BODEGAS_SQL = """
SELECT BodCod, LTRIM(RTRIM(ISNULL(BodNom, ''))) AS BodegaNombre
FROM dbo.BODEGAS
ORDER BY BodCod;
"""

_CONSOLIDADO_SQL = """
;WITH UltimoPeriodo AS (
    SELECT TOP (1) EstAno, EstMes
    FROM dbo.EstExi1
    ORDER BY EstAno DESC, EstMes DESC
),
StockSistema AS (
    SELECT e.BodCod,
           e.PrdCod,
           SUM(ISNULL(e.EboStoAct, 0)) AS stock_sistema
    FROM dbo.EstExi1 AS e
    INNER JOIN UltimoPeriodo AS p
        ON e.EstAno = p.EstAno AND e.EstMes = p.EstMes
    GROUP BY e.BodCod, e.PrdCod
),
StockVirtual AS (
    SELECT a.AteBodCod AS BodCod,
           d.BarCod AS PrdCod,
           SUM(CASE
                 WHEN (ISNULL(d.AteCanVen, 0) - ISNULL(d.AteCanDes, 0)
                       - ISNULL(d.AteCanNCr, 0) - ISNULL(d.ATECANFOR, 0)) > 0
                 THEN (ISNULL(d.AteCanVen, 0) - ISNULL(d.AteCanDes, 0)
                       - ISNULL(d.AteCanNCr, 0) - ISNULL(d.ATECANFOR, 0))
                 ELSE 0
               END) AS stock_virtual
    FROM dbo.ATECLIEN AS a
    INNER JOIN dbo.ATECLI2 AS d
        ON d.CajCod = a.CajCod
       AND d.DocCod = a.DocCod
       AND d.AteNumRea = a.AteNumRea
    WHERE a.AteEst = 0
      AND a.AteBodCod IS NOT NULL
      AND d.BarCod IS NOT NULL
      AND LTRIM(RTRIM(d.BarCod)) <> ''
    GROUP BY a.AteBodCod, d.BarCod
),
Claves AS (
    SELECT BodCod, PrdCod FROM StockSistema
    UNION
    SELECT BodCod, PrdCod FROM StockVirtual
)
SELECT RTRIM(c.PrdCod) AS Producto,
       LTRIM(RTRIM(ISNULL(p.PrdDesTra, ''))) AS Descripcion,
       c.BodCod AS Bodega,
       LTRIM(RTRIM(ISNULL(b.BodNom, ''))) AS BodegaNombre,
       ISNULL(s.stock_sistema, 0) AS StockSistema,
       ISNULL(v.stock_virtual, 0) AS StockVirtual
FROM Claves AS c
LEFT JOIN StockSistema AS s
    ON s.BodCod = c.BodCod AND s.PrdCod = c.PrdCod
LEFT JOIN StockVirtual AS v
    ON v.BodCod = c.BodCod AND v.PrdCod = c.PrdCod
LEFT JOIN dbo.PRODUCTO AS p
    ON p.PrdCod = c.PrdCod
LEFT JOIN dbo.BODEGAS AS b
    ON b.BodCod = c.BodCod
"""


def _numero(valor: object) -> int | float:
    if isinstance(valor, Decimal):
        if not valor.is_finite():
            return 0
        return int(valor) if valor == valor.to_integral_value() else float(valor)
    if isinstance(valor, bool) or valor is None:
        return 0
    if isinstance(valor, int):
        return valor
    if isinstance(valor, float):
        return int(valor) if valor.is_integer() else valor
    return 0


def _escapar_like(valor: str) -> str:
    return (
        valor.replace('!', '!!')
        .replace('%', '!%')
        .replace('_', '!_')
        .replace('[', '![')
    )


def _codigos_bodega(bodegas: str | Iterable[str] | None) -> list[int]:
    if not bodegas:
        return []
    valores = [bodegas] if isinstance(bodegas, str) else list(bodegas)
    return list(dict.fromkeys(int(str(valor).strip()) for valor in valores if str(valor).strip()))


def _codigos_item(items: str | Iterable[str] | None) -> list[str]:
    if not items:
        return []
    valores = [items] if isinstance(items, str) else list(items)
    codigos: list[str] = []
    for valor in valores:
        codigos.extend(parte.strip() for parte in str(valor).split(',') if parte.strip())
    return list(dict.fromkeys(codigos))


def _consulta_filtrada(
    producto: str,
    bodegas: list[int],
    items: list[str],
) -> tuple[str, list[object]]:
    condiciones: list[str] = []
    parametros: list[object] = []
    if producto:
        patron = f'%{_escapar_like(producto)}%'
        condiciones.append(
            "(RTRIM(c.PrdCod) LIKE %s ESCAPE '!' OR p.PrdDesTra LIKE %s ESCAPE '!')"
        )
        parametros.extend([patron, patron])
    if items:
        marcadores = ', '.join(['%s'] * len(items))
        condiciones.append(f'RTRIM(c.PrdCod) IN ({marcadores})')
        parametros.extend(items)
    if bodegas:
        marcadores = ', '.join(['%s'] * len(bodegas))
        condiciones.append(f'c.BodCod IN ({marcadores})')
        parametros.extend(bodegas)
    consulta = _CONSOLIDADO_SQL.rstrip().rstrip(';')
    if condiciones:
        consulta += ' WHERE ' + ' AND '.join(condiciones)
    consulta += ' ORDER BY c.PrdCod, c.BodCod'
    return consulta, parametros


def consultar_consolidado(
    producto: str = '',
    bodegas: str | Iterable[str] | None = (),
    items: str | Iterable[str] | None = (),
) -> ConsolidadoStock:
    """Resume el stock de todos los productos por bodega, en modo solo lectura."""
    if 'sqlserver' not in settings.DATABASES:
        raise StockConsolidadoNoDisponible
    consulta, parametros = _consulta_filtrada(
        producto.strip(),
        _codigos_bodega(bodegas),
        _codigos_item(items),
    )
    try:
        with connections['sqlserver'].cursor() as cursor:
            cursor.execute(_PERIODO_SQL)
            periodo_fila = cursor.fetchone()
            cursor.execute(_BODEGAS_SQL)
            bodegas_filas = cursor.fetchall()
            cursor.execute(consulta, parametros)
            filas = cursor.fetchall()
    except DatabaseError as exc:
        raise StockConsolidadoNoDisponible from exc

    periodo: dict[str, int] | None = None
    if periodo_fila is not None and periodo_fila[0] is not None and periodo_fila[1] is not None:
        periodo = {'anio': int(periodo_fila[0]), 'mes': int(periodo_fila[1])}

    bodegas: list[BodegaConsolidada] = [
        {'codigo': str(codigo), 'nombre': str(nombre or '').strip()}
        for codigo, nombre in bodegas_filas
    ]
    productos: list[ProductoConsolidado] = []
    for producto_fila, descripcion, bodega_fila, bodega_nombre, stock_sistema, stock_virtual in filas:
        sistema = _numero(stock_sistema)
        virtual = _numero(stock_virtual)
        productos.append({
            'producto': str(producto_fila or '').strip(),
            'descripcion': str(descripcion or '').strip(),
            'bodega': str(bodega_fila),
            'bodega_nombre': str(bodega_nombre or '').strip(),
            'stock_sistema': sistema,
            'stock_virtual': virtual,
            'stock_disponible': _numero(Decimal(str(sistema)) - Decimal(str(virtual))),
        })
    return {'periodo': periodo, 'bodegas': bodegas, 'productos': productos}
