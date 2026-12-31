import json
import logging
import time as reloj
from datetime import datetime, time, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, Iterator
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import connection, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from ..models import ConfiguracionCanalInet, ControlTareas, Pedido, Sincronizacion
from .tipo_documento import tipo_documento_venta
from .canales import codigo_canal

logger = logging.getLogger(__name__)
INICIO = datetime(2026, 10, 27)
PAGADO = 'PAID_WAITING_SHIP'
URLS = {
    'sandbox': 'https://sandbox-api.anymarket.com.br/v2',
    'production': 'https://api.anymarket.com.br/v2',
}
HTTP_REINTENTABLES = {429, 500, 502, 503, 504}


class AnyMarketError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req: Request, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


def _espera_limite(exc: HTTPError, intento: int) -> int:
    """Respeta Retry-After sin permitir pausas ilimitadas por cabeceras externas."""
    espera = (5, 15)[intento]
    cabecera = exc.headers.get('Retry-After') if exc.headers else None
    if cabecera:
        try:
            espera = int(cabecera)
        except ValueError:
            try:
                espera = int((parsedate_to_datetime(cabecera) - timezone.now()).total_seconds()) + 1
            except (TypeError, ValueError, OverflowError):
                pass
    return max(1, min(espera, 60))


def consultar_pedidos(filtros: dict[str, str]) -> Iterator[dict[str, Any]]:
    if not settings.ANYMARKET_TOKEN or not settings.ANYMARKET_PLATFORM:
        raise ImproperlyConfigured('Configura ANYMARKET_TOKEN y ANYMARKET_PLATFORM.')
    if settings.ANYMARKET_ENVIRONMENT not in URLS:
        raise ImproperlyConfigured('ANYMARKET_ENVIRONMENT debe ser sandbox o production.')
    offset = 0
    while True:
        params = {**filtros, 'limit': '100', 'offset': str(offset)}
        request = Request(
            f"{URLS[settings.ANYMARKET_ENVIRONMENT]}/orders?{urlencode(params)}",
            headers={'gumgaToken': settings.ANYMARKET_TOKEN, 'platform': settings.ANYMARKET_PLATFORM,
                     'Accept': 'application/json'},
        )
        for intento in range(3):
            try:
                with build_opener(NoRedirect()).open(request, timeout=30) as response:
                    data = json.load(response)
                break
            except HTTPError as exc:
                if exc.code in HTTP_REINTENTABLES and intento < 2:
                    reloj.sleep(_espera_limite(exc, intento) if exc.code == 429 else 2 ** intento)
                    continue
                raise AnyMarketError(f'AnyMarket respondió HTTP {exc.code}.') from exc
            except (URLError, TimeoutError) as exc:
                if intento < 2:
                    reloj.sleep(2 ** intento)
                    continue
                raise AnyMarketError('No se pudo consultar AnyMarket (red o tiempo de espera).') from exc
            except ValueError as exc:
                raise AnyMarketError('Respuesta JSON de AnyMarket inválida.') from exc
        if not isinstance(data, dict) or not isinstance(data.get('content'), list):
            raise AnyMarketError('Respuesta de pedidos inválida.')
        content = data['content']
        yield from content
        page = data.get('page')
        if isinstance(page, dict) and isinstance(page.get('totalPages'), int) and isinstance(page.get('number'), int):
            if page['number'] >= page['totalPages']:
                break
        else:
            links = data.get('links')
            if not isinstance(links, list):
                raise AnyMarketError('Paginación de AnyMarket inválida.')
            if not any(isinstance(link, dict) and link.get('rel') == 'next' for link in links):
                break
        if not content:
            raise AnyMarketError('Página vacía con enlace siguiente.')
        offset += len(content)


