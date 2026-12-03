# Cola compatible de pedidos I-NET

Esta aplicación reproduce el intercambio por base de datos de `apps_satventas`.
Incluye consulta y envío individual desde el dashboard; no modifica el envío de AnyMarket.

## Contrato de datos

- `EncPedidoApi`: tabla **`inet_encpedidoapi`**.
- `DetPedidoApi`: tabla **`inet_detpedidoapi`**, FK **`enc_pedido_id`**.
- Se conservan los nombres, tipos y nulabilidad de las columnas históricas,
  incluidos los ID internos enteros. Los enlaces del seguimiento usan un UUID
  público adicional, con valor predeterminado también en PostgreSQL para INSERT SQL.
- Hay una restricción única nueva sobre `(enc_pedido_id, nro_linea)`.
- Los importes históricos siguen siendo FloatField por compatibilidad; la
  validación utiliza Decimal y rechaza valores no finitos y totales inconsistentes.
- No se migran automáticamente datos del proyecto anterior ni se cambian sus tablas.
  La migración crea tablas en la base principal de este proyecto. Si ya existen
  tablas con esos nombres, detenerse y evaluar una migración de adopción antes de aplicar.
- El paquete Python nuevo es `modulo.pedidos_inet.models`; los imports del proyecto
  anterior no se conservan. El contrato compatible es el de las tablas/campos.

El productor debe insertar encabezado y **todos** los detalles dentro de una sola
transacción y hacer COMMIT al terminar. El encabezado debe quedar en `P` solo
cuando esté completo. Una fila sin detalles se marca como error, no se envía.
Si necesita varias transacciones, preparar en `R` y publicar con `P` al finalizar.
No insertar más líneas ni modificar un documento una vez publicado.

Un INSERT SQL debe especificar las columnas; los defaults históricos de Django
no se convierten todos en defaults SQL. Las columnas históricas opcionales pueden
ser NULL; el traductor usa los defaults del modelo cuando corresponda. Los campos
nuevos obligatorios sí tienen defaults SQL. No escribir UUID de otros documentos.

Estados: `P` pendiente, `PR` procesando, `E` enviado, `ER` error de validación/rechazo,
`RV` resultado incierto; se conservan `R` y `RS` como estados retenidos no procesables.
El resultado se escribe en `api_documento_*`; los detalles pasan a `E` al confirmar
el documento. Las solicitudes y respuestas se guardan cifradas, sin token SSI,
en `solicitud_cifrada` y `respuesta_cifrada`. Las columnas antiguas `api_json` y
`api_json_response` se conservan pero no se rellenan con datos personales/tokens.
Conservar `DJANGO_SECRET_KEY`: cambiarla impide descifrar la auditoría histórica.

## Activación controlada

1. Revisar la base de destino y aplicar `python manage.py migrate pedidos_inet`.
2. Configurar los tipos de documento autorizados y activar la cola explícitamente:

   ```dotenv
   PEDIDOS_INET_ENABLED=true
   PEDIDOS_INET_DOCUMENTOS_PERMITIDOS=771
   ```

   `771` es un ejemplo, no una autorización preconfigurada. Confirmar los códigos
   reales de la instalación antes de activarlos. Por defecto la cola está apagada
   y ningún tipo está autorizado. Se valida la existencia del cliente con el
   servicio actual de SQL Server antes del envío a Informat.
3. Reiniciar web, worker y la única instancia de Beat. Beat revisa 20 pendientes
   cada 60 segundos. La tarea es `modulo.pedidos_inet.tasks.procesar_pedidos_inet`.
   No necesita invocarse desde el productor.
4. Asignar al personal autorizado el permiso `pedidos_inet.view_encpedidoapi` y
   `pedidos_inet.view_detpedidoapi`. El seguimiento usa el Django Admin existente,
   en **Cola de pedidos I-NET → pedidos I-NET**, con filtros, búsqueda y detalles.
    El administrador sigue siendo de solo lectura. El dashboard permite consultar
    y enviar documentos individualmente según los permisos descritos abajo.

## Vista web de pedidos y atenciones

En **Pedidos y atenciones** (`/documentos-inet/`) se listan los registros de las
tablas con filtros por búsqueda, operación, código de documento, estado y fecha
de atención. Se pagina en el servidor (20 documentos); el detalle muestra hasta
1000 líneas paginadas y el resultado del último envío. El número interno de
atención se muestra separado del número de documento. La clasificación operativa
es `documento_origen=2` para pedido y `0` para atención comercial directa pendiente.

