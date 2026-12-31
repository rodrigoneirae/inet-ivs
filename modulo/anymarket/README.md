# Configuración comercial de canales I-NET

## Resumen logístico ecommerce

`/ecommerce/resumen-logistico/` consulta atenciones emitidas directamente en
`dbo.ATECLIEN` de I-NET, identificadas por `AteRefKey LIKE 'ANYMARKET-%'`,
con `AteNum`, `AteNumFel` y tipo SII válidos. Filtra por fecha de atención
(`AteFchAte`), máximo 93 días; pagina de 20 en 20 y permite exportar la página
actual a XLSX. El listado informa el total para mostrar botones de páginas
numeradas. El canal se obtiene del pedido local identificado por la referencia
`ANYMARKET-<id>`; si falta el pedido, los prefijos inequívocos `Y_` y `W_` de la OC
permiten identificar Yaku y Wens. Antes del prefijo, se consulta `ATECLIEN.AteCoVCod`
y se compara con las condiciones de venta explícitas de canales activos: solo se
asigna un canal si el código es único y diferente de la condición general. No se
supone que `P_` sea PortoMenaje porque es también el prefijo por defecto de otras
tiendas Shopify. El listado muestra número de atención
y folio SII; la dirección conserva íntegra `AteObsDos`. La columna Despacho
muestra «Retiro en tienda» si I-NET indica ese estado o la observación contiene
«Pedro Fontova 6350»; en otro caso muestra «Normal». No presenta ciudad ni
comuna por separado. La URL UUID del PDF revalida la atención y sirve
el DTE indexado en línea con el permiso del resumen.

La fecha de ruta y la nota de crédito del sistema Lanix/SAT anterior **no**
están disponibles en esta consulta I-NET; tampoco se presentan como datos
supuestos. Tras migrar, ejecutar `python manage.py configurar_perfiles` para
asignar `anymarket.ver_resumen_logistico` a los perfiles ecommerce.

La creación manual desde el listado permite pedidos cuyo estado AnyMarket ya no
sea `PAID_WAITING_SHIP` (por ejemplo, por desfase de sincronización o problemas
de conexión), siempre que no estén cancelados y que sus pagos, importes y
configuración comercial pasen las validaciones habituales. Requiere el permiso
`anymarket.change_pedido`; nunca reenvía un documento creado o en revisión.
La emisión automática sigue limitada a `PAID_WAITING_SHIP`.

**Diagnóstico de pedidos pendientes:** ejecutar
`python manage.py diagnosticar_emision_inet NUMERO_OC` en el contenedor para
verificar, sin modificar datos ni enviar nada a I-NET, el estado, la fecha de
activación, el tipo de documento interpretado, las banderas de elegibilidad,
reservas e intentos. Si el número se repite entre canales, usar
`python manage.py diagnosticar_emision_inet --uuid UUID_PUBLICO`. Una reserva
o intento previo requiere revisión antes de considerar otra emisión: nunca
reactivarlo ni reenviarlo automáticamente.

**Despacho y cliente:** `INET_PRODUCTO_DESPACHO` define el producto general
de flete (por defecto `8030001`); cada canal activo puede reemplazarlo.
Solo se añade una línea cuando `freight` es mayor que cero. El campo
**Cliente para boletas (y pedidos)** ofrece tres modalidades por canal:
**Actual** usa `66666666` para boletas y el cliente general para pedidos;
**Genérico** usa `66666666` (RUT `66666666-6`, sin DV en `ClienteCodigo`)
para boletas y pedidos; **Comprador por API** exige RUT y nombre, giro,
dirección, comuna y ciudad, y los envía a WSComercial sin consulta previa.
Las boletas con cliente genérico comprueban su existencia antes del envío.
**Las facturas siempre usan Comprador por API**, incluso en canales con
opción Actual o Genérico; no se consulta previamente el maestro. I-NET
decide si crea o actualiza al recibir el documento. No existe una llamada
separada de alta de clientes ni se garantiza la creación: revisar la
respuesta de I-NET antes de operar en producción.
Los canales inactivos o no configurados conservan el modo **Actual** y el
producto general. Aplicar `python manage.py migrate anymarket` para la
migración aditiva `0011_configuracioncanalinet_cliente_despacho`.

