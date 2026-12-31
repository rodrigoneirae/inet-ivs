"""
URL configuration for inet_ivs project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from . import views

urlpatterns = [
    path('api/v1/', include('modulo.acceso.urls')),
    path('api/v1/', include('modulo.anymarket.urls.api')),
    path('api/v1/', include('modulo.informat.urls')),
    path('api/v1/catalogo/', include('modulo.catalogo.urls')),
    path('api/v1/inventarios/', include('modulo.inventario.urls.api')),
    path('api/v1/documentos-inet/', include('modulo.pedidos_inet.urls')),
    path('api/v1/dte-pdf/', include('modulo.dte_pdf.urls')),
    path('api/v1/shopify/', include('modulo.shopify.urls')),
    path('admin/', admin.site.urls),
    path('', views.inicio, name='inicio'),
    path('pedidos/', views.pedidos, name='pedidos'),
    path('ecommerce/resumen-logistico/', views.pagina_resumen_logistico, name='resumen_logistico'),
    path('shopify/pedidos/', views.shopify_pedidos, name='shopify_pedidos'),
    path('shopify-yaku/pedidos/', views.shopify_pedidos_anterior, {'namespace': 'yaku'}),
    path('shopify-wens/pedidos/', views.shopify_pedidos_anterior, {'namespace': 'wens'}),
    path('documentos-inet/', views.documentos_inet, name='documentos_inet'),
    path('stock/', views.stock, name='stock'),
    path('ventas/estado/', views.estado_ventas, name='estado_ventas'),
    path('ventas/atencion/', views.estado_ventas, name='pagina_atencion_ventas'),
    path('inventarios/', views.pagina_inventarios, name='pagina_inventarios'),
    path('inventarios/resumen/', views.pagina_inventario_resumen, name='pagina_inventario_resumen'),
    path('catalogo/producto/<uuid:public_id>/', views.inicio, name='catalogo_detalle'),
    path('catalogo/', views.inicio, name='catalogo'),
    path('usuarios/', views.configurar_usuarios, name='configurar_usuarios'),
    path('configuracion/', views.configuracion, name='configuracion'),
    path('login/', RedirectView.as_view(url='/', permanent=False), name='login'),
    path('anymarket/', include('modulo.anymarket.urls')),
]
