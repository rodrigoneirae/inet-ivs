import json
import re

import requests

from modulo.shopify.models import Tienda
from modulo.shopify.models.tienda import DOMINIO

VERSION = '2026-10'
ORDER = 'gid://shopify/Order/'
DINERO = 'shopMoney { amount currencyCode }'
RESUMEN = f'''id name createdAt cancelledAt updatedAt displayFinancialStatus displayFulfillmentStatus
    currentTotalPriceSet {{ {DINERO} }} tags shippingLines(first: 5) {{ nodes {{ title }} }}'''
PRODUCTOS = f'''nodes {{ title sku quantity image {{ url }}
    originalUnitPriceSet {{ {DINERO} }} discountedTotalSet {{ {DINERO} }} }}
    pageInfo {{ hasNextPage endCursor }}'''
LISTADO = f'''query($first: Int, $last: Int, $after: String, $before: String, $query: String!, $conCliente: Boolean!) {{
    orders(first: $first, last: $last, after: $after, before: $before, query: $query,
        sortKey: CREATED_AT, reverse: true) {{
        nodes {{ {RESUMEN} shippingAddress @include(if: $conCliente) {{ name }}
            billingAddress @include(if: $conCliente) {{ name }} }}
        pageInfo {{ hasPreviousPage hasNextPage startCursor endCursor }}
    }}
}}'''
DETALLE = f'''query($id: ID!, $conDespacho: Boolean!) {{
    order(id: $id) {{
        {RESUMEN} note taxesIncluded
        currentSubtotalPriceSet {{ {DINERO} }} currentShippingPriceSet {{ {DINERO} }}
        currentTotalTaxSet {{ {DINERO} }} totalReceivedSet {{ {DINERO} }}
        shippingAddress @include(if: $conDespacho) {{ name address1 address2 city province zip countryCodeV2 }}
        billingAddress @include(if: $conDespacho) {{ name }}
        lineItems(first: 50) {{ {PRODUCTOS} }}
    }}
}}'''
PRODUCTOS_SIGUIENTES = f'''query($id: ID!, $after: String!) {{
    order(id: $id) {{ lineItems(first: 50, after: $after) {{ {PRODUCTOS} }} }}
}}'''
METACAMPOS = '''query($id: ID!, $after: String) {
    order(id: $id) { metafields(first: 50, after: $after) {
        nodes { namespace key value type definition { name } }
        pageInfo { hasNextPage endCursor }
    } }
}'''
DIRECCION = '''query($id: ID!) { order(id: $id) {
    id name cancelledAt updatedAt shippingAddress {
        address1 address2 city firstName lastName company phone provinceCode countryCodeV2 zip
    }
} }'''
CAMBIAR_DIRECCION = '''mutation($input: OrderInput!) {
    orderUpdate(input: $input) { order { id } userErrors { message } }
}'''
ENTREGAS = '''query($id: ID!) { order(id: $id) { cancelledAt fulfillmentOrders(first: 20) {
    pageInfo { hasNextPage } nodes { id status deliveryMethod { methodType }
        assignedLocation { name } fulfillments(first: 10) {
            pageInfo { hasNextPage } nodes { id status displayStatus }
        }
    }
} } }'''
RETIRO_LISTO = '''mutation($input: FulfillmentOrderLineItemsPreparedForPickupInput!) {
    fulfillmentOrderLineItemsPreparedForPickup(input: $input) { userErrors { message } }
}'''
RETIRO_COMPLETADO = '''mutation($fulfillment: FulfillmentInput!) {
    fulfillmentCreate(fulfillment: $fulfillment) { fulfillment { id } userErrors { message } }
}'''
ENTREGADO = '''mutation($fulfillmentEvent: FulfillmentEventInput!) {
    fulfillmentEventCreate(fulfillmentEvent: $fulfillmentEvent) { fulfillmentEvent { id } userErrors { message } }
}'''
REGISTRO = '''query($id: ID!, $namespace: String!) {
    order(id: $id) { metafield(namespace: $namespace, key: "registro_entrega") { value compareDigest } }
}'''
GUARDAR_REGISTRO = '''mutation($metafields: [MetafieldsSetInput!]!) {
    metafieldsSet(metafields: $metafields) { metafields { id } userErrors { code } }
}'''


class ShopifyError(Exception):
    pass


class DireccionDenegada(ShopifyError):
    pass