En **Configuración → Configuración por canal → Administrar** se pueden crear o
 editar valores de **lista de precios**, **condición de venta**, **forma de pago** y **vendedor** para cada código original
`marketPlace` de AnyMarket (por ejemplo `shopify`, no su nombre de presentación).
Los códigos se normalizan sin distinguir mayúsculas y no se permiten duplicados.
 La lista debe estar entre 1 y 9999; condición de venta y forma de pago entre 0 y 9999.
Las listas de precios y formas de pago muestran selectores con código y nombre consultados en SQL Server:
`dbo.LISTPREC` (`LisCod`, `LisNom`) y `dbo.TIPCANCE` (`TCcCod`, `TCcNom`),
 excluyendo cancelaciones marcadas como inactivas (`TccInacti`). La condición
 de venta se consulta por separado en `dbo.CONDVENT` (`CoVCod`, `CoVNom`);
 no se usa para `RDCodigo`. La cuenta de lectura de `sqlserver` debe tener
 acceso a los tres maestros.
Las listas mostradas no certifican vigencia por fecha ni compatibilidad comercial.
Si falla la consulta o un código ya no aparece, se informa en pantalla y se conserva
el valor general/guardado, sin reemplazarlo por otra opción automáticamente.

**Forma de pago CUPÓN:** opción adicional por canal, inicialmente vacía. En
Falabella y Mercado Libre, cuando el valor bruto de los ítems más el flete
supera el total pagado exactamente por los descuentos informados, la atención
usa líneas y conceptos por el importe bruto. La recaudación contiene dos
detalles: el pago aprobado con la forma principal y la diferencia con el
código CUPÓN configurado; ambos suman `RETotalRecaudacion` y el total bruto
del documento. Se ignoran pagos rechazados al conciliar. En Falabella el
descuento suele venir en cada ítem (`gross - total = discount`); en Mercado
Libre puede venir en `discount` del pedido. Si falta CUPÓN, la forma coincide con
la principal, o las cifras no concilian, no se contacta WSComercial. El
código debe existir en `TIPCANCE` y ser válido para recaudar sin datos
adicionales: **aún no existe en el maestro consultado**. La integración no
lo crea. Esta opción no altera documentos ya enviados ni pedidos comerciales.
Aplicar la migración aditiva `0013_configuracioncanalinet_forma_pago_cupon`
antes de desplegar la configuración.

El vendedor es opcional: vacío usa `INET_PEDIDO_VENDEDOR`, también para las
configuraciones existentes. El selector consulta vendedores activos (`VenEst='A'`)
de `dbo.VENDORES`, tipo 1 y secuencia 0, con nombres de `dbo.ANACTA` enlazados
por tipo, código y secuencia. La cuenta SQL necesita lectura en esas tablas.
El código de hasta 12 dígitos se aplica a `Facturacion.Vendedor` en pedidos,
boletas y facturas; `VendedorSec` permanece en 0. No se muestran otras secuencias.
Aplicar `python manage.py migrate anymarket` para la migración aditiva
`0008_configuracioncanalinet_vendedor` antes de desplegar la nueva versión.

**Tipo doc. para boleta** y **Tipo doc. para factura** son opcionales (códigos
de 1 a 999). Tienen prioridad sobre `ReglaDocumentoInet` cuando el canal está
activo. Vacíos conservan la búsqueda de regla activa por canal y luego general.
No alteran la interpretación de `invoiceRequired` ni el tipo de pedido comercial.
Los selectores leen `dbo.TIPDOC`: documentos vigentes (`DocEst=1`) con código
SII 39 (boleta) o 33 (factura). No se ofrecen exentos porque la integración actual
calcula IVA. La cuenta SQL requiere lectura de `TIPDOC`. Se mantienen los
códigos guardados ausentes del catálogo y la validación de rango en el servidor;
guardar no certifica compatibilidad ni vigencia en el ERP.
Aplicar también la migración aditiva `0009_configuracioncanalinet_documentos`.

