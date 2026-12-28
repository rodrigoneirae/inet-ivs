import logging
from datetime import datetime, time, timedelta
from tempfile import TemporaryFile
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib import messages
from django.core.cache import cache
from django.db.models import Case, DateTimeField, F, Func, IntegerField, Q, TextField, Value, When
from django.db.models.fields.json import KeyTextTransform, KeyTransform
from django.db.models.functions import Cast, Coalesce, Lower, NullIf, Trim
from django.db.models.query import QuerySet
from django.http import FileResponse, HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from ..models import ConfiguracionCanalInet, ControlTareas, Pedido
from modulo.anymarket.forms.forms import FiltrosPedidosForm
from modulo.anymarket.tasks.tasks import sincronizar_pedidos
from ..services.canales import codigo_canal, con_canal, nombre_canal

logger = logging.getLogger(__name__)


def consulta_pedidos(request: HttpRequest) -> tuple[QuerySet, FiltrosPedidosForm, str, str]:
    columnas = {
        'pedido': 'numero_mercado',
        'canal': 'codigo_canal',
        'fecha': 'creado_en',
        'estado': 'datos__marketPlaceStatus',
        'total': 'datos__total',
        'cliente': 'datos__buyer__name',
        'items': 'cantidad_items',
        'fulfillment': 'datos__fulfillment',
    }
    orden = request.GET.get('orden', 'fecha')
    if orden not in columnas:
        orden = 'fecha'
    direccion = request.GET.get('direccion', 'desc')
    if direccion not in ('asc', 'desc'):
        direccion = 'desc'
    queryset = con_canal(Pedido.objects).annotate(
        numero_mercado=Coalesce(
            NullIf(KeyTextTransform('marketPlaceNumber', 'datos'), Value('', output_field=TextField())),
            KeyTextTransform('marketPlaceId', 'datos'),
        ),
        tipo_items=Func(F('datos__items'), function='jsonb_typeof', output_field=TextField()),
    ).annotate(
        cantidad_items=Case(
            When(tipo_items='array', then=Func(F('datos__items'), function='jsonb_array_length', output_field=IntegerField())),
            default=Value(0), output_field=IntegerField(),
        ),
    )
    filtros = FiltrosPedidosForm(request.GET)
    if filtros.is_valid():
        datos = filtros.cleaned_data
        zona = ZoneInfo(settings.ANYMARKET_TIME_ZONE)
        if datos['desde']:
            inicio = timezone.make_aware(datetime.combine(datos['desde'], time.min), zona)
            queryset = queryset.filter(creado_en__gte=inicio)
        if datos['hasta']:
            fin = timezone.make_aware(datetime.combine(datos['hasta'] + timedelta(days=1), time.min), zona)
            queryset = queryset.filter(creado_en__lt=fin)
        if datos['busqueda']:
            busqueda = datos['busqueda']
            queryset = queryset.annotate(
                texto_canal=Case(
                    When(codigo_canal__iexact='mercado_livre', then=Value('MERCADO LIBRE')),
                    When(codigo_canal__iexact='c52434-09', then=Value('YAKU')),
                    When(codigo_canal__iexact='www-wens-cl', then=Value('WENS')),
                    When(codigo_canal__iexact='portomenaje', then=Value('PORTOMENAJE')),
                    default=F('codigo_canal'), output_field=TextField(),
                ),
                texto_estado=KeyTextTransform('marketPlaceStatus', 'datos'),
                texto_total=KeyTextTransform('total', 'datos'),
                texto_items=Cast('cantidad_items', output_field=TextField()),
                texto_fecha=Func(
                    Func(Value(settings.ANYMARKET_TIME_ZONE), F('creado_en'),
                         function='timezone', output_field=DateTimeField()),
                    Value('DD/MM/YYYY HH24:MI:SS'), function='TO_CHAR', output_field=TextField(),
                ),
            ).filter(
                Q(numero_mercado__icontains=busqueda) | Q(datos__buyer__name__icontains=busqueda) |
                 Q(texto_canal__icontains=busqueda) | Q(codigo_canal__icontains=busqueda) |
                Q(texto_estado__icontains=busqueda) |
                Q(texto_total__icontains=busqueda) | Q(texto_items__icontains=busqueda) |
                Q(texto_fecha__icontains=busqueda)
            )
        if datos['canal']:
            queryset = queryset.filter(codigo_canal=datos['canal'])
        if datos['estado']:
            queryset = queryset.filter(datos__marketPlaceStatus=datos['estado'])
        if datos['inet_estado']:
            queryset = queryset.filter(inet_estado=datos['inet_estado'])
        if datos['documento_solicitado']:
            if datos['documento_solicitado'] == 'no_aplica':
                queryset = queryset.filter(datos__fulfillment=True)
            else:
                queryset = queryset.filter(
                    Q(datos__fulfillment__isnull=True) | Q(datos__fulfillment=None)
                    | ~Q(datos__fulfillment=True)
                )
                metadata = KeyTransform('metadata', 'datos')
                queryset = queryset.annotate(
                    solicitud_uno=Lower(Trim(Coalesce(KeyTextTransform('invoiceRequired', metadata),
                                                       Value('', output_field=TextField())))),
                    solicitud_dos=Lower(Trim(Coalesce(KeyTextTransform('invoice_required', metadata),
                                                       Value('', output_field=TextField())))),
                )
                factura = (
                    Q(solicitud_uno__in=['true', 'factura']) & Q(solicitud_dos__in=['', 'true', 'factura'])
                    | Q(solicitud_dos__in=['true', 'factura']) & Q(solicitud_uno__in=['', 'true', 'factura'])
                )
                boleta = (
                    Q(solicitud_uno__in=['false', 'boleta']) & Q(solicitud_dos__in=['', 'false', 'boleta'])
                    | Q(solicitud_dos__in=['false', 'boleta']) & Q(solicitud_uno__in=['', 'false', 'boleta'])
                )
                canal_boleta = Q(pk__in=[])
                for canal in ConfiguracionCanalInet.objects.filter(
                    activa=True, boleta_si_falta_tipo=True,
                ).values_list('canal', flat=True):
                    canal_boleta |= Q(datos__marketPlace__iexact=canal)
                sin_indicador = (
                    Q(datos__metadata__invoiceRequired__isnull=True)
                    & Q(datos__metadata__invoice_required__isnull=True)
                )
                queryset = queryset.annotate(
                    documento_filtro=Case(
                        When(factura, then=Value('factura')),
                        When(boleta, then=Value('boleta')),
                        When(canal_boleta & sin_indicador, then=Value('boleta')),
                        default=Value('por_confirmar'), output_field=TextField(),
                    ),
                ).filter(documento_filtro=datos['documento_solicitado'])
    else:
        queryset = queryset.none()
    campo = F(columnas[orden])
    criterio = campo.asc(nulls_last=True) if direccion == 'asc' else campo.desc(nulls_last=True)
    queryset = queryset.order_by(criterio, '-pk')
    return queryset, filtros, orden, direccion