def validar_gid(valor: str, tipo: str) -> bool:
    return bool(re.fullmatch(rf'gid://shopify/{tipo}/[0-9]{{1,20}}', valor))


def filas_entrega(pedido: dict) -> list[dict]:
    if pedido.get('cancelledAt'):
        return []
    ordenes = pedido['fulfillmentOrders']
    if ordenes['pageInfo']['hasNextPage']:
        raise ShopifyError('Demasiadas órdenes de preparación; gestiona la entrega en Shopify.')
    filas: list[dict] = []
    for orden in ordenes['nodes']:
        if orden['status'] == 'CANCELLED':
            continue
        metodo = (orden.get('deliveryMethod') or {}).get('methodType')
        despachos = orden['fulfillments']
        base = {'ubicacion': (orden.get('assignedLocation') or {}).get('name', '')}
        if metodo == 'PICK_UP':
            retirado = any(f['status'] == 'SUCCESS' for f in despachos['nodes'])
            accion = None
            estado = 'No disponible'
            if retirado and orden['status'] == 'CLOSED':
                estado = 'Retirado'
            elif retirado:
                estado = 'Retiro parcial; revisa en Shopify'
            elif not despachos['pageInfo']['hasNextPage'] and not despachos['nodes']:
                if orden['status'] == 'OPEN':
                    accion, estado = 'retiro_listo', 'Pendiente de preparación'
                elif orden['status'] == 'IN_PROGRESS':
                    accion, estado = 'retiro_completado', 'Listo para retirar'
            filas.append({**base, 'tipo': 'Retiro', 'estado': estado, 'accion': accion,
                          'destino': orden['id'], 'completa': estado == 'Retirado'})
        elif metodo == 'SHIPPING':
            for envio in despachos['nodes']:
                if envio['status'] != 'SUCCESS':
                    continue
                completo = envio['displayStatus'] == 'DELIVERED'
                valido = envio['displayStatus'] not in ('CANCELED', 'LABEL_VOIDED', 'FAILURE')
                filas.append({**base, 'tipo': 'Despacho', 'estado': 'Entregado' if completo else 'Entrega no registrada',
                              'accion': 'entregado' if not completo and valido else None,
                              'destino': envio['id'], 'completa': completo})
    return filas