Se requieren **ambos** permisos `pedidos_inet.view_encpedidoapi` y
`pedidos_inet.view_detpedidoapi` para consultar. Enviar requiere además
`pedidos_inet.change_encpedidoapi`. Se pueden asignar en Configuración → Perfiles;
`configurar_perfiles` incorpora estos permisos al grupo Administrador. No hay
separación por organización en este contrato histórico: estos permisos conceden
acceso operativo global a sus tablas y deben asignarse solo a personal autorizado.

API de sesión, protegida por los mismos permisos y CSRF en la escritura:

- `GET /api/v1/documentos-inet/`: `busqueda`, `origen`, `documento`, `estado`,
  `desde`, `hasta` (`AAAA-MM-DD`) y `pagina`.
- `GET /api/v1/documentos-inet/<uuid>/`: resumen y líneas, sin IDs internos ni
  los JSON históricos o auditoría cifrada.
- `GET /api/v1/documentos-inet/<uuid>/mensajes/`: JSON guardado del último envío.
- `GET /api/v1/documentos-inet/<uuid>/intentos/<uuid_intento>/mensajes/`: JSON de
  un intento concreto, limitado al documento indicado. Ambos requieren también
  `pedidos_inet.change_encpedidoapi`; no aceptan escrituras y no permiten caché.
- `POST /api/v1/documentos-inet/<uuid>/enviar/`: exige `confirmar=true` y
  confirmación previa en la interfaz. No acepta edición de campos comerciales.
- `POST /api/v1/documentos-inet/<uuid>/reintentar/`: exige `confirmar=true`,
  `verificado_en_inet=true` y la `revision_reintento` recibida del servidor.
  Usa los mismos permisos de envío y protección CSRF.

El botón solo aparece si la cola está habilitada, el código está permitido,
la operación es pedido/atención pendiente y no existe evidencia de envío previo.
Reclama `R`, `P` o `ER` directamente bajo bloqueo, sin un estado `P` intermedio;
la ruta normal solo admite `ER` si falló antes de registrar una solicitud externa.
No reenvía `PR`, `E`, `RV`, `RS` ni registros con solicitud, respuesta, número o
atención previos. Los registros retenidos no se publican automáticamente al abrir
la página ni al consultar un detalle. El envío manual exige estado comercial `0`:
no solicita emisión al SII. El servicio de destino sigue dependiendo de la
configuración; la interfaz no garantiza por sí misma que sea un entorno de pruebas.

### Reintentos confirmados e historial

La acción **Reintentar…** se habilita solamente para `ER` con solicitud y respuesta
cifradas legibles, `RespuestaProceso.Tipo=1`, errores conocidos `1`, `2` o `3` y
sin indicios de creación, datos de resultado o referencias duplicadas. Respuestas
incompletas, desconocidas, excepciones `999`, auditoría corrupta, números/atenciones
existentes y resultados inciertos siguen bloqueados. Un error de autenticación
sin respuesta comercial guardada no se presume automáticamente seguro.

Antes de confirmar, el operador debe verificar en I-NET que no se creó el documento
por esa referencia y marcar la casilla correspondiente. La aplicación no dispone
de una consulta automática de conciliación por referencia. Una revisión del rechazo
vinculada a sus mensajes cifrados se comprueba nuevamente bajo bloqueo; el doble clic
o una confirmación vieja no pueden iniciar otro envío, aunque el primero termine
rápidamente en un nuevo rechazo. No hay reintentos automáticos de estos documentos.

La migración `0002_intentoenvioinet` añade el historial por intento, con UUID público,
número secuencial por documento, fechas, usuario solicitante y solicitud/respuesta
cifradas sin tokens. Aplicar `python manage.py migrate pedidos_inet` antes de desplegar
la nueva vista. No cambia las tablas externas ni borra auditoría anterior. Al reintentar
un registro previo sin historial, preserva primero su solicitud/respuesta originales
en un intento marcado **Histórico preservado**; su fecha indica cuándo se archivó,
no la fecha exacta del envío original. Los nuevos envíos registran cada intento antes
de contactar el servicio. No revertir esta migración sin respaldar el historial.

El detalle muestra los errores específicos devueltos y los últimos 20 intentos,
sin exponer los mensajes cifrados, tokens ni identificadores internos. La numeración
`NroLinea` enviada al WS siempre es `1..N` según el orden de `nro_linea` de origen;
conserva los números originales en BD y los muestra por separado de **Línea I-NET**.
No recalcula precios ni cambia productos, cantidades o importes del productor.