def guardar_pedido(datos: dict[str, Any], inicio: datetime) -> None:
    if not isinstance(datos, dict):
        raise AnyMarketError('Pedido inválido.')
    identificador, estado = datos.get('id'), datos.get('status')
    fecha = parse_datetime(datos.get('createdAt', '')) if isinstance(datos.get('createdAt'), str) else None
    if (not isinstance(identificador, int) or isinstance(identificador, bool) or identificador <= 0
            or not isinstance(estado, str) or not estado or len(estado) > 64
            or fecha is None or timezone.is_naive(fecha)):
        raise AnyMarketError('Pedido con identificador, estado o fecha inválidos.')
    # Corte exclusivo acordado con Lanix: también se aplica a la reconciliación
    # y a las actualizaciones tardías de pedidos anteriores.
    if identificador <= settings.ANYMARKET_IMPORTAR_DESPUES_ID:
        return
    if fecha < inicio:
        return
    with transaction.atomic():
        pedido = Pedido.objects.select_for_update().filter(anymarket_id=identificador).first()
        if pedido is None and estado != PAGADO and not settings.ANYMARKET_IMPORTAR_DESPUES_ID:
            return
        boleta_por_canal = False
        if settings.ANYMARKET_AUTO_DOCUMENTOS_ENABLED:
            canal = codigo_canal(datos)
            boleta_por_canal = ConfiguracionCanalInet.objects.filter(
                canal__iexact=canal, activa=True, boleta_si_falta_tipo=True,
            ).exists()
        elegible = (
            settings.ANYMARKET_AUTO_DOCUMENTOS_ENABLED
            and fecha >= settings.ANYMARKET_AUTO_DOCUMENTOS_DESDE
            and estado == PAGADO
            and datos.get('fulfillment') is not True
            and tipo_documento_venta(datos, boleta_si_falta_tipo=boleta_por_canal) in ('boleta', 'factura')
        )
        if pedido is None:
            Pedido.objects.create(
                anymarket_id=identificador, creado_en=fecha, estado=estado,
                datos=datos, auto_inet_elegible=elegible,
                auto_inet_revisable=settings.ANYMARKET_AUTO_DOCUMENTOS_ENABLED,
            )
        else:
            pedido.creado_en, pedido.estado, pedido.datos = fecha, estado, datos
            campos = ['creado_en', 'estado', 'datos']
            if settings.ANYMARKET_AUTO_DOCUMENTOS_ENABLED:
                # Un sincronizador de desarrollo con emisión desactivada puede
                # compartir la BD: no debe revocar la elegibilidad de producción.
                # Las reservas previas al despliegue ya no deben reactivarse.
                if pedido.auto_inet_elegible and not pedido.auto_inet_reservado:
                    pedido.auto_inet_revisable = True
                pedido.auto_inet_elegible = (
                    elegible and pedido.auto_inet_revisable
                    and pedido.inet_estado == 'pendiente'
                    and not pedido.auto_inet_reservado
                    and not pedido.intentos_inet.exists()
                )
                campos.extend(['auto_inet_elegible', 'auto_inet_revisable'])
            pedido.save(update_fields=campos)


def procesar_bloques(filtros: dict[str, str], inicio: datetime) -> None:
    lote: list[dict[str, Any]] = []
    for datos in consultar_pedidos(filtros):
        lote.append(datos)
        if len(lote) == 100:
            with transaction.atomic():
                for pedido in lote:
                    guardar_pedido(pedido, inicio)
            lote.clear()
    if lote:
        with transaction.atomic():
            for pedido in lote:
                guardar_pedido(pedido, inicio)