class ShopifyClient:
    def __init__(self, tienda: Tienda, session: requests.Session) -> None:
        if not DOMINIO.fullmatch(tienda.dominio):
            raise ShopifyError('El dominio de Shopify configurado no es válido.')
        self.tienda = tienda
        self.session = session
        self.url = f'https://{tienda.dominio}'
        self.token = '' if tienda.client_id else tienda.secreto()

    def _post(self, ruta: str, **kwargs: object) -> dict:
        try:
            response = self.session.post(self.url + ruta, timeout=(5, 30), allow_redirects=False, **kwargs)
        except requests.RequestException as exc:
            raise ShopifyError('No se pudo conectar con Shopify.') from exc
        if not 200 <= response.status_code < 300:
            if ruta == '/admin/oauth/access_token' and response.status_code in (400, 401):
                raise ShopifyError(
                    f'Shopify rechazó el Client ID o el Client secret (HTTP {response.status_code}). '
                    'Si utilizas un token de Admin API, deja Client ID vacío.'
                )
            if ruta.endswith('/graphql.json') and response.status_code == 401:
                raise ShopifyError('Shopify rechazó el token de Admin API (HTTP 401). Revisa el token y el dominio de la tienda.')
            if ruta.endswith('/graphql.json') and response.status_code == 403:
                raise ShopifyError('Shopify rechazó la consulta (HTTP 403). Revisa los permisos de la app instalada.')
            raise ShopifyError(f'Shopify respondió HTTP {response.status_code}. Revisa credenciales y permisos de la tienda.')
        try:
            data = response.json()
        except ValueError as exc:
            raise ShopifyError('Shopify devolvió una respuesta no válida.') from exc
        if not isinstance(data, dict):
            raise ShopifyError('Respuesta inesperada de Shopify.')
        return data

    def graphql(self, documento: str, **variables: object) -> dict:
        if not self.token:
            auth = self._post('/admin/oauth/access_token', data={
                'grant_type': 'client_credentials', 'client_id': self.tienda.client_id,
                'client_secret': self.tienda.secreto(),
            })
            self.token = auth.get('access_token', '')
            if not isinstance(self.token, str) or not self.token:
                raise ShopifyError('Shopify no devolvió un token de acceso.')
        respuesta = self._post(f'/admin/api/{VERSION}/graphql.json',
                              headers={'X-Shopify-Access-Token': self.token},
                              json={'query': documento, 'variables': variables})
        errors = respuesta.get('errors') or []
        if errors:
            if any('shippingAddress' in e.get('path', []) or 'billingAddress' in e.get('path', []) for e in errors):
                raise DireccionDenegada('Shopify no autorizó acceder a direcciones de clientes.')
            if any((e.get('extensions') or {}).get('code') == 'THROTTLED' for e in errors):
                raise ShopifyError('Shopify limitó las consultas. Intenta más tarde.')
            raise ShopifyError('Shopify rechazó la operación. Revisa los permisos de la aplicación y el estado del pedido.')
        data = respuesta.get('data')
        if not isinstance(data, dict):
            raise ShopifyError('Shopify no devolvió datos válidos.')
        return data

    def listado(self, *, after: str | None, before: str | None, busqueda: str) -> dict:
        variables = dict(first=None if before else 20, last=20 if before else None,
                         after=after, before=before, query=busqueda)
        try:
            return self.graphql(LISTADO, conCliente=True, **variables)['orders']
        except DireccionDenegada:
            pagina = self.graphql(LISTADO, conCliente=False, **variables)['orders']
            pagina['aviso'] = 'Shopify no autorizó mostrar nombres de clientes.'
            return pagina

    def detalle(self, id_pedido: str) -> tuple[dict | None, list[dict], str]:
        try:
            pedido = self.graphql(DETALLE, id=id_pedido, conDespacho=True)['order']
            aviso = ''
        except DireccionDenegada as exc:
            pedido = self.graphql(DETALLE, id=id_pedido, conDespacho=False)['order']
            aviso = str(exc)
        if not pedido:
            return None, [], aviso
        items = pedido['lineItems']
        productos = list(items['nodes'])
        while items['pageInfo']['hasNextPage']:
            cursor = items['pageInfo']['endCursor']
            if not cursor:
                raise ShopifyError('Shopify no devolvió un cursor de productos.')
            siguiente = self.graphql(PRODUCTOS_SIGUIENTES, id=id_pedido, after=cursor)['order']
            if not siguiente:
                raise ShopifyError('El pedido dejó de estar disponible.')
            items = siguiente['lineItems']
            productos.extend(items['nodes'])
        return pedido, productos, aviso

    def metacampos(self, id_pedido: str) -> tuple[list[dict[str, str]], bool]:
        """Consulta como máximo 100 metacampos; no incluye el registro interno de entregas."""
        campos: list[dict[str, str]] = []
        cursor: str | None = None
        for _ in range(2):
            pedido = self.graphql(METACAMPOS, id=id_pedido, after=cursor)['order']
            if not pedido:
                return campos, False
            conexion = pedido['metafields']
            for campo in conexion['nodes']:
                if (campo['namespace'] == self.tienda.namespace_entrega
                        and campo['key'] == 'registro_entrega'):
                    continue
                valor = campo.get('value')
                if not isinstance(valor, str) or not valor.strip():
                    continue
                definicion = campo.get('definition') or {}
                campos.append({
                    'nombre': definicion.get('name') or f"{campo['namespace']}.{campo['key']}",
                    'valor': valor[:2000],
                    'tipo': campo.get('type') or '',
                })
            pagina = conexion['pageInfo']
            if not pagina['hasNextPage']:
                return campos, False
            cursor = pagina['endCursor']
            if not cursor:
                raise ShopifyError('Shopify no devolvió un cursor de metacampos.')
        return campos, True

    def direccion(self, id_pedido: str) -> dict | None:
        return self.graphql(DIRECCION, id=id_pedido)['order']

    def actualizar_direccion(self, pedido: dict, cambios: dict[str, str]) -> None:
        actual = pedido.get('shippingAddress')
        if pedido.get('cancelledAt') or not actual:
            raise ShopifyError('No se puede editar la dirección de este pedido.')
        campos = ('firstName', 'lastName', 'company', 'phone', 'provinceCode', 'zip')
        direccion = {campo: actual[campo] for campo in campos if actual.get(campo) is not None}
        if actual.get('countryCodeV2'):
            direccion['countryCode'] = actual['countryCodeV2']
        direccion.update(cambios)
        resultado = self.graphql(CAMBIAR_DIRECCION, input={'id': pedido['id'], 'shippingAddress': direccion})['orderUpdate']
        if resultado.get('userErrors') or (resultado.get('order') or {}).get('id') != pedido['id']:
            raise ShopifyError('Shopify no confirmó la dirección. Revísala antes de reintentar.')

    def entregas(self, id_pedido: str) -> list[dict]:
        pedido = self.graphql(ENTREGAS, id=id_pedido)['order']
        return filas_entrega(pedido) if pedido else []

    def registro(self, id_pedido: str) -> tuple[dict, str | None]:
        pedido = self.graphql(REGISTRO, id=id_pedido, namespace=self.tienda.namespace_entrega)['order']
        if not pedido:
            raise ShopifyError('Pedido no encontrado.')
        campo = pedido['metafield']
        if not campo:
            return {}, None
        try:
            registros = json.loads(campo['value'])
        except (ValueError, TypeError) as exc:
            raise ShopifyError('El registro de entrega no es válido; revísalo en Shopify.') from exc
        if not isinstance(registros, dict) or not all(isinstance(item, dict) for item in registros.values()):
            raise ShopifyError('El registro de entrega no es válido; revísalo en Shopify.')
        return registros, campo['compareDigest']

    def guardar_registro(self, id_pedido: str, destino: str, datos: dict) -> None:
        registros, digest = self.registro(id_pedido)
        if destino in registros:
            raise ShopifyError('Esta entrega ya tiene datos registrados.')
        registros[destino] = datos
        resultado = self.graphql(GUARDAR_REGISTRO, metafields=[{
            'ownerId': id_pedido, 'namespace': self.tienda.namespace_entrega,
            'key': 'registro_entrega', 'type': 'json', 'compareDigest': digest,
            'value': json.dumps(registros, ensure_ascii=False),
        }])['metafieldsSet']
        if resultado.get('userErrors') != [] or not resultado.get('metafields'):
            raise ShopifyError('No se confirmó el registro. Revisa Shopify antes de reintentar.')

    def cambiar_entrega(self, id_pedido: str, accion: str, destino: str) -> None:
        if not any(f.get('accion') == accion and f.get('destino') == destino for f in self.entregas(id_pedido)):
            raise ShopifyError('La acción ya no está disponible para este pedido.')
        items = [{'fulfillmentOrderId': destino}]
        if accion == 'retiro_listo':
            query, key, variables = RETIRO_LISTO, 'fulfillmentOrderLineItemsPreparedForPickup', {
                'input': {'lineItemsByFulfillmentOrder': items},
            }
        elif accion == 'retiro_completado':
            query, key, variables = RETIRO_COMPLETADO, 'fulfillmentCreate', {
                'fulfillment': {'lineItemsByFulfillmentOrder': items, 'notifyCustomer': False},
            }
        else:
            query, key, variables = ENTREGADO, 'fulfillmentEventCreate', {
                'fulfillmentEvent': {'fulfillmentId': destino, 'status': 'DELIVERED'},
            }
        resultado = self.graphql(query, **variables).get(key)
        if not resultado or resultado.get('userErrors') != []:
            raise ShopifyError('Shopify no confirmó el cambio; revisa el estado antes de reintentar.')
        if accion == 'retiro_completado' and not (resultado.get('fulfillment') or {}).get('id'):
            raise ShopifyError('Shopify no confirmó el retiro.')
        if accion == 'entregado' and not (resultado.get('fulfillmentEvent') or {}).get('id'):
            raise ShopifyError('Shopify no confirmó la entrega.')

    def registrar_entrega(self, id_pedido: str, accion: str, destino: str, datos: dict) -> None:
        filas = self.entregas(id_pedido)
        if accion == 'solo_registro':
            if not any(f.get('completa') and f.get('destino') == destino for f in filas):
                raise ShopifyError('Solo se pueden agregar datos a una entrega completada.')
        else:
            registros, _ = self.registro(id_pedido)
            if destino in registros:
                raise ShopifyError('Esta entrega ya tiene datos registrados.')
            self.cambiar_entrega(id_pedido, accion, destino)
        try:
            self.guardar_registro(id_pedido, destino, datos)
        except ShopifyError as exc:
            if accion == 'solo_registro':
                raise
            raise ShopifyError('El estado cambió, pero faltó guardar el registro. Usa «Agregar datos» sin repetir la entrega.') from exc
