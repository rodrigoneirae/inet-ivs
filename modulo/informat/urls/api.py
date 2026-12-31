from django.urls import path

from ..views import bodegas, catalogo, dispositivos_precios, precios, stock, ventas

urlpatterns = [
    path('informat/stock/', stock.stock),
    path('informat/stock/consolidado/', stock.consolidado, name='informat_stock_consolidado'),
    path('informat/token/', stock.token_manual),
    path('informat/productos/', catalogo.productos),
    path('informat/bodegas/', bodegas.bodegas, name='informat_bodegas'),
    path('informat/precios/', precios.precio, name='informat_precio'),
    path('informat/dispositivos-precios/', dispositivos_precios.crear_dispositivo,
         name='informat_crear_dispositivo_precios'),
    path('informat/ventas/', ventas.ventas, name='informat_ventas'),
    path('informat/ventas/documentos/', ventas.documentos_venta, name='informat_documentos_venta'),
    path('informat/ventas/<uuid:public_id>/', ventas.detalle_venta, name='informat_detalle_venta'),
    path('informat/ventas/<uuid:public_id>/pedido/pdf/', ventas.pdf_pedido, name='informat_pdf_pedido'),
]
