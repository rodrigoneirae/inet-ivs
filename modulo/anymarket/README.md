# Configuración comercial de canales I-NET

En **Configuración → Configuración por canal → Administrar** se pueden crear o
editar valores de **lista de precios** y **forma de pago** para cada código original
`marketPlace` de AnyMarket (por ejemplo `shopify`, no su nombre de presentación).
Los códigos se normalizan sin distinguir mayúsculas y no se permiten duplicados.
La lista debe estar entre 1 y 9999 y la forma de pago entre 0 y 9999.

La configuración activa del canal tiene prioridad sobre `INET_PEDIDO_LISTA` y
`INET_RECAUDACION_FORMA_PAGO`. Si no existe o se desactiva, se usan esos valores
generales del entorno; la lista general actual es **1**. No se crean reglas por
canal automáticamente ni se deducen formas de pago de los datos del comprador.
La lista se aplica al encabezado comercial; la forma de pago a `RDCodigo` de la
recaudación de boletas/facturas. No cambia `CondicionVenta`, importes, moneda,
ni las reglas de selección del documento (boleta/factura y canal).

Los cambios afectan solamente la preparación de próximos envíos, incluidos futuros
reintentos manuales permitidos. Las solicitudes y respuestas históricas cifradas
no se recalculan ni se modifican. Guardar configuración **no envía documentos** y
no consulta ni certifica la vigencia/compatibilidad de los códigos en el ERP.
En particular, mantener lista 1 no corrige por sí solo un documento no vigente.

## Despliegue y permisos

- Ejecutar `python manage.py migrate anymarket` (migración aditiva
  `0007_configuracioncanalinet`: nueva tabla; no modifica pedidos existentes).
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
