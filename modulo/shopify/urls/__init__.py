from django.urls import path

from modulo.shopify.views import api, configuracion

urlpatterns = [
    path('configuracion/tiendas/', configuracion.listado),
    path('configuracion/tiendas/nueva/', configuracion.crear),
    path('configuracion/tiendas/<uuid:tienda_uuid>/', configuracion.editar),
    path('tiendas/', api.tiendas),
    path('tiendas/<uuid:tienda_uuid>/pedidos/', api.pedidos),
    path('tiendas/<uuid:tienda_uuid>/pedidos/<uuid:pedido_uuid>/', api.detalle),
    path('tiendas/<uuid:tienda_uuid>/pedidos/<uuid:pedido_uuid>/direccion/', api.editar_direccion),
    path('tiendas/<uuid:tienda_uuid>/pedidos/<uuid:pedido_uuid>/entrega/', api.entrega),
]
