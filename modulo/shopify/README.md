# Pedidos de múltiples tiendas Shopify

La pantalla `/shopify/pedidos/` consulta Shopify en tiempo real. No importa pedidos
históricos de `apps_api`: guarda solo referencias UUID ↔ GID para no exponer IDs
numéricos de Shopify en las URLs. La API no almacena datos personales de pedidos.

## Puesta en marcha

1. Genera una clave con `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` y configura `SHOPIFY_CREDENTIAL_KEY` en **todos** los procesos. Respáldala fuera de la base de datos. No cambies la clave sin recifrar previamente todas las credenciales.
2. Ejecuta `python manage.py migrate` y compila el frontend (`cd frontend && npm run build`). No hace falta exportar ni copiar datos del proyecto anterior.
3. Un superusuario registra cada tienda en **Configuración → Tiendas Shopify** (`/configuracion/?seccion=shopify`): nombre, dominio **exacto** `tienda.myshopify.com`, namespace de entregas y credencial. Para Yaku usa `shopify_yaku`, para Wens `shopify_wens`: **no cambies** ese namespace si ya hay registros de entrega en Shopify. Django Admin permanece como acceso técnico alternativo; ambas pantallas editan las mismas tiendas.
4. Con token de Admin API deja Client ID vacío; con client credentials indica el Client ID hexadecimal y el Client secret como credencial. La contraseña se cifra antes de persistirla, nunca se devuelve en la API ni se muestra en Admin. Instala la app en cada tienda. Activa `read_orders` y acceso a direcciones de clientes; para editar, `write_orders`; para retiro, `write_merchant_managed_fulfillment_orders`; para despacho, `write_fulfillments`.
   En `apps_api` el nombre `YAKY_SHOPIFY_TOKEN` (y `WENS_SHOPIFY_TOKEN`) puede ser engañoso: cuando `YAKY_SHOPIFY`/`WENS_SHOPIFY` contiene un Client ID, el valor `_TOKEN` es el **Client secret**, no un token de Admin API. Conserva el dominio `_STORE` y copia ese secret a «Credencial» sin publicarlo en logs.
5. En «Perfiles de usuario» otorga `shopify.consultar_shopify` para consultas y `shopify.operar_shopify` para cambios. En la ficha de tienda en Configuración asigna los **perfiles/grupos Django** habilitados para consulta y operación. Ambos controles son necesarios; un permiso global no da acceso a otras tiendas. Los superusuarios tienen acceso a todas las tiendas activas. No se eliminan tiendas desde Configuración: desactiva la tienda para conservar referencias y registros.

Los botones de entrega verifican el estado actual en Shopify antes de operar. Registrar
retiro no envía correo; marcar listo para retirar sí puede avisar al cliente.
El detalle consulta y muestra los metacampos no vacíos del pedido (hasta 100, con
aviso si hay más), sin convertirlos en dirección de envío ni guardar sus valores.
El registro interno de entregas se muestra en su sección propia, no como metacampo.
Las entregas se anotan en el metacampo JSON `<namespace>.registro_entrega` con
control de versión (`compareDigest`); si cambia el estado pero falla el registro,
usa «Agregar datos de entrega» sin repetir la acción. Los tokens de acción
caducan tras una hora. Las credenciales solo se usan desde el servidor.

No se configuran tiendas automáticamente ni se copian secretos de `apps_api`.
Las rutas antiguas `/shopify-yaku/pedidos/` y `/shopify-wens/pedidos/` redirigen
al listado nuevo cuando la tienda correspondiente está configurada y autorizada.

Si Configuración o Admin no permiten guardar una tienda, verifica que el contenedor `web`
reciba `SHOPIFY_CREDENTIAL_KEY` desde el `.env` privado de producción. No
imprimas la clave ni el token en logs o capturas. Si la clave se pierde después
de registrar tiendas, sus credenciales cifradas no se podrán recuperar: hay
que volver a ingresarlas con una nueva clave.