### Ver JSON enviado y respuesta

En el detalle, **Ver JSON del último envío / respuesta** muestra las instantáneas
guardadas; en cada entrada del historial, **Ver JSON enviado / respuesta** permite
consultar ese intento concreto. Se cargan solo al pulsar el botón, se presentan
como texto JSON y requieren permisos de consulta y envío, igual que la auditoría
de AnyMarket. No se regeneran los valores a partir del registro actual, por lo
que editar un documento no cambia los mensajes de intentos anteriores.

El detalle se organiza en **Resumen**, **Líneas** e **Historial**, con navegación
por teclado mediante flechas, Inicio y Fin. El JSON abre en un visor independiente
con pestañas **Solicitud / Respuesta**, una sola zona de desplazamiento y la opción
**Ajustar líneas**. Al cerrarlo se conserva el detalle y la pestaña seleccionada.

La solicitud se cifra y confirma en BD **antes** de contactar I-NET. Los nuevos
mensajes incluyen la envoltura `DocumentoComercial`, sin `Seguridad` ni tokens;
la respuesta comercial disponible se cifra tanto en el intento como en el resumen
actual del documento. Para mensajes antiguos guardados sin envoltura, el visor
la añade únicamente para presentación y lo indica, sin modificar su cifrado ni
los valores guardados. Los reintentos conservan ambas instantáneas anteriores.

Si no se recibió una respuesta, se muestra **No disponible**, no se inventa un
JSON de respuesta. Si el cifrado está corrupto o cambió `DJANGO_SECRET_KEY`, se
informa que no puede leerse. Los mensajes contienen datos personales del cliente:
no compartirlos sin autorización, proteger claves y respaldos y definir retención.
Las credenciales no se muestran ni se registran en logs.

La interfaz de documento reproduce Referencias, Cliente, ClienteAdicional,
DescuentosyRecargos, Facturacion, Pedido, Despacho, Detalle y Totales del proyecto
anterior. Se corrige el mapeo antiguo de DYRDesctoUnoPorcentaje/Monto y se respeta
`cliente_referencia` (si no se proporciona, se usa `COLA-<uuid>` estable).
El detalle usa importes netos: su suma debe coincidir con el concepto 100;
el concepto 160 representa el neto final después de descuentos/recargos y su suma
con el IVA (170) debe coincidir con el total (200), con tolerancia de un peso.
Si un documento utiliza otros impuestos o una estructura de cálculo diferente,
adaptar y probar esa validación antes de autorizar su tipo en esta cola.

Ejemplo de publicación con el ORM (los códigos son ilustrativos y deben corresponder
a la configuración real del cliente, producto y documento):

```python
from datetime import date

from django.db import transaction

from modulo.pedidos_inet.models import DetPedidoApi, EncPedidoApi

with transaction.atomic():
    encabezado = EncPedidoApi.objects.create(
        documento_a_generar=771,
        cliente_codigo='12345678', cliente_secuencia=0,
        cliente_referencia='MI-SISTEMA-OC-UNICA',
        fecha_emision=date.today(), fecha_atencion=date.today(),
        bodega_salida='10', vendedor='CODIGO_VENDEDOR', condicion_venta='0',
        concepto_codigo_100=1000, concepto_codigo_160=1000,
        concepto_codigo_170=190, concepto_codigo_200=1190,
        estado_envio='P',
    )
    DetPedidoApi.objects.create(
        enc_pedido=encabezado, nro_linea=1, producto_ventas='SKU_REAL',
        cantidad=2, precio_lista=500, precio_neto=500, total_linea=1000,
    )
```

No ejecutar este ejemplo contra la base real con la cola activa salvo que se quiera
crear efectivamente ese documento. Una aplicación externa puede conservar sus modelos
anteriores apuntando estas tablas a la nueva conexión; debe respetar la transacción,
las validaciones y los estados adicionales descritos arriba.

## Muestra de desarrollo desde apps_satventas

El comando `importar_pruebas_satventas` lee el origen PostgreSQL con una
transacción de solo lectura. Configurar `APPDB`, `APPUSER`, `APPPASSWORD`,
`APPHOST` y `APPPORT` en el entorno o en `.env.dev` (ignorado por Git).
No pasar la contraseña como argumento ni registrar la conexión.