def ejecutar_sincronizacion(reconciliacion: bool = False) -> None:
    def control_actual() -> ControlTareas:
        control, _ = ControlTareas.objects.get_or_create(clave='anymarket')
        return control

    configuracion = control_actual()
    if configuracion.importacion_pausada:
        return
    inicio = timezone.make_aware(
        datetime.combine(configuracion.importar_desde, time.min), ZoneInfo(settings.ANYMARKET_TIME_ZONE),
    )
    # PostgreSQL session lock covers all runs without holding an open transaction over HTTP.
    with connection.cursor() as db:
        db.execute('SELECT pg_try_advisory_lock(%s)', [731984601241])
        adquirido = db.fetchone()[0]
    if not adquirido:
        logger.info('Sincronización AnyMarket omitida: otra ejecución está activa.')
        if reconciliacion:
            raise AnyMarketError('Otra sincronización está activa; reintentar reconciliación.')
        return
    try:
        if control_actual().importacion_pausada:
            return
        clave = 'reconciliacion' if reconciliacion else 'pedidos'
        control, _ = Sincronizacion.objects.get_or_create(clave=clave)
        ahora = timezone.now()
        control.ultimo_inicio = ahora
        control.save(update_fields=['ultimo_inicio'])
        try:
            if reconciliacion:
                cursor = max(inicio, ahora - timedelta(days=7))
                while cursor < ahora:
                    if control_actual().importacion_pausada:
                        return
                    fin = min(cursor + timedelta(days=6), ahora)
                    procesar_bloques({'updatedAfter': cursor.isoformat(), 'updatedBefore': fin.isoformat()}, inicio)
                    cursor = fin
            else:
                if control.actualizado_hasta is None:
                    if control.carga_inicial_inicio is None:
                        control.carga_inicial_inicio = ahora
                        control.carga_inicial_hasta = inicio
                        control.save(update_fields=['carga_inicial_inicio', 'carga_inicial_hasta'])
                    cursor = max(control.carga_inicial_hasta or inicio, inicio)
                    while cursor < control.carga_inicial_inicio:
                        if control_actual().importacion_pausada:
                            return
                        fin = min(cursor + timedelta(days=119), control.carga_inicial_inicio)
                        filtros = {'createdAfter': cursor.isoformat(), 'createdBefore': fin.isoformat()}
                        if not settings.ANYMARKET_IMPORTAR_DESPUES_ID:
                            filtros['status'] = PAGADO
                        procesar_bloques(filtros, inicio)
                        control.carga_inicial_hasta = fin
                        control.save(update_fields=['carga_inicial_hasta'])
                        cursor = fin
                    control.actualizado_hasta = control.carga_inicial_inicio - timedelta(minutes=5)
                    control.save(update_fields=['actualizado_hasta'])
                cursor = max(control.actualizado_hasta - timedelta(minutes=5), inicio)
                while cursor < ahora:
                    if control_actual().importacion_pausada:
                        return
                    fin = min(cursor + timedelta(days=6), ahora)
                    procesar_bloques({'updatedAfter': cursor.isoformat(), 'updatedBefore': fin.isoformat()}, inicio)
                    control.actualizado_hasta = fin
                    control.save(update_fields=['actualizado_hasta'])
                    cursor = fin
            control.ultimo_exito = timezone.now()
            control.ultimo_error = ''
            control.save(update_fields=['ultimo_exito', 'ultimo_error'])
            logger.info('Proceso AnyMarket %s completado.', clave)
        except Exception as exc:
            control.ultimo_error_en = timezone.now()
            # Solo se publican mensajes construidos por este servicio: una excepción
            # externa podría incluir URL, credenciales o datos personales.
            control.ultimo_error = (
                str(exc) if isinstance(exc, AnyMarketError)
                else 'No se pudo completar la consulta o el procesamiento de AnyMarket.'
            )
            control.save(update_fields=['ultimo_error_en', 'ultimo_error'])
            logger.error('Falló el proceso AnyMarket %s (%s): %s; intervalo=%s..%s.',
                         clave, type(exc).__name__, control.ultimo_error,
                         cursor.isoformat() if 'cursor' in locals() else 'sin iniciar',
                         fin.isoformat() if 'fin' in locals() else 'sin iniciar')
            raise
    finally:
        with connection.cursor() as db:
            db.execute('SELECT pg_advisory_unlock(%s)', [731984601241])


def sincronizar() -> None:
    ejecutar_sincronizacion()


def reconciliar() -> None:
    ejecutar_sincronizacion(reconciliacion=True)
