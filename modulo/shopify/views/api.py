import logging
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Iterator
from uuid import UUID

import requests
from django import forms
from django.core import signing
from django.db import IntegrityError, transaction
from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from modulo.shopify.models import ReferenciaPedido, Tienda
from modulo.shopify.services import cache_pedidos
from modulo.shopify.services.cliente import ORDER, ShopifyClient, ShopifyError, validar_gid

logger = logging.getLogger(__name__)
PAGOS = ('paid', 'pending', 'authorized', 'partially_paid', 'refunded', 'partially_refunded', 'voided', 'expired')
PREPARACION = ('unfulfilled', 'fulfilled', 'partial', 'on_hold', 'scheduled', 'request_declined')


class FiltrosForm(forms.Form):
    q = forms.RegexField(regex=r'#?[A-Za-z0-9][A-Za-z0-9_-]{0,29}', required=False, max_length=31)
    desde = forms.DateField(required=False, input_formats=['%Y-%m-%d'])
    hasta = forms.DateField(required=False, input_formats=['%Y-%m-%d'])
    pago = forms.ChoiceField(required=False, choices=[('', 'Todos'), *((x, x) for x in PAGOS)])
    preparacion = forms.ChoiceField(required=False, choices=[('', 'Todos'), *((x, x) for x in PREPARACION)])
    estado = forms.ChoiceField(required=False, choices=[('', 'Todos'), *((x, x) for x in ('open', 'closed', 'cancelled'))])
    entrega = forms.ChoiceField(required=False, choices=[('', 'Todas'), ('pick-up', 'Retiro'), ('shipping', 'Despacho')])
    after = forms.CharField(required=False, max_length=2048)
    before = forms.CharField(required=False, max_length=2048)
    refrescar = forms.BooleanField(required=False)

    def clean(self) -> dict:
        data = super().clean()
        if data.get('after') and data.get('before'):
            raise forms.ValidationError('Selecciona solo una dirección de paginación.')
        if 'desde' not in data or 'hasta' not in data:
            return data
        desde, hasta = data['desde'], data['hasta']
        if not desde and not hasta:
            hasta = timezone.localdate()
            desde = hasta - timedelta(days=6)
        elif not desde or not hasta:
            raise forms.ValidationError('Indica ambas fechas del rango.')
        if desde > hasta:
            raise forms.ValidationError('La fecha inicial no puede ser posterior a la fecha final.')
        if hasta == date.max:
            raise forms.ValidationError('La fecha final está fuera del rango admitido.')
        data['desde'], data['hasta'] = desde, hasta
        return data


class DireccionForm(forms.Form):
    address1 = forms.CharField(max_length=255)
    address2 = forms.CharField(max_length=255, required=False)
    city = forms.CharField(max_length=255)
    version = forms.CharField(max_length=64)


class EntregaForm(forms.Form):
    accion = forms.ChoiceField(choices=[(x, x) for x in ('retiro_listo', 'retiro_completado', 'entregado', 'solo_registro')])
    destino = forms.CharField(max_length=1024)
    confirmar = forms.BooleanField()
    recibido_por = forms.CharField(max_length=120, required=False)
    observacion = forms.CharField(max_length=500, required=False)

    def clean(self) -> dict:
        data = super().clean()
        if data.get('accion') in ('retiro_completado', 'entregado', 'solo_registro') and not data.get('recibido_por'):
            self.add_error('recibido_por', 'Indica quién recibió el pedido.')
        return data


def _denegado(request: HttpRequest, *, operar: bool = False) -> JsonResponse | None:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Debes iniciar sesión.'}, status=401)
    permiso = 'shopify.operar_shopify' if operar else 'shopify.consultar_shopify'
    if not request.user.has_perm(permiso):
        return JsonResponse({'error': 'Acceso no autorizado.'}, status=403)
    return None


def _tienda(request: HttpRequest, tienda_uuid: UUID, *, operar: bool = False) -> Tienda | None:
    tiendas = Tienda.objects.filter(uuid=tienda_uuid, activa=True)
    if request.user.is_superuser:
        return tiendas.first()
    grupo_ids = request.user.groups.values_list('pk', flat=True)
    if operar:
        return tiendas.filter(grupos_operacion__pk__in=grupo_ids).first()
    return tiendas.filter(grupos_consulta__pk__in=grupo_ids).first()


def _referencia(tienda: Tienda, gid: str) -> ReferenciaPedido:
    if not gid.startswith(ORDER) or not validar_gid(gid, 'Order'):
        raise ShopifyError('Shopify devolvió un identificador de pedido no válido.')
    try:
        with transaction.atomic():
            referencia, _ = ReferenciaPedido.objects.get_or_create(tienda=tienda, gid=gid)
    except IntegrityError:
        referencia = ReferenciaPedido.objects.get(tienda=tienda, gid=gid)
    return referencia