**Boleta si falta tipo:** opción desactivada por defecto por canal. Si el
pedido no contiene `invoiceRequired` ni `invoice_required`, la venta se
prepara como boleta con las reglas y el cliente de boleta del canal. Una
factura o boleta explícita se respeta; un indicador inválido o contradictorio
queda por confirmar. Fulfillment sigue sin generar documento. Se aplica
también al seleccionar pedidos nuevos para emisión automática, no reabre
pedidos históricos ya importados ni modifica documentos existentes. En el
listado se señala «Boleta (por canal)» para distinguir la decisión del dato
de origen. Ningún canal se activa automáticamente; configurar cada uno
después de aplicar la migración `0014_configuracioncanalinet_boleta_si_falta_tipo`.

**Bodega de salida** es opcional. Al elegirla, el servidor obtiene y guarda su
sucursal desde `BODEGAS.BodSucCod`; no acepta una sucursal enviada por el navegador.
Comprueba que exista la bodega, exista la lista de precios y que la sucursal
de la lista (`LISTPREC.SucCod`) sea la de la bodega o no esté restringida
(`0`/NULL). Si el ERP no responde o los maestros son incompatibles, no guarda.
Vacío conserva `INET_PEDIDO_BODEGA` e `INET_PEDIDO_SUCURSAL`; no corrige
automáticamente valores generales inválidos. Se usa en pedidos, boletas y facturas.
La cuenta SQL requiere lectura de `BODEGAS`. Aplicar la migración aditiva
`0010_configuracioncanalinet_bodega`. No se modifican los maestros externos.

## Datos del cliente para crear la atención

Según *Documentos Comerciales*, página 8 (§4.1.1):

| Campo `Encabezado.Cliente` | Formato / máximo | Origen AnyMarket |
| --- | --- | --- |
| `ClienteCodigo` | RUT sin DV ni formato, hasta 12 dígitos | Factura: `metadata.buyerDNI`, `buyer.document` o `billingAddress.shipmentUserDocument`. Boleta: `66666666` o RUT del comprador según el canal. Pedido: `INET_PEDIDO_CLIENTE`, `66666666` o RUT del comprador según el canal. |
| `ClienteSecuencia` | Obligatorio; 0 por defecto | 0 |
| `ClienteNombre` | 100 caracteres | `metadata.razon`, `buyer.name` o `shipmentUserName` de la dirección |
| `ClienteDireccion` | 70 caracteres | `billingAddress.address` o `street` |
| `ClienteComuna` | 15 caracteres | `billingAddress.neighborhood` o `city` |
| `ClienteCiudad` | 40 caracteres | `billingAddress.city` |
| `ClienteGiro` | 80 caracteres | `metadata.giro`, `metadata.economicActivity` o `buyer.economicActivity` |
| `ClienteEmail` | 40 caracteres | `buyer.email`, si es válido |
| `ClienteTelefono` | 10 caracteres | `buyer.phone` o `phone` de la dirección. Si falta o supera el límite, facturas y modo comprador por API envían el marcador `000000000` (no es un teléfono de contacto real); boletas/pedidos con cliente genérico conservan el comportamiento previo. |

Los datos descriptivos disponibles ahora se incluyen también en boletas y pedidos.
Si falta por completo `billingAddress`, boletas/pedidos pueden usar `shippingAddress`.
En facturas se exigen nombre/razón social, giro y dirección, además del
formato de RUT. Si el giro excede 80 caracteres, se normalizan los espacios y
se abrevia con `...` para I-NET; el valor original permanece en `Pedido.datos`.
No se inventan datos ni se truncan los nombres excedidos.
En boletas con opción Actual o Genérico, se comprueba que el cliente genérico
exista antes de contactar WSComercial. En opción API no hay comprobación previa.
La recaudación conserva el mismo código y secuencia de cliente del documento.
En boletas genéricas ambos códigos son `66666666`, secuencia `0`; ese cliente
debe existir en I-NET, o se bloquea el envío.

