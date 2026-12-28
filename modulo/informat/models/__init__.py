from .consulta_stock import ConsultaStock
from .consulta_ventas import ConsultaVentas
from .referencia_venta_inet import ReferenciaVentaInet
from .dispositivo_precios import DispositivoPrecios
from .erp import BodegaInet, ProductoVentaInet
from .aplicacion_bodegas import AplicacionBodegas

__all__ = ['AplicacionBodegas', 'BodegaInet', 'ConsultaStock', 'ConsultaVentas', 'DispositivoPrecios',
           'ProductoVentaInet', 'ReferenciaVentaInet']
