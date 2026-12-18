from django.urls import path

from modulo.shopify.views import api

urlpatterns = [
    path('tiendas/', api.tiendas),
    path('tiendas/<uuid:tienda_uuid>/pedidos/', api.pedidos),
    path('tiendas/<uuid:tienda_uuid>/pedidos/<uuid:pedido_uuid>/', api.detalle),
    path('tiendas/<uuid:tienda_uuid>/pedidos/<uuid:pedido_uuid>/direccion/', api.editar_direccion),
    path('tiendas/<uuid:tienda_uuid>/pedidos/<uuid:pedido_uuid>/entrega/', api.entrega),
]
