"""Lectura acotada de una atención de ventas desde SQL Server."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from django.db import connections

from .ventas import ESTADOS


def _texto(valor: object) -> str:
    return str(valor).strip() if valor is not None else ''


def _fecha(valor: datetime | None) -> str | None:
    # SQL Server usa 1753-01-01 como fecha vacía en estas tablas.
    return valor.isoformat() if valor and valor.year > 1900 else None


def _rut(valor: object, digito: object) -> str:
    numero = _texto(valor)
    if numero.isdecimal():
        numero = f'{int(numero):,}'.replace(',', '.')
    return f'{numero}-{_texto(digito)}' if numero and digito else numero


def consultar_detalle_venta(caja: int, documento: int, atencion: int) -> dict[str, Any] | None:
    with connections['sqlserver'].cursor() as cursor:
        cursor.execute("""
            SELECT a.AteNum, a.AteNumRea, a.DocCod, t.DocNom, a.AteOrdCom,
                    a.AteEstPed,
                    CASE WHEN a.AteOri = 0 THEN a.AteFchAte ELSE a.AteFchCPe END,
                    a.AteNumFel, t.DOCCODSII,
                   a.AteSucCod, a.VenCod, a.VenSec, v.AnaNom,
                   a.CliCod, a.CliSec, a.AteCvaNom,
                   a.AteLisCod, l.LisNom, a.AteMonCod,
                   a.AteCoVCod, cv.CoVNom,
                   a.AteBodCod, b.BodNom,
                   a.AteCvaDir, a.AteCvaCom, a.AteCvaCiu,
                   a.AteDirDes, a.AteComDes, a.AteCiuDes,
                   a.AteViaCod, vd.VfaViaDsc, a.AtePedRes, a.AteVtoRes,
                   a.AteGlo, a.AteObsUno, a.AteObsDos,
                   a.AteDUnCod, a.AteDUnPcj, a.AteDUnMon,
                   a.AteDDocod, a.AteDDoPcj, a.AteDDoMon,
                   a.AteDTrcod, a.AteDTrpcj, a.AteDTrMon,
                   a.AteDCucod, a.AteDCuPcj, a.AteDCuMon,
                   a.AteRcaCod, a.AteRcaPtj, a.AteRcaMon,
                   a.AteRetAdm, a.AteObsAdm, a.AteRetCre, a.AteObsCre,
                   a.AteAprDg1, a.AteAprDg2, a.AteAprDg3,
                   a.AteUsuPre, a.AteUsuVta, a.AteUsuDis,
                   a.AteCvaRut, a.AteCvaDve, a.AteCvaGir, a.AteCvaTel,
                   a.AteFchVen, a.AteRefNum, a.AteRefDoc, a.AteOri
            FROM dbo.ATECLIEN AS a
            LEFT JOIN dbo.TIPDOC AS t ON t.DocCod = a.DocCod
            LEFT JOIN dbo.ANACTA AS v
              ON v.AnaTip = a.VenTip AND v.AnaCod = a.VenCod AND v.AnaSec = a.VenSec
            LEFT JOIN dbo.LISTPREC AS l ON l.LisCod = a.AteLisCod
            LEFT JOIN dbo.CONDVENT AS cv ON cv.CoVCod = a.AteCoVCod
            LEFT JOIN dbo.BODEGAS AS b ON b.BodCod = a.AteBodCod
            LEFT JOIN dbo.VIADES AS vd ON vd.VfaViaCod = a.AteViaCod
             WHERE a.CajCod = %s AND a.DocCod = %s AND a.AteNumRea = %s AND a.AteOri IN (0, 2)
        """, [caja, documento, atencion])
        fila = cursor.fetchone()
        if fila is None:
            return None
        (pedido, atencion_erp, tipo, nombre_tipo, oc, estado, ingreso, folio, tipo_sii,
         sucursal, vendedor, vendedor_sec, vendedor_nombre, cliente, cliente_sec, cliente_nombre,
         lista, lista_nombre, moneda, condicion, condicion_nombre, bodega, bodega_nombre,
         direccion_cliente, comuna_cliente, ciudad_cliente, direccion, comuna, ciudad,
         via, via_nombre, reserva, vencimiento, glosa, obs_uno, obs_dos,
         *resto) = fila
        cursor.execute("""
            SELECT TOP (501) d.AteBarLin, d.BarCod, p.BarDscCor, d.AteCanVen,
                   d.AtePrcLis, d.AtePrcBar, d.AtePrcNet, d.AteTotLin,
                   d.AteIvaMon, d.AteIvaPcj, d.AteDscPtjU, d.AteDscPtjD,
                   d.AteQxP, d.AteFchEnt, d.AteObsGlo,
                   d.AteEmbSuc, d.AteDscNntU, d.AteDscNntD
            FROM dbo.ATECLI2 AS d
            OUTER APPLY (
                SELECT TOP (1) BarDscLar AS BarDscCor
                FROM dbo.PRODVENT AS pv WHERE pv.BarCod = d.BarCod
            ) AS p
            WHERE d.CajCod = %s AND d.DocCod = %s AND d.AteNumRea = %s
            ORDER BY d.AteBarLin
        """, [caja, documento, atencion])
        lineas = cursor.fetchall()
        cursor.execute("""
            SELECT TOP (51) AteLinTot, CceCod, AteTotNom, AteTotVal
            FROM dbo.ATECLIE2
            WHERE CajCod = %s AND DocCod = %s AND AteNumRea = %s
            ORDER BY AteLinTot
        """, [caja, documento, atencion])
        totales = cursor.fetchall()
    (descuento_uno, porcentaje_uno, monto_uno, descuento_dos, porcentaje_dos, monto_dos,
     descuento_tres, porcentaje_tres, monto_tres, descuento_cuatro, porcentaje_cuatro, monto_cuatro,
     recargo, recargo_porcentaje, recargo_monto, retenido_ventas, obs_ventas, retenido_credito,
     obs_credito, aprobacion_uno, aprobacion_dos, aprobacion_tres, usuario_pre, usuario_venta,
     usuario_dis, rut, dv, giro, telefono, fecha_vencimiento, referencia, tipo_referencia, origen) = resto

    def descuento(codigo: int | None, porcentaje: Decimal | None, monto: Decimal | None) -> dict[str, Any]:
        return {'codigo': codigo, 'porcentaje': porcentaje, 'monto': monto}

    return {
        'pedido': pedido if origen == 2 and pedido and pedido > 0 else None,
        'numero_documento': pedido if origen == 0 and pedido and pedido > 0 else None,
        'atencion': atencion_erp if origen == 0 else None, 'tipo': tipo,
        'documento_referencia': referencia if referencia and referencia > 0 else None,
        'tipo_referencia': tipo_referencia if referencia and referencia > 0 else None,
        'documento': _texto(nombre_tipo), 'oc': _texto(oc),
        'estado': ESTADOS.get(estado, str(estado) if estado is not None else 'Sin estado'),
        'fecha_ingreso': _fecha(ingreso),
        'tipo_sii': tipo_sii,
        'folio_sii': int(folio) if pedido and pedido > 0 and folio and folio > 0 and tipo_sii else None,
        'sucursal': sucursal,
        'vendedor': {'codigo': str(vendedor) if vendedor is not None else '', 'secuencia': vendedor_sec,
                     'nombre': _texto(vendedor_nombre)},
        'cliente': {'codigo': str(cliente) if cliente is not None else '', 'secuencia': cliente_sec,
                    'nombre': _texto(cliente_nombre),
                    'rut': _rut(rut, dv),
                    'giro': _texto(giro), 'telefono': _texto(telefono),
                    'direccion': _texto(direccion_cliente), 'comuna': _texto(comuna_cliente),
                    'ciudad': _texto(ciudad_cliente)},
        'lista': {'codigo': lista, 'nombre': _texto(lista_nombre)}, 'moneda': moneda,
        'fecha_vencimiento': _fecha(fecha_vencimiento),
        'condicion': {'codigo': condicion, 'nombre': _texto(condicion_nombre)},
        'despacho': {
            'direccion': _texto(direccion) or _texto(direccion_cliente),
            'comuna': _texto(comuna) or _texto(comuna_cliente),
            'ciudad': _texto(ciudad) or _texto(ciudad_cliente),
            'via': {'codigo': via, 'nombre': _texto(via_nombre)},
            'bodega': {'codigo': bodega, 'nombre': _texto(bodega_nombre)},
            'reserva': reserva, 'vencimiento_reserva': _fecha(vencimiento),
        },
        'detalle': [{
            'linea': numero, 'producto': _texto(producto), 'descripcion': _texto(descripcion),
            'cantidad': cantidad, 'precio_lista': precio_lista, 'precio': precio, 'precio_neto': precio_neto,
            'total': total, 'iva': iva, 'porcentaje_iva': porcentaje_iva,
            'descuento_uno': descuento_linea_uno, 'descuento_dos': descuento_linea_dos,
            'unidades_por_paquete': unidades, 'fecha_entrega': _fecha(fecha_entrega),
            'observacion': _texto(observacion),
            'embalajes': embalajes,
            'descuento_valor': descuento_monto_uno + descuento_monto_dos
            if descuento_monto_uno is not None and descuento_monto_dos is not None else None,
        } for (numero, producto, descripcion, cantidad, precio_lista, precio, precio_neto,
               total, iva, porcentaje_iva, descuento_linea_uno, descuento_linea_dos,
               unidades, fecha_entrega, observacion, embalajes, descuento_monto_uno,
               descuento_monto_dos) in lineas[:500]],
        'detalle_truncado': len(lineas) > 500,
        'otros': {
            'glosa': _texto(glosa), 'observacion_uno': _texto(obs_uno), 'observacion_dos': _texto(obs_dos),
            'descuentos': [descuento(descuento_uno, porcentaje_uno, monto_uno),
                           descuento(descuento_dos, porcentaje_dos, monto_dos),
                           descuento(descuento_tres, porcentaje_tres, monto_tres),
                           descuento(descuento_cuatro, porcentaje_cuatro, monto_cuatro)],
            'recargo': descuento(recargo, recargo_porcentaje, recargo_monto),
        },
        'totales': [{'linea': linea, 'codigo': codigo, 'descripcion': _texto(nombre), 'valor': valor}
                    for linea, codigo, nombre, valor in totales[:50]],
        'totales_truncados': len(totales) > 50,
        'activaciones': {
            'retenido_ventas': bool(retenido_ventas), 'observacion_ventas': _texto(obs_ventas),
            'retenido_credito': bool(retenido_credito), 'observacion_credito': _texto(obs_credito),
            'aprobaciones': [_fecha(aprobacion_uno), _fecha(aprobacion_dos), _fecha(aprobacion_tres)],
            'usuarios': [_texto(usuario_pre), _texto(usuario_venta), _texto(usuario_dis)],
        },
    }