@contextmanager
def _cliente(tienda: Tienda) -> Iterator[ShopifyClient]:
    with requests.Session() as session:
        yield ShopifyClient(tienda, session)


def _error(exc: ShopifyError) -> JsonResponse:
    logger.warning('Falló operación de Shopify: %s', type(exc).__name__)
    return JsonResponse({'error': str(exc)}, status=502)


@require_GET
@never_cache
def tiendas(request: HttpRequest) -> JsonResponse:
    if denied := _denegado(request):
        return denied
    qs = Tienda.objects.filter(activa=True)
    if not request.user.is_superuser:
        qs = qs.filter(grupos_consulta__in=request.user.groups.all()).distinct()
    return JsonResponse({'tiendas': [{'uuid': str(t.uuid), 'nombre': t.nombre} for t in qs]})


@require_GET
@never_cache
def pedidos(request: HttpRequest, tienda_uuid: UUID) -> JsonResponse:
    if denied := _denegado(request):
        return denied
    tienda = _tienda(request, tienda_uuid)
    if not tienda:
        return JsonResponse({'error': 'Tienda no encontrada.'}, status=404)
    form = FiltrosForm(request.GET)
    if not form.is_valid():
        return JsonResponse({'error': 'Filtros o paginación inválidos.'}, status=400)
    datos = form.cleaned_data
    terminos = [f'name:"{datos["q"]}"'] if datos['q'] else []
    terminos.extend((
        f'created_at:>={datos["desde"].isoformat()}',
        f'created_at:<{(datos["hasta"] + timedelta(days=1)).isoformat()}',
    ))
    for campo, shopify in (('pago', 'financial_status'), ('preparacion', 'fulfillment_status'), ('estado', 'status')):
        if datos[campo]:
            terminos.append(f'{shopify}:{datos[campo]}')
    if datos['entrega']:
        terminos.append('(delivery_method:shipping OR delivery_method:local)' if datos['entrega'] == 'shipping'
                        else 'delivery_method:pick-up')
    busqueda = ' AND '.join(terminos)
    after, before = datos['after'] or None, datos['before'] or None
    if not datos['refrescar']:
        guardado = cache_pedidos.obtener(tienda.uuid, request.user.pk, busqueda, after, before)
        if guardado is not None:
            return JsonResponse(guardado)
    try:
        with _cliente(tienda) as client:
            pagina = client.listado(after=after, before=before, busqueda=busqueda)
        filas = []
        for pedido in pagina['nodes']:
            ref = _referencia(tienda, pedido.pop('id'))
            filas.append({'uuid': str(ref.uuid), **pedido})
    except (ShopifyError, KeyError, TypeError) as exc:
        return _error(exc if isinstance(exc, ShopifyError) else ShopifyError('Respuesta incompleta de Shopify.'))
    resultado = {'pedidos': filas, 'paginacion': pagina['pageInfo'], 'aviso': pagina.get('aviso', '')}
    cache_pedidos.guardar(tienda.uuid, request.user.pk, busqueda, after, before, resultado)
    return JsonResponse(resultado)


def _pedido_autorizado(request: HttpRequest, tienda_uuid: UUID, pedido_uuid: UUID, *, operar: bool = False):
    tienda = _tienda(request, tienda_uuid, operar=operar)
    if not tienda:
        return None, None
    return tienda, ReferenciaPedido.objects.filter(tienda=tienda, uuid=pedido_uuid).first()