def solicitar_sincronizacion() -> tuple[str, str]:
    if ControlTareas.objects.filter(clave='anymarket', importacion_pausada=True).exists():
        return 'error', 'La importación de pedidos está pausada.'
    clave = 'anymarket:solicitud-sincronizacion'
    if not cache.add(clave, True, timeout=60):
        return 'warning', 'Ya se solicitó una sincronización recientemente. Inténtalo en un minuto.'
    else:
        try:
            sincronizar_pedidos.apply_async(retry=False)
        except Exception:
            cache.delete(clave)
            logger.error('No se pudo encolar la sincronización de pedidos AnyMarket.')
            return 'error', 'No se pudo iniciar la sincronización. Inténtalo nuevamente.'
        else:
            return 'success', 'Sincronización enviada. Los pedidos se actualizarán en segundo plano.'


@login_required
@permission_required('anymarket.change_pedido', raise_exception=True)
@require_POST
def ejecutar_sincronizacion(request: HttpRequest) -> HttpResponse:
    nivel, mensaje = solicitar_sincronizacion()
    getattr(messages, nivel)(request, mensaje)
    return redirect('anymarket:pedidos')


@login_required
@permission_required('anymarket.view_pedido', raise_exception=True)
@require_GET
@never_cache
def exportar_pedidos(request: HttpRequest) -> HttpResponse:
    queryset, filtros, _, _ = consulta_pedidos(request)
    if not filtros.is_valid():
        return HttpResponseBadRequest('Los filtros de exportación no son válidos.')
    limite = 50000
    if queryset.count() > limite:
        return HttpResponseBadRequest('La exportación supera 50000 pedidos; acota los filtros.')
    libro = Workbook(write_only=True)
    hoja = libro.create_sheet('Órdenes')
    hoja.append(['Canal', 'OC', 'Cliente', 'Fecha', 'Ítems', 'Venta', 'Status', 'Estado'])
    zona = ZoneInfo(settings.ANYMARKET_TIME_ZONE)
    for pedido in queryset.iterator(chunk_size=500):
        datos = pedido.datos
        cliente = datos.get('buyer') or {}
        canal = nombre_canal(codigo_canal(datos))
        valores = [canal, pedido.numero_mercado, cliente.get('name'),
                   timezone.localtime(pedido.creado_en, zona).strftime('%d-%m-%Y %H:%M:%S'),
                   pedido.cantidad_items, datos.get('total'), datos.get('marketPlaceStatus'),
                   'FullFillment' if datos.get('fulfillment') is True else '']
        fila = []
        for valor in valores:
            if isinstance(valor, str):
                celda = WriteOnlyCell(hoja, value=ILLEGAL_CHARACTERS_RE.sub('', valor)[:32767])
                celda.data_type = 's'
                fila.append(celda)
            else:
                fila.append(valor if isinstance(valor, (int, float)) else None)
        hoja.append(fila)
    archivo = TemporaryFile()
    try:
        libro.save(archivo)
        archivo.seek(0)
        return FileResponse(archivo, as_attachment=True, filename='pedidos.xlsx',
                            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception:
        archivo.close()
        raise
