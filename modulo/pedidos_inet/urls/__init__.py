from django.urls import path

from ..views import api

app_name = 'pedidos_inet'
urlpatterns = [
    path('', api.documentos, name='documentos'),
    path('<uuid:uuid_pedido>/', api.detalle, name='detalle'),
    path('<uuid:uuid_pedido>/enviar/', api.enviar, name='enviar'),
    path('<uuid:uuid_pedido>/reintentar/', api.reintentar, name='reintentar'),
    path('<uuid:uuid_pedido>/mensajes/', api.mensajes_documento, name='mensajes_documento'),
    path('<uuid:uuid_pedido>/intentos/<uuid:uuid_intento>/mensajes/', api.mensajes_intento, name='mensajes_intento'),
]
