from django.urls import include, path

from modulo.anymarket.views.pdf import dte_pdf, factura_pdf

urlpatterns = [
    path('api/v1/dte-pdf/', include('modulo.dte_pdf.urls')),
    path('api/v1/pedidos/<uuid:uuid_pedido>/factura/', factura_pdf, name='pedido_factura_pdf'),
    path('api/v1/pedidos/<uuid:uuid_pedido>/dte/', dte_pdf, name='pedido_dte_pdf'),
]