Para **facturas**, se envía el RUT del comprador y los datos completos a
WSComercial sin consultar antes `CLIENTD`, cualquiera sea el modo del canal.
Si I-NET rechaza el documento, se conserva el error para revisión y reintento
manual. No se reenvía por sí solo.
En documentos de precio bruto, las líneas informan precio bruto, precio neto e
IVA con la precisión requerida por WSComercial. El concepto 170 suma el IVA
informado en cada línea y redondea una sola vez a pesos; los conceptos 100 y
160 son el total bruto menos ese IVA para conservar el total 200. En el límite
de medio peso, se intenta ajustar como máximo un centavo del precio bruto
unitario de una línea, sin modificar su total ni el IVA informado, para que
la suma de netos de las líneas redondeada también coincida con 100. Si no
existe tal ajuste, se bloquea el envío para revisión. I-NET valida
el precio neto unitario desde el precio bruto a cuatro decimales y calcula
el IVA de la línea desde ese neto y la cantidad; esos redondeos independientes
pueden diferir en un centavo de `TotalLinea`. Si la diferencia supera un
centavo se detiene el envío antes del WS. Un rechazo anterior requiere revisión
y reintento manual, nunca reenvío automático.
No se registra información personal en logs; los mensajes enviados se conservan cifrados.

Los próximos envíos también incluyen un resumen en
`Encabezado.Referencias.ObservacionUno` y `ObservacionDos` (manual, páginas 6–7).
Sin dirección de entrega, la prioridad es RUT del comprador disponible, nombre,
dirección de facturación, comuna, ciudad y giro. Cada campo admite 80 caracteres:
el resumen se distribuye en ambos y, si supera 160, termina con `…`.
Correo y teléfono solo se agregan a `ObservacionUno` si caben completos;
nunca se envían en `ObservacionDos`. Los campos completos de `Cliente` no se modifican.
Si hay dirección de entrega, `ObservacionUno` reserva prioridad para RUT y nombre,
y `ObservacionDos` contiene hasta 80 caracteres de dirección. Cuando la dirección
supera ese límite, su continuación usa solo el espacio libre de `ObservacionUno`,
antes que correo o teléfono. Si no queda espacio, la dirección se abrevia con `...`
en `ObservacionDos`. La dirección original permanece en los datos del pedido.
No se usa el RUT genérico como si fuera el del comprador. Sin datos descriptivos
ni RUT del comprador no se agregan observaciones. Las observaciones no alteran `ClienteReferencia`,
no se recalculan intentos anteriores ni se reenvían pedidos automáticamente.

 La configuración activa del canal define la lista de precios, la condición de venta y las formas
de pago. El valor general `INET_PEDIDO_LISTA` sigue disponible como
referencia en la pantalla, pero **no autoriza envíos de pedidos sin canal y método
configurados**. No se crean reglas por canal automáticamente ni se deducen
códigos de I-NET del texto recibido en la OC. La lista se aplica al
encabezado comercial y los métodos a los detalles `RDCodigo` de la
 recaudación. La condición va a `Facturacion.CondicionVenta` tanto en pedidos
 como en boletas/facturas; vacío usa `INET_PEDIDO_CONDICION` (incluido el
 código `0`). No cambia importes, moneda ni la
interpretación del tipo de documento solicitado por AnyMarket.

**Tiendas y pagos de las OC:** en Shopify la clave de canal es `accountName`
(`c52434-09` = Yaku, `www-wens-cl` = Wens, `portomenaje` = Portomenaje);
en otros marketplaces se conserva `marketPlace`. Los filtros y exportaciones
de pedidos usan esa misma clave. Para cualquier envío nuevo a I-NET, tanto
pedido comercial como boleta/factura, se requiere una configuración activa
de la tienda y un código I-NET en `formas_pago` para **cada** método
`payments[].method` vigente en la OC, incluido Mercado Libre.
`INET_RECAUDACION_FORMA_PAGO` y el antiguo campo `forma_pago` del canal
se conservan por compatibilidad, pero no sustituyen métodos sin
correspondencia.
Los pagos deben sumar `total`; pagos rechazados/cancelados no se envían y
estados no confirmados bloquean el envío. Una venta con varios pagos genera
un detalle de recaudación por cada uno. Las tiendas Shopify previamente
agrupadas bajo `SHOPIFY` deben configurarse por separado antes de reanudar
emisiones, incluyendo los métodos reales observados; no se migran códigos
de forma automática. Aplicar la migración aditiva `0015` tras `0013` y
`0014`; los pedidos pendientes con correspondencias ausentes se registran
como error y pueden reintentarse manualmente tras configurar el canal.