@require_GET
@never_cache
def detalle(request: HttpRequest, tienda_uuid: UUID, pedido_uuid: UUID) -> JsonResponse:
    if denied := _denegado(request):
        return denied
    tienda, referencia = _pedido_autorizado(request, tienda_uuid, pedido_uuid)
    if not referencia:
        return JsonResponse({'error': 'Pedido no encontrado.'}, status=404)
    try:
        with _cliente(tienda) as client:
            pedido, productos, aviso = client.detalle(referencia.gid)
            if not pedido:
                return JsonResponse({'error': 'Pedido no encontrado.'}, status=404)
            entregas = []
            aviso_entregas = ''
            if not pedido.get('cancelledAt'):
                try:
                    entregas = client.entregas(referencia.gid)
                    registros, _ = client.registro(referencia.gid)
                    for fila in entregas:
                        destino = fila.get('destino')
                        if destino:
                            fila['registro'] = registros.get(destino)
                            fila['destino'] = signing.dumps(destino, salt=f'shopify:{tienda.uuid}:{referencia.uuid}')
                            if fila['registro']:
                                fila['accion'] = None
                            elif fila['completa']:
                                fila['accion'] = 'solo_registro'
                except ShopifyError as exc:
                    aviso_entregas = str(exc)
            metacampos = []
            aviso_metacampos = ''
            try:
                metacampos, incompletos = client.metacampos(referencia.gid)
                if incompletos:
                    aviso_metacampos = 'Hay más metacampos en Shopify; se muestran los primeros 100.'
            except ShopifyError:
                aviso_metacampos = 'No se pudieron consultar los metacampos en Shopify.'
            pedido.pop('id', None)
            pedido.pop('lineItems', None)
            return JsonResponse({'pedido': pedido, 'productos': productos, 'entregas': entregas,
                                 'metacampos': metacampos, 'aviso_metacampos': aviso_metacampos,
                                 'aviso': aviso, 'aviso_entregas': aviso_entregas,
                                 'puede_operar': bool(_tienda(request, tienda_uuid, operar=True)
                                                      and request.user.has_perm('shopify.operar_shopify'))})
    except (ShopifyError, KeyError, TypeError) as exc:
        return _error(exc if isinstance(exc, ShopifyError) else ShopifyError('Respuesta incompleta de Shopify.'))


@require_POST
@never_cache
def editar_direccion(request: HttpRequest, tienda_uuid: UUID, pedido_uuid: UUID) -> JsonResponse:
    if denied := _denegado(request, operar=True):
        return denied
    tienda, referencia = _pedido_autorizado(request, tienda_uuid, pedido_uuid, operar=True)
    if not referencia:
        return JsonResponse({'error': 'Pedido no encontrado.'}, status=404)
    form = DireccionForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'error': 'Dirección o versión inválida.'}, status=400)
    try:
        with _cliente(tienda) as client:
            pedido = client.direccion(referencia.gid)
            if not pedido:
                return JsonResponse({'error': 'Pedido no encontrado.'}, status=404)
            if pedido['updatedAt'] != form.cleaned_data['version']:
                return JsonResponse({'error': 'El pedido cambió. Recarga la dirección antes de guardar.'}, status=409)
            client.actualizar_direccion(pedido, {k: form.cleaned_data[k] for k in ('address1', 'address2', 'city')})
    except ShopifyError as exc:
        return _error(exc)
    cache_pedidos.invalidar(tienda.uuid)
    logger.info('Dirección Shopify actualizada: tienda %s, pedido %s, usuario %s.',
                tienda.uuid, referencia.uuid, request.user.pk)
    return JsonResponse({'mensaje': 'Dirección actualizada en Shopify.'})


@require_POST
@never_cache
def entrega(request: HttpRequest, tienda_uuid: UUID, pedido_uuid: UUID) -> JsonResponse:
    if denied := _denegado(request, operar=True):
        return denied
    tienda, referencia = _pedido_autorizado(request, tienda_uuid, pedido_uuid, operar=True)
    if not referencia:
        return JsonResponse({'error': 'Pedido no encontrado.'}, status=404)
    form = EntregaForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'error': 'Confirma la acción e indica los datos requeridos.'}, status=400)
    data = form.cleaned_data
    try:
        destino = signing.loads(data['destino'], salt=f'shopify:{tienda.uuid}:{referencia.uuid}', max_age=3600)
    except signing.BadSignature:
        return JsonResponse({'error': 'La acción venció; recarga el pedido.'}, status=400)
    tipo = 'Fulfillment' if data['accion'] == 'entregado' else 'FulfillmentOrder'
    if data['accion'] == 'solo_registro':
        valido = validar_gid(destino, 'Fulfillment') or validar_gid(destino, 'FulfillmentOrder')
    else:
        valido = validar_gid(destino, tipo)
    if not valido:
        return JsonResponse({'error': 'Acción inválida.'}, status=400)
    try:
        with _cliente(tienda) as client:
            if data['accion'] == 'retiro_listo':
                client.cambiar_entrega(referencia.gid, data['accion'], destino)
            else:
                client.registrar_entrega(referencia.gid, data['accion'], destino, {
                    'recibido_por': data['recibido_por'], 'observacion': data['observacion'],
                    'registrado_por': request.user.get_username(), 'registrado_en': timezone.now().isoformat(),
                })
    except ShopifyError as exc:
        return _error(exc)
    cache_pedidos.invalidar(tienda.uuid)
    logger.info('Acción de entrega Shopify %s: tienda %s, pedido %s, usuario %s.',
                data['accion'], tienda.uuid, referencia.uuid, request.user.pk)
    return JsonResponse({'mensaje': 'Entrega actualizada en Shopify.'})