```bash
python manage.py importar_pruebas_satventas --limite 10
python manage.py importar_pruebas_satventas --limite 10 --aplicar --confirmar-desarrollo
```

Para importar únicamente el tipo **771**, añadir `--documento 771` a cualquiera
de los dos comandos. El filtro se aplica en la consulta de origen para ambos
valores de `documento_origen`; no convierte otros códigos en 771 ni cambia
pedidos por atenciones.

La primera ejecución solo simula. La segunda escribe en la conexión `default`;
confirmar previamente que `.env.dev` apunta a la base de desarrollo. Se exige
`DEBUG=True`, pero eso no sustituye comprobar el destino. No ejecuta migraciones.
Busca una muestra alternada de `documento_origen=0` (atención directa pendiente,
según la convención operativa de esta integración) y `2` (pedido), hasta el límite
total; revisa como máximo diez veces ese límite por tipo. Omite registros ya
importados, sin detalles, con más de 1000 líneas o números de línea repetidos.
Puede devolver menos documentos si no encuentra suficientes candidatos.

Conserva productos, importes, fechas y códigos comerciales, pero reemplaza la
identidad del cliente y elimina vendedores, direcciones, textos libres, usuario,
referencias documentales e historial de envío. **No es una copia íntegra ni una
migración histórica**. Cada copia recibe UUID determinista nuevo y referencia
`PRUEBA-<uuid>`, para no duplicarla al repetir la selección sobre el mismo origen.
Tanto encabezado como detalles quedan en **`R`**, y el estado comercial queda
pendiente (`0`), sin folio anterior, tokens ni solicitudes/respuestas antiguas.
La escritura del lote es atómica. No llama a Informat ni programa envíos.

El cliente anonimizado (`0`) no está preparado para enviar: antes de cualquier
prueba externa deben asignarse un cliente y vendedores del entorno de pruebas,
revisar fechas, códigos, importes y reglas, y autorizar expresamente su publicación.
No publicar estas copias contra Informat productivo ni enviarlas al SII.

### Datos comerciales completos (solo desarrollo autorizado)

Si los maestros de cliente y vendedores ya existen en I-NET **de pruebas**, se
puede conservar la identidad y todos los campos comerciales disponibles del
contrato usando `--datos-completos`. Este modo contiene datos personales: no
exportarlos, incorporarlos al repositorio ni utilizarlos como fixtures de tests.

```bash
python manage.py importar_pruebas_satventas --documento 771 --limite 10 --datos-completos
python manage.py importar_pruebas_satventas --documento 771 --limite 10 --datos-completos --aplicar --confirmar-desarrollo
```

Actualiza las copias con el mismo UUID de importación, reemplazando su detalle
de forma atómica, en lugar de duplicarlas. Solo permite actualizar copias en
`R` sin solicitud, respuesta ni número/atención de envío previo; de lo contrario
cancela el lote. Conserva UUID y referencia `PRUEBA-<uuid>`, estado retenido `R`
y estado comercial pendiente `0`. No copia notificaciones, identificadores
internos del origen, tokens, `api_json`, respuestas ni resultados históricos.
No envía a Informat. La validación comercial del origen no sustituye la revisión
de compatibilidad con el entorno de pruebas.

## Concurrencia y fallos

La reclamación se hace con `select_for_update` y se confirma antes del HTTP.
Una segunda tarea no envía de nuevo el mismo registro. No hay autoretry del envío.
Un procesamiento que permanezca en `PR` más de diez minutos pasa a `RV`, nunca a `P`.
Los registros con número o solicitud previa no se reenvían por la cola automática
aunque alguien cambie su estado a `P`. Solo el reintento manual confirmado descrito
arriba admite un rechazo seguro. Ante un resultado incierto, conciliar por referencia en I-NET:
un timeout no significa que el documento no se haya creado. No borrar la auditoría
ni crear una copia del documento para forzar reintentos sin conciliación.

La idempotencia es por registro de cola: el productor sigue siendo responsable de
no insertar dos encabezados para la misma operación de negocio. No se presupone
que Informat deduplique por ClienteReferencia.

Conceder al productor una cuenta PostgreSQL dedicada y privilegios mínimos sobre
estas tablas y sus secuencias; no acceso a usuarios, sesiones ni tablas de otras
aplicaciones. La escritura directa confía en el productor y no usa permisos web.
No utilizar una cuenta de superusuario. No copiar registros reales a pruebas.