**Mercado Libre:** cada método confirmado exige su correspondencia en
`formas_pago`; todos deben compartir el mismo código I-NET. Sus importes
se concilian y agrupan en una sola línea de recaudación. Los descuentos
siguen siendo una línea adicional con `forma_pago_cupon`, igual que en
Falabella. La interfaz ofrece un único selector que asigna el código a
todos los métodos observados al guardar; no se infiere automáticamente
del campo heredado `forma_pago`. Las configuraciones existentes deben completar los métodos
observados antes de reanudar los envíos. Con el código 1 (Efectivo) I-NET exige importes divisibles por
10: la integración bloquea antes del WS las OC incompatibles, sin redondear
ni alterar pagos o descuentos. Una configuración de CUPÓN como Cheque,
Redondeo o Transferencia no transforma el descuento en ese medio de pago;
el código adecuado debe definirse en el maestro de I-NET.

Los pagos de Mercado Libre y Falabella se tratan como tarjeta de crédito
(TC): las líneas principales envían el número de `marketPlaceNumber` como
`RDReferencia`. En Shopify se usa la OC como referencia para todos los
métodos excepto el método literal `TR` (sin distinguir mayúsculas), que
se trata como transferencia y conserva la referencia vacía. Los códigos
I-NET concretos se seleccionan por canal/método en la configuración; no
se fijan como constantes en el envío ni se infieren del nombre del maestro.
I-NET define `RDReferencia` como numérico de hasta 16 dígitos: una OC
ausente, no numérica o demasiado larga bloquea el envío antes del WS
cuando se requiere referencia. La línea CUPÓN conserva `RDReferencia`
vacío; el número de OC no se reutiliza como referencia del descuento.
Esta regla no modifica configuraciones guardadas ni reintenta pedidos.

Los cambios afectan solamente la preparación de próximos envíos, incluidos futuros
reintentos manuales permitidos. Las solicitudes y respuestas históricas cifradas
no se recalculan ni se modifican. Guardar configuración **no envía documentos** y
no consulta ni certifica la vigencia/compatibilidad de los códigos en el ERP.
En particular, mantener lista 1 no corrige por sí solo un documento no vigente.

## Referencia y orden de compra de todos los canales

Los envíos nuevos de todos los canales incluyen `marketPlaceNumber` en
`Encabezado.Referencias.NroOrdenCompra` (máximo 15 caracteres). Para
`SHOPIFY`, se usa el prefijo `P_` para PORTOMENAJE, `Y_` para YAKU y `W_`
para WENS si la OC tiene hasta 13 caracteres; en los otros casos se usan
los últimos 15 caracteres de la OC. Cuando tiene 16, el valor completo se escribe al inicio de
`ObservacionUno`, además de `RDReferencia` para los pagos que lo admiten.
Los pagos `TR` de Shopify y la línea CUPÓN mantienen `RDReferencia` vacía.
`ClienteReferencia` conserva `ANYMARKET-<id interno>` para preservar la
deduplicación de I-NET. Una OC ausente, inválida o de más de 16 caracteres
bloquea el envío antes del WS; no se modifican documentos ya emitidos
ni solicitudes históricas.

## Despliegue y permisos

- La emisión automática usa `ANYMARKET_AUTO_DOCUMENTOS_ENABLED` (predeterminado
  `false`) y `ANYMARKET_AUTO_DOCUMENTOS_DESDE` con fecha ISO 8601 y zona horaria;
  requiere `ANYMARKET_ENABLED=true`. Aplicar la migración `0012` antes de
  activarla. No toma pedidos ya guardados ni creados antes de la fecha indicada.
  Una vez enviado un pedido, nunca se reintenta automáticamente, incluso ante
  un rechazo o una interrupción; revisar en I-NET antes de reintentar manualmente.
