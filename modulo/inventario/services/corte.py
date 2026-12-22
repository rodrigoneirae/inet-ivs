"""Foto inmutable del stock del sistema de I-NET por bodega y producto."""

from decimal import Decimal

from django.conf import settings
from django.db import DatabaseError, connections, transaction
from django.utils import timezone

from modulo.inventario.models import CorteInventario, Inventario, LineaCorte
from modulo.inventario.services.analisis import analizar


class CorteNoDisponible(Exception):
    """No se pudo obtener el stock de I-NET."""


def totales_contados(inventario: Inventario) -> dict[str, Decimal]:
    """Suma cantidades finales coincidentes por producto en todas las ubicaciones."""
    totales: dict[str, Decimal] = {}
    for fila in analizar(inventario):
        if fila['estado'] != 'coincidente':
            continue
        if fila['validado']:
            cantidad = fila['cantidad_corregida'] if fila['cantidad_corregida'] is not None else fila['cantidad_validada']
        else:
            cantidad = fila['unico'] if fila['unico'] is not None else fila['a']
        if cantidad is None:
            continue
        producto = str(fila['producto'])
        totales[producto] = totales.get(producto, Decimal('0')) + Decimal(str(cantidad))
    return totales


def valorar_linea(fila: dict[str, object], conteo: Decimal) -> dict[str, object]:
    """Calcula diferencias con Decimal; un costo ausente no equivale a cero."""
    stock = Decimal(str(fila['stock']))
    costo_original = fila['precio_costo']
    diferencia = conteo - stock
    costo = Decimal(str(costo_original)) if costo_original is not None else None
    return {
        **fila,
        'conteo': f'{conteo:.3f}',
        'diferencia': f'{diferencia:.3f}',
        'costo_corte': f'{costo * stock:.7f}' if costo is not None else None,
        'costo_conteo': f'{costo * conteo:.7f}' if costo is not None else None,
        'dif_costo': f'{costo * diferencia:.7f}' if costo is not None else None,
    }


# Existencia del último período, sin descontar atenciones pendientes.
# Se conservan las combinaciones con stock cero.
_CORTE_SQL = """
;WITH UltimoPeriodo AS (
    SELECT %s AS EstAno, %s AS EstMes
),
StockSistema AS (
    SELECT e.BodCod, e.PrdCod, SUM(ISNULL(e.EboStoAct, 0)) AS stock
    FROM dbo.EstExi1 AS e
    INNER JOIN UltimoPeriodo AS p ON e.EstAno = p.EstAno AND e.EstMes = p.EstMes
    WHERE e.BodCod IN ({bodegas})
    GROUP BY e.BodCod, e.PrdCod
)
SELECT RTRIM(s.PrdCod), CONVERT(varchar(30), s.BodCod),
       LTRIM(RTRIM(ISNULL(b.BodNom, ''))),
       LTRIM(RTRIM(ISNULL(t.At5Nom, ''))),
       LTRIM(RTRIM(ISNULL(p.PrdDesTra, ''))),
       p.PrdCos, s.stock
 FROM StockSistema AS s
 LEFT JOIN dbo.PRODUCTO AS p ON p.PrdCod = s.PrdCod
 LEFT JOIN dbo.TABAD5 AS t ON t.At5Cod = p.At5Cod
 LEFT JOIN dbo.BODEGAS AS b ON b.BodCod = s.BodCod
 ORDER BY s.BodCod, s.PrdCod
"""


def guardar_corte(inventario: Inventario, corte: CorteInventario | None = None) -> CorteInventario:
    """Guarda la foto; un reemplazo solo ocurre dentro de la transacción local."""
    if 'sqlserver' not in settings.DATABASES:
        raise CorteNoDisponible
    codigos = list(inventario.bodegas.values_list('codigo', flat=True))
    if not codigos:
        codigos = [inventario.bodega.codigo]  # Inventarios anteriores a la selección múltiple.
    try:
        codigos_numericos = [int(codigo) for codigo in codigos]
        marcadores = ', '.join(['%s'] * len(codigos_numericos))
        with connections['sqlserver'].cursor() as cursor:
            cursor.execute('SELECT TOP (1) EstAno, EstMes FROM dbo.EstExi1 ORDER BY EstAno DESC, EstMes DESC')
            periodo = cursor.fetchone()
            if periodo is None:
                raise CorteNoDisponible
            cursor.execute(_CORTE_SQL.format(bodegas=marcadores),
                           [int(periodo[0]), int(periodo[1])] + codigos_numericos)
            filas = cursor.fetchmany(500)
            if corte is not None:
                if not filas:
                    raise CorteNoDisponible
                LineaCorte.objects.filter(corte=corte).delete()
                corte.tomado_en = timezone.now()
                corte.periodo_anio, corte.periodo_mes = int(periodo[0]), int(periodo[1])
                corte.save(update_fields=['tomado_en', 'periodo_anio', 'periodo_mes'])
            else:
                corte = CorteInventario.objects.create(
                    inventario=inventario, periodo_anio=int(periodo[0]), periodo_mes=int(periodo[1]),
                )
            while filas:
                LineaCorte.objects.bulk_create([
                    LineaCorte(
                        corte=corte, producto=str(producto or '').strip(),
                        bodega=str(bodega).strip(), bodega_nombre=str(nombre or '').strip(),
                        linea=str(linea or '').strip(), descripcion=str(descripcion or '').strip(),
                        precio_costo=Decimal(str(costo)) if costo is not None else None,
                        stock=Decimal(str(stock)),
                    )
                    for producto, bodega, nombre, linea, descripcion, costo, stock in filas
                ])
                filas = cursor.fetchmany(500)
    except (DatabaseError, ValueError, TypeError) as exc:
        raise CorteNoDisponible from exc
    return corte


def corregir_marcas_corte(corte: CorteInventario, *, aplicar: bool = True) -> int:
    """Corrige solo la clasificación anterior de un corte usando TABAD5.

    No vuelve a consultar ni modifica existencias, costos o la fecha original.
    Si falla I-NET, la transacción local revierte todos los cambios.
    """
    if 'sqlserver' not in settings.DATABASES:
        raise CorteNoDisponible
    cambiadas = 0
    ultimo_id = 0
    try:
        with transaction.atomic(), connections['sqlserver'].cursor() as cursor:
            while True:
                filas = list(LineaCorte.objects.filter(corte=corte, pk__gt=ultimo_id)
                             .only('id', 'producto', 'linea').order_by('pk')[:200])
                if not filas:
                    break
                ultimo_id = filas[-1].pk
                codigos = list(dict.fromkeys(fila.producto for fila in filas))
                marcadores = ', '.join(['%s'] * len(codigos))
                cursor.execute(
                    f"""SELECT RTRIM(p.PrdCod), LTRIM(RTRIM(ISNULL(t.At5Nom, '')))
                        FROM dbo.PRODUCTO AS p
                        LEFT JOIN dbo.TABAD5 AS t ON t.At5Cod = p.At5Cod
                        WHERE p.PrdCod IN ({marcadores})""",
                    codigos,
                )
                marcas = {str(codigo).strip(): str(nombre or '').strip()
                          for codigo, nombre in cursor.fetchall()}
                actualizadas = []
                for fila in filas:
                    marca = marcas.get(fila.producto, '')
                    if fila.linea != marca:
                        fila.linea = marca
                        actualizadas.append(fila)
                cambiadas += len(actualizadas)
                if aplicar and actualizadas:
                    LineaCorte.objects.bulk_update(actualizadas, ['linea'])
    except DatabaseError as exc:
        raise CorteNoDisponible from exc
    return cambiadas
