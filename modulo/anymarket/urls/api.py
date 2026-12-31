from django.urls import path

from ..views import api
from ..views import configuracion_canales
from ..views import pdf
from ..views import resumen_logistico

urlpatterns = [
    path('ecommerce/resumen-logistico/', resumen_logistico.resumen_logistico),
    path('ecommerce/resumen-logistico/exportar/', resumen_logistico.exportar_resumen),
    path('ecommerce/resumen-logistico/<uuid:public_id>/pdf/', resumen_logistico.pdf_resumen),
    path('pedidos/control-tareas/', api.consultar_control_tareas),
    path('pedidos/control-tareas/actualizar/', api.actualizar_control_tareas),
    path('configuracion/canales-inet/', configuracion_canales.configuraciones),
    path('configuracion/canales-inet/<uuid:uuid_configuracion>/', configuracion_canales.actualizar),
    path('pedidos/', api.pedidos),
    path('pedidos/exportar/', api.exportar),
    path('pedidos/sincronizar/', api.sincronizar),
    path('pedidos/<uuid:uuid_pedido>/inet/', api.crear_pedido_inet),
    path('pedidos/<uuid:uuid_pedido>/inet/conciliar/', api.conciliar_pedido_inet),
    path('pedidos/<uuid:uuid_pedido>/inet/errores/', api.errores_pedido_inet),
    path('pedidos/<uuid:uuid_pedido>/inet/intentos/<uuid:uuid_intento>/', api.detalle_intento_inet),
    path('pedidos/<uuid:uuid_pedido>/factura/', pdf.factura_pdf),
    path('pedidos/<uuid:uuid_pedido>/dte/', pdf.dte_pdf, name='pedido_dte_pdf'),
]