- En `/configuracion/` → **Control de tareas**, los superusuarios pueden
  pausar por separado la obtención (incluida la reconciliación) y la
  creación automática en I-NET (incluidos los reintentos), y elegir la fecha
  local inicial de pedidos (`ANYMARKET_TIME_ZONE`). La fecha predeterminada es
  27/10/2026; no se aceptan fechas anteriores ni futuras. Un cambio de fecha
  hacia adelante omite pedidos anteriores, pero no reinicia ni retrocede el
  cursor ya procesado. Para recuperar historia se necesita una operación
  explícita de backfill; esta pantalla no la realiza. Una pausa no revoca
  emisiones ni peticiones HTTP ya iniciadas, y no impide la creación manual de
  documentos. Las variables de entorno `ANYMARKET_ENABLED` y
  `ANYMARKET_AUTO_DOCUMENTOS_ENABLED` siguen siendo requisitos para que Beat
  programe las tareas; el panel no puede habilitar tareas desactivadas en el
  servidor. Aplicar `python manage.py migrate anymarket` (migración aditiva
  `0018`) y reiniciar web y workers antes de usar este control.
- Para documentos que quedaron en `revision` tras una respuesta perdida, ejecutar
  `python manage.py conciliar_documentos_inet` para previsualizar coincidencias
  en SQL Server. Con `--aplicar` confirma únicamente una atención existente
  cuya referencia y OC coinciden, y guarda su número y tipo en el pedido.
  `--uuid <uuid>` limita el alcance a un pedido. No reenvía documentos ni
  sobrescribe el intento incierto: añade un evento de conciliación al historial.
  Sin coincidencia única o sin conexión a SQL Server, no modifica el pedido.
  En el listado, los usuarios con permiso `anymarket.change_pedido` pueden
  pulsar **Conciliar** junto a un pedido en revisión: ejecuta la misma
  comprobación para ese pedido mediante `POST /api/v1/pedidos/<uuid>/inet/conciliar/`
  (con sesión y CSRF). No es una tarea programada ni un reenvío.
- El listado consulta en una sola lectura por página `dbo.ATECLIEN` para mostrar
  el **Folio SII** (`AteNum`) actual de cada atención creada. Comprueba
  referencia, OC, tipo y número de atención antes de asociarlo. Muestra `0`
  cuando la atención aún no tiene folio, y «No disponible» si la consulta falla
  o la coincidencia no es inequívoca. Requiere acceso SQL Server de lectura;
  no modifica `Pedido`, no almacena folios ni envía documentos.
- Ejecutar `python manage.py migrate anymarket` (migración aditiva
  `0007_configuracioncanalinet`: nueva tabla; no modifica pedidos existentes).
- Aplicar la migración aditiva `0019_configuracioncanalinet_condicion_venta`
  antes de habilitar el selector; las configuraciones existentes conservan
  la condición general hasta que se elija una específica.
- El permiso específico es `anymarket.administrar_canales_inet`. No se concede por
  tener permiso de enviar pedidos. Puede asignarse desde los perfiles de usuario;
  los superusuarios ya lo tienen. El comando `configurar_perfiles` lo incluye en
  el perfil Administrador (ese comando restablece el conjunto operativo del grupo).
- `GET /api/v1/configuracion/canales-inet/`: listado paginado de 50 configuraciones,
  valores generales y sugerencias de canales observados.
- `POST /api/v1/configuracion/canales-inet/`: crear.
- `POST /api/v1/configuracion/canales-inet/<uuid>/`: editar o desactivar.
- Todas las operaciones requieren autenticación y el permiso específico. Las
  escrituras requieren CSRF y validación de servidor; no hay borrado ni URLs con
  identificadores enteros. Se registra el UUID del cambio sin datos de clientes.

Verificar con `python manage.py test modulo.anymarket modulo.acceso`,
`python manage.py check`, `python manage.py makemigrations --check --dry-run`,
`npm test` y compilación/revisión Astro desde `frontend/`.
