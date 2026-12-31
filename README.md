# inet-ivs

Proyecto Django preparado para ASGI, Channels, Celery, Redis y PostgreSQL. Docker Compose ejecuta Django y Channels en `web`, las tareas en `worker`, el planificador en `beat`, PostgreSQL en `db` y Redis en `redis`.

## Organización de aplicaciones

Las aplicaciones Django se encuentran en `modulo/<aplicacion>/`. La estructura actual, resumida por responsabilidad, es:

```text
modulo/
├── acceso/
│   ├── backends/        # autenticación IVS
│   ├── management/      # comandos de administración
│   ├── models/          # usuario de origen
│   ├── services/        # sincronización de usuarios
│   ├── tasks/           # tareas Celery de acceso
│   ├── tests/
│   ├── urls/            # rutas de sesión
│   └── views/           # API de sesión
├── anymarket/
│   ├── forms/           # filtros de pedidos
│   ├── models/          # pedidos, intentos, reglas y sincronización
│   ├── services/        # sincronización, I-NET, importes y auditoría
│   ├── tasks/           # tareas Celery de pedidos
│   ├── tests/
│   ├── urls/            # rutas de pedidos y API
│   └── views/           # vistas y API de pedidos
└── informat/
    ├── docs/
    ├── models/          # consulta de stock y productos I-NET
    ├── services/        # clientes, comercial, stock y tokens
    ├── tests/
    ├── urls/
    └── views/           # API de stock y catálogo
```

Cada aplicación conserva `apps.py` y `migrations/`; AnyMarket también conserva `admin.py`. Dentro de cada carpeta se usan archivos descriptivos por responsabilidad. Las carpetas Python contienen `__init__.py`: en particular, `models/__init__.py` exporta los modelos para que Django los descubra y `backends/__init__.py` exporta `IVSBackend` para la ruta configurada en Django.

Celery descubre el paquete `tasks` de cada aplicación. Su `__init__.py` importa las tareas definidas en `tasks/tasks.py`, que declaran nombres explícitos compatibles con Celery Beat y los mensajes existentes. Al añadir una tarea, impórtala en el `__init__.py` y utiliza un nombre estable; si se programa, usa ese mismo nombre en Beat. El enrutador principal incluye las rutas de cada aplicación.

## Desarrollo web con Django y Astro

`frontend/` contiene la interfaz Astro estática que consulta la API de Django por el mismo origen. En el despliegue, Django entrega el HTML compilado en `/` y `/pedidos/` a través de sus rutas y middleware; la ruta de pedidos exige sesión y el permiso `anymarket.view_pedido`. Nginx sirve los recursos compilados `/_astro/` y reenvía las demás rutas a Django. Django Admin conserva sus propias plantillas en `/admin/`.

Por ahora el desarrollo se centra en Django y Astro. Se usa Node 22.23.4 (`.nvmrc`) y Astro 7.5.1; los builds Docker compilan con la misma versión de Node. Para ejecutar Astro con Django en `127.0.0.1:8000`:

```bash
nvm install
nvm use
cd frontend
npm ci
npm run dev
```

Abre `http://127.0.0.1:4321/`. Astro mantiene ese puerto fijo y su proxy de desarrollo dirige `/api/` y `/static/` a Django. En este modo el servidor Astro atiende las páginas directamente para permitir recarga rápida: las verificaciones de permisos siguen aplicándose en la API Django. Para probar el middleware de página, compila Astro (`npm run build`) y ejecuta Django detrás de Nginx como en el despliegue. Para enviar formularios desde Astro, configura `DJANGO_CSRF_TRUSTED_ORIGINS=http://127.0.0.1:4321` en el entorno del proceso Django o en `.env.dev` y reinícialo. Si utilizas `localhost`, incluye también `http://localhost:4321`; `.env.dev.example` muestra ambos orígenes locales. Si usas Compose local, vuelve a crear el servicio web para que reciba las variables actualizadas. Redis e IVS SAT deben estar disponibles para el inicio de sesión. No expongas el servidor de desarrollo en producción.

`docker-compose.yml` incluye el servicio `frontend` construido con Nginx: sirve los recursos `/_astro/` y envía las páginas, API, administración y WebSockets a `web`. La imagen Django también compila Astro para entregar el HTML; ambas imágenes deben construirse del mismo commit y lockfile. Para validar la configuración ejecuta `docker compose -f docker-compose.yml config --quiet` con las variables del proyecto configuradas. En Dockploy usa ese archivo y dirige el dominio al puerto 8080 de `frontend`. El proxy exterior debe establecer HTTPS y sobrescribir `X-Forwarded-Proto`; el servicio no debe exponerse directamente. Prueba el enrutamiento y las sesiones en un entorno separado antes de cambiar un despliegue existente.

### Sistema de diseño

`frontend/src/styles/main.css` define el sistema de diseño con Tailwind CSS v4 mediante tokens `@theme` en OKLCH. La paleta base se organiza en cuatro familias: `brand` (índigo, acciones principales), `success` (verde), `warning` (ámbar) y `danger` (rojo). Sobre ellas se declaran los tokens semánticos que consume la interfaz: `canvas`, `surface`, `ink`, `line`, `primary` y sus equivalentes. Los tokens semánticos se redefinen dentro de `.dark`, de modo que los componentes no dependen de variantes `dark:` para superficies y texto.

Los componentes reutilizables se declaran en `@layer components` (`.btn`, `.field`, `.card`, `.chip`, `.nav-link`, `.toast`, entre otros) y las capas de terceros se alinean con la misma paleta: Tabulator usa las variables del tema para cabecera, filas y filtros, y Litepicker recibe sus variables `--litepicker-*` desde los tokens. El tema elegido y el estado del menú lateral se guardan en `localStorage`; en la primera visita se respeta `prefers-color-scheme`.

Al modificar la paleta, cambia los tokens de `@theme` y los valores de `.dark` en `main.css`, y verifica el resultado con `npm run build` en `frontend/`. Los iconos se declaran como símbolos SVG en `frontend/src/pages/index.astro` y se reutilizan con `<use href="#icon-...">`.

### Versión de escritorio con Tauri

`frontend/src-tauri/` contiene la aplicación de escritorio Tauri v2. Existen dos formas de conectarla con el backend y conviene elegir una de forma explícita.

**Modo remoto (recomendado).** La ventana carga el sitio desplegado, por lo que las sesiones, el token CSRF y las llamadas a la API siguen siendo del mismo origen y no requiere cambios en Django. Es el modo que usa `frontend/src-tauri/tauri.conf.json` y el que se puede compilar hoy.

**Modo empaquetado.** La aplicación incrusta el resultado de `npm run build` y llama a la API con una URL absoluta, definida en tiempo de compilación con `PUBLIC_API_BASE`:

```bash
PUBLIC_API_BASE=https://inet-ivs.inversierra.cl npm run build
```

En este modo el servidor Django debe permitir el origen de la aplicación (`tauri://localhost` en Linux y macOS, `http://tauri.localhost` en Windows) con credenciales: `django-cors-headers` con `CORS_ALLOWED_ORIGINS` y `CORS_ALLOW_CREDENTIALS=True`, `SESSION_COOKIE_SAMESITE=None` y `CSRF_COOKIE_SAMESITE=None` (ambos con `Secure=True`, por lo que la API debe publicarse con HTTPS) y ese origen en `DJANGO_CSRF_TRUSTED_ORIGINS`. Las cookies `SameSite=None` se envían a cualquier sitio, por lo que este modo requiere revisar el modelo de amenazas antes de activarlo en producción.

Requisitos de compilación: Rust con `rustup` y las bibliotecas de WebKit del sistema (`libwebkit2gtk-4.1-dev`, `libgtk-3-dev`, `librsvg2-dev` y `patchelf` en Debian y Ubuntu). Desde `frontend/`:

```bash
source "$HOME/.cargo/env"
npm run tauri -- dev      # desarrollo con recarga
npm run tauri -- build    # ejecutable e instaladores de la plataforma actual
```

`npm run tauri -- dev` levanta el servidor de Astro en `127.0.0.1:4321` (`beforeDevCommand`) y abre la ventana contra esa URL, de modo que el flujo de la aplicación de escritorio se prueba sin desplegar.

#### Descargas de archivos

El visor web de Tauri descarta las descargas que no gestiona la aplicación, por lo que el botón de exportar Excel no producía ningún archivo. La interfaz detecta la aplicación de escritorio (`window.__TAURI__`), codifica el archivo en base64 y llama al comando nativo `guardar-archivo`, que muestra el diálogo de guardado y escribe el archivo. En el navegador se mantiene la descarga habitual mediante un enlace temporal.

El comando vive en `frontend/src-tauri/src/lib.rs` y está declarado en el manifiesto de la aplicación (`frontend/src-tauri/build.rs`) para que el ACL lo controle. Solo responde a los orígenes autorizados: el sitio desplegado, la aplicación empaquetada y el servidor de desarrollo local. La capacidad `frontend/src-tauri/capabilities/sitio.json` concede ese permiso al contenido remoto y `frontend/src-tauri/capabilities/default.json` lo concede al contenido incluido en el ejecutable; ninguna de las dos habilita el resto de la API de Tauri para el contenido remoto.

Como la aplicación en modo remoto carga el sitio desplegado, el arreglo requiere desplegar la versión nueva de la interfaz; hasta entonces la exportación sigue fallando en la ventana de escritorio.

La URL de la ventana se define en `app.windows[0].url` de `frontend/src-tauri/tauri.conf.json` y puede cambiarse sin editar el archivo mediante la variable `TAURI_CONFIG` o la opción `--config`:

```bash
TAURI_CONFIG='{"app":{"windows":[{"label":"main","title":"INET IVS","url":"https://otro-sitio.example/","width":1280,"height":820,"minWidth":960,"minHeight":640,"resizable":true,"center":true}]}}' npm run tauri -- build
```

Para una prueba rápida en Linux, sin generar instaladores:

```bash
npm run tauri -- build --debug --no-bundle
./src-tauri/target/debug/inet-ivs
```

Los permisos de la aplicación están en `frontend/src-tauri/capabilities/default.json` y se limitan a la ventana local: el contenido remoto no obtiene acceso al IPC de Tauri porque la capacidad no declara `remote.urls`. La CSP de `tauri.conf.json` permite únicamente el origen del sitio. Si la aplicación se empaqueta con el contenido local, esa misma capacidad cubre el contenido incluido en el ejecutable.

Los iconos de todas las plataformas se generan desde `frontend/src-tauri/icons/source.svg`:

```bash
npm run tauri -- icon src-tauri/icons/source.svg
```

La compilación Linux de depuración se ha verificado; la autenticación, las cookies, la navegación y las descargas deben probarse en la ventana real antes de distribuir. Cada plataforma exige su propio empaquetado y firma, y macOS e iOS requieren Xcode. Los proyectos móviles todavía deben generarse con `npm run tauri -- android init` e `ios init`, y su autenticación y ciclo de vida deben validarse aparte. No es necesario instalar Rust ni las herramientas de Tauri para trabajar únicamente en la web.

### Preparación para multiplataforma

La interfaz Astro se compila como archivos estáticos y usa rutas relativas `/api/`; Django conserva sesiones, CSRF, permisos y validación en el servidor. En el despliegue web, Nginx sirve ambos bajo el mismo origen. Estas decisiones mantienen la interfaz desacoplada de funciones nativas mientras se desarrolla y permiten evaluar su reutilización en futuros clientes.

Inicia Django, PostgreSQL, IVS SAT y Redis. La API utiliza Redis para limitar intentos de acceso; si hay varias instancias web deben compartir Redis. El límite usa `REMOTE_ADDR`: configura el proxy de modo que Django reciba la dirección correcta o aplica un límite equivalente en el proxy; de otro modo todos los clientes detrás del proxy compartirán el límite. Publica Django mediante HTTPS con certificado válido y configura `DJANGO_ALLOWED_HOSTS` para el dominio.

## Desarrollo local sin Docker

### Estado de ventas I-NET

`/ventas/estado/` reproduce el listado de estado de pedidos de apps_satventas
en modo **solo lectura**. Consulta `dbo.ATECLIEN` (`AteOri IN (0, 2)`) con nombres de
documento y vendedor, búsqueda por OC, número, cliente o ingreso, fechas y
paginación en SQL Server (20 registros por defecto). La fecha usada para origen 0
es `AteFchAte` (ya que `AteFchCPe` no está informada); para origen 2 se mantiene
`AteFchCPe`. La API es `GET /api/v1/informat/ventas/`; acepta `desde`, `hasta` (ISO 8601),
`busqueda`, `documento` (código interno), `pagina` y `tamano` (1–100).
La tabla Tabulator ofrece un selector de tipos de documento en la cabecera
(`GET /api/v1/informat/ventas/documentos/`). La columna Pedido muestra
`ATECLIEN.AteNum` solo en registros de origen 2; en los de origen 0 se muestra
como N.º documento. Doc. referencia proviene de `AteRefNum`; Atención muestra
`AteNumRea` solo en los registros de origen 0 (no el identificador interno del pedido).
La búsqueda numérica es exacta por pedido, atención, documento referenciado u OC;
la búsqueda de texto es parcial por OC, nombre de cliente o glosa.
Folio SII proviene de `AteNumFel` cuando `TIPDOC.DOCCODSII` está informado,
el folio es positivo y `AteNum` es positivo (número de documento asignado);
un folio reservado con número de documento 0 no se muestra.
El botón PDF se muestra cuando hay tipo SII y folio visible,
independientemente de si el archivo está indexado; si aún no existe en el índice,
la API responderá 404 al descargarlo. La descarga requiere
`dte_pdf.view_documentopdf`.
La descarga usa la API DTE existente
`GET /api/v1/dte-pdf/nc/?tipo_doc=...&folio=...`, sin requerir un pedido
AnyMarket; la API comprueba nuevamente el permiso y la disponibilidad del PDF.
No genera PDFs ni descarga archivos no indexados; consulta
`modulo/dte_pdf/README.md` para configurar el índice. Sin fechas usa los últimos 30 días;
el rango máximo es de 366 días. Al pulsar el número de Atención se abre en otra
pantalla `/ventas/atencion/?id=<uuid>` con datos de despacho, líneas, observaciones,
totales y activaciones de I-NET, exclusivamente de lectura. La API
`GET /api/v1/informat/ventas/<uuid>/` verifica el permiso
`informat.consultar_ventas` y vuelve a consultar I-NET; las referencias UUID
persisten en la base local. Las líneas se limitan a 500 y los totales a 50,
con aviso si se supera el límite. La pantalla ofrece **Ver PDF del pedido**:
`GET /api/v1/informat/ventas/<uuid>/pedido/pdf/` genera una copia de consulta
con ReportLab, basada en datos actuales de I-NET (no es el PDF original del ERP
ni un DTE fiscal); requiere `informat.consultar_ventas` y rechaza documentos
truncados. El encabezado de la empresa se configura con `PEDIDO_PDF_MARCA`,
`PEDIDO_PDF_RAZON_SOCIAL`, `PEDIDO_PDF_RUT`, `PEDIDO_PDF_DIRECCION` y
`PEDIDO_PDF_GIRO`. Por defecto se usan los datos empresariales del formato de
INVERSIERRA entregado como referencia; ajústalos para otras instalaciones.
La maqueta A4 conserva el logo, recuadro rojo, ficha del cliente, grilla de
productos y cajas de observaciones y totales; las descripciones provienen de
`PRODVENT.BarDscLar`. El botón
**Ver PDF SII** solo aparece si hay `AteNumFel` positivo y permiso
`dte_pdf.view_documentopdf`; usa la API DTE estándar y requiere que el archivo
esté indexado. Para la atención 1242 / pedido 186 no hay folio SII, por lo que
solo se ofrece el PDF del pedido. Aplica la migración `informat.0007` antes de
usar el listado. No incorpora «Nuevo pedido» ni el detalle editable del proyecto
original: esas operaciones requieren un flujo propio autorizado.

Después de migrar, asigna `informat.consultar_ventas` a un perfil autorizado
(o ejecuta `configurar_perfiles` para actualizar el grupo Administrador).
La cuenta SQL Server requiere lectura de `ATECLIEN`, `TIPDOC`, `ANACTA`,
`ATECLI2`, `ATECLIE2`, `PRODVENT`, `LISTPREC`, `CONDVENT`, `BODEGAS` y `VIADES`.
Comprueba nombres de tablas y columnas con la instalación I-NET antes de
habilitarlo en producción.

### Consulta de stock Informat

La sección `/stock/` muestra el consolidado de stock por producto y bodega, con filtros de producto y múltiples bodegas. La consulta API está disponible en `GET /api/v1/informat/stock/consolidado/` y admite filtros `producto`, `items` (códigos exactos) y `bodega` (repetible); revisa `modulo/informat/docs/stock-consolidado.md`. Se requiere asignar al usuario o grupo el permiso **Puede consultar el stock de Informat** después de ejecutar las migraciones.

Configura en el entorno `URLTOKEN`, `EMPRUT`, `CONID`, `APLID` y `WSPRODUCTOSVENTAS` con la URL SSI y los valores cifrados entregados por Informat. Configura `URL_WSPRODUCTOSVENTAS` con la URL completa de productos; si se omite, se deriva de `URL_WSCOMERCIAL` sustituyendo el último componente. Opcionalmente, `INFORMAT_TOKEN_PRODUCTOS` permite usar un token SSI ya obtenido en lugar de solicitar uno en cada consulta. En producción ambas URL utilizadas deben ser HTTPS, salvo la excepción documentada en «Informat sin HTTPS». En desarrollo se admiten las URL HTTP de la instalación local. No incluyas credenciales en el repositorio.

El token automático se cifra con una clave derivada de `DJANGO_SECRET_KEY` y se guarda en Redis compartido durante `INFORMAT_TOKEN_TTL` segundos (por defecto 86400; entre 60 y 86400). Redis debe estar protegido y disponible para todos los procesos; cambiar `DJANGO_SECRET_KEY` invalida el token cifrado existente, que debe eliminarse o actualizarse manualmente. La vigencia de 24 horas es una estimación que debe confirmarse con Informat. Si el servicio devuelve el error documentado 413 de token no autorizado, se renueva y reintenta una vez; los demás errores no provocan renovación. Un token aún almacenado permite seguir consultando productos cuando SSI no responde.

Para respaldo manual, asigna a un usuario el permiso **Puede administrar el token de Informat** y el permiso de consulta de stock. En `/stock/` puede ingresar un token de productos y su vigencia restante estimada en minutos. El valor no se muestra después de guardarlo; el sistema no comprueba su validez hasta consultar Informat. El token manual reemplaza al almacenado y al configurado en `INFORMAT_TOKEN_PRODUCTOS` mientras permanezca vigente. La variable fija no tiene vencimiento conocido y solo se usa si no hay token compartido; elimina esa variable si ya no debe volver a usarse. Si Redis no está disponible, no se consulta ni se actualiza el token; no se almacena en el broker ni en registros.

`INFORMAT_TIMEOUT` establece el tiempo de espera por petición en segundos (15 por defecto; entre 1 y 120). Si la consulta devuelve 504, revisa en los registros si falló la autenticación o el servicio de productos y confirma con Informat la URL y disponibilidad del servicio; aumentar el plazo solo ayuda si el servicio responde lentamente. Si cambias la configuración, reinicia el servidor.

La consulta individual heredada (`GET /api/v1/informat/stock/`) requiere un código de producto distinto de cero; la instalación de Informat rechaza las consultas sin producto. La bodega es opcional.

El catálogo de productos de venta está disponible en `GET /api/v1/informat/productos/` para usuarios autenticados con el permiso `informat.consultar_productos_inet`. Acepta `busqueda` (código o descripción), `pagina` (desde 1) y `tamano` (1 a 100, por defecto 25); devuelve `productos` y `hay_mas`. Consulta la tabla externa `PRODVENT` mediante `sqlserver`; configura `SQLSERVER_DB`, `SQLSERVER_HOST`, `SQLSERVER_PORT`, `SQLSERVER_USER` y `SQLSERVER_PASSWORD` y ejecuta las migraciones de la base principal para registrar el permiso. Utiliza una cuenta SQL Server con acceso exclusivamente de lectura a las tablas necesarias. La integración requiere verificar que la tabla y sus columnas coincidan con la instalación real. El acceso externo al catálogo completo aún no está implementado; el endpoint de precios siguiente es independiente.

El maestro de bodegas de I-NET se consulta en `GET /api/v1/informat/bodegas/`, usando el modelo no administrado `modulo.informat.models.erp.BodegaInet`. Acepta sesión con permiso `informat.consultar_bodegas_inet` (o supervisión de inventario) y tokens de solo lectura emitidos por aplicación; no reutiliza el token de inventario. Consulta `modulo/informat/docs/bodegas.md` para la API, provisión/revocación de tokens y referencias relacionadas encontradas en SQL Server.

### Consulta de precios por dispositivo

`GET /api/v1/informat/precios/?producto=00123` consulta `dbo.LISTPRE1` (campo `LisPreNet`) junto a `dbo.LISTPREC` y `dbo.PRODVENT` en SQL Server. La lista se determina exclusivamente por el token del dispositivo, no se recibe por URL. Devuelve `{"producto":{"codigo":"...","descripcion":"...","precio":"1234.5000","lista":1,"nombre_lista":"...","moneda":1,"imagen":"<base64>"}}`; `imagen` contiene la portada JPEG de 400 px del catálogo local si existe, o `null` si no hay imagen disponible. Solo se busca por el SKU autorizado tras encontrar su precio; no se concede acceso al catálogo completo ni a imágenes de otros productos. La respuesta de imagen se limita a 512 KB antes de codificarla. El precio es una cadena decimal, **no** un precio final con IVA, descuentos o reglas comerciales calculadas. Acepta `BarCod`, `BarCodBar` o `PVEBAR.BarBarCod` (máximo 30 caracteres). Si no hay precio: 404. Errores de entrada: 400; token ausente/revocado: 401; exceso de 120 peticiones por minuto: 429; SQL Server o Redis no disponibles: 503. No permite enumerar listas ni consultar una lista distinta de la autorizada.

Tras aplicar las migraciones en la base principal, provisiona un dispositivo con `python manage.py crear_dispositivo_precios --nombre "Lector tienda" --lista 1`. Comprueba que la lista exista; muestra un token aleatorio **una sola vez**. Envíalo por un canal seguro al dispositivo y usa `Authorization: Bearer <token>` exclusivamente sobre HTTPS. El token no debe incluirse en URLs, repositorios ni registros. Cada instalación necesita su propio token; para revocarlo, desactiva el registro en el administrador Django. Para cambiar de lista, crea otro dispositivo/token. La cuenta SQL Server debe tener permisos de lectura en `LISTPREC`, `LISTPRE1`, `PRODVENT` y `PVEBAR`. Los códigos de barras alternativos se almacenan en `PVEBAR.BarBarCod`; `PRODVENT.BarCodBar` puede estar vacío.

En `consulta_precio`, selecciona `Inet` y el código de lista asignado al dispositivo. Configura al compilar `INET_API_URL` (origen HTTPS sin barra final) e `INET_API_TOKEN` mediante `--dart-define`; `LANIX_API_TOKEN` conserva el acceso a Lanix. Estos valores no están en el código fuente, pero **un token empaquetado en una app móvil puede extraerse**: distribuye una compilación por dispositivo, rota credenciales cuando sea necesario y considera una provisión segura en el dispositivo si se distribuye ampliamente. El antiguo token incrustado de Lanix debe considerarse comprometido y rotarse.

El catálogo de productos se consulta en `/catalogo/`; ya no aparece dentro de `/stock/`.

Para una instalación de I-NET con certificado SQL Server no verificable, `SQLSERVER_TRUST_SERVER_CERTIFICATE=true` habilita explícitamente `TrustServerCertificate=yes`, como en apps_satventas. Esta opción omite la validación del certificado del servidor; por defecto está desactivada. Reinicia los procesos al cambiar la configuración.

La estructura del stock por bodega se basa en los nombres del manual y debe verificarse con una respuesta real del servicio. El permiso protege tanto la página como la API; los valores cifrados y el token permanecen en el servidor.

Activa el entorno virtual e instala las dependencias:

```bash
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
uvicorn inet_ivs.asgi:application --host 127.0.0.1 --port 8000 --reload
```

Inicia también Astro como se explica arriba y abre `http://127.0.0.1:4321/` para iniciar sesión con un usuario de IVS SAT. Django Admin está disponible en `http://127.0.0.1:8000/admin/`.

### Usuarios y acceso

Configura la conexión `ivs_sat` y aplica las migraciones locales con `python manage.py migrate`. Para importar inicialmente los usuarios, ejecuta `python manage.py sincronizar_usuarios_ivs`. Celery Beat programa una sincronización cada hora; deben estar funcionando tanto Beat como el worker. El ingreso también consulta IVS SAT y sincroniza la cuenta inmediatamente, por lo que requiere que la base de origen esté disponible. Las contraseñas se guardan localmente como hashes de Django; en la base de origen permanecen como están.

Los registros sin contraseña, con nombres duplicados o que coincidan con una cuenta local no vinculada se omiten. Revisa y corrige estos casos en el sistema de origen antes de utilizarlos. La sincronización no borra cuentas locales; una cuenta eliminada del origen no puede iniciar sesión de nuevo. Las sesiones existentes no se cierran automáticamente cuando se elimina una cuenta del origen. El backend de acceso acepta únicamente usuarios de IVS SAT, también para `/admin/`: `createsuperuser` por sí solo no habilita el ingreso. Los permisos administrativos deben asignarse explícitamente a un usuario importado.

La base principal predeterminada es PostgreSQL `inet-ivs` en `192.168.0.8`. En desarrollo, Django carga las credenciales de `.env.dev` automáticamente; las variables de entorno ya definidas tienen prioridad. No se carga ese archivo cuando `DJANGO_DEBUG=False` está definido en el entorno. Redis debe estar ejecutándose en `localhost:6379` para la capa de Channels; comprueba su disponibilidad con `redis-cli ping`. Para utilizar otra dirección, define la variable `REDIS_URL` antes de iniciar Uvicorn.

## Conexiones a bases de datos

### Cola de pedidos I-NET compatible con apps_satventas

`modulo/pedidos_inet/` conserva las tablas de intercambio `inet_encpedidoapi` y
`inet_detpedidoapi`. Los productores insertan encabezado y detalle en una sola
transacción; una tarea Celery crea los documentos pendientes con el servicio
Informat existente. La cola está desactivada por defecto y no modifica AnyMarket.
El seguimiento está disponible en Django Admin, con permisos de lectura y URLs UUID.
Consulta [el contrato, la activación y el tratamiento de errores](modulo/pedidos_inet/README.md)
antes de aplicar las migraciones o configurar un productor.

Configura las variables de entorno antes de iniciar cada proceso de Django, Uvicorn, Celery o Compose. `.env.example` contiene los nombres; guarda las credenciales reales únicamente en el entorno o en un archivo privado excluido de Git.

| Alias Django | Destino | Variables |
| --- | --- | --- |
| `default` | PostgreSQL de la aplicación, `192.168.0.8` | `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` |
| `ivs_sat` | PostgreSQL `IVS_SAT`, `192.168.0.8` | `IVS_SAT_USER`, `IVS_SAT_PASSWORD`; opcionalmente `IVS_SAT_DB`, `IVS_SAT_HOST`, `IVS_SAT_PORT` |
| `sqlserver` | SQL Server, `192.168.0.10` | `SQLSERVER_DB`, `SQLSERVER_USER`, `SQLSERVER_PASSWORD`; opcionalmente `SQLSERVER_HOST`, `SQLSERVER_PORT` |

Los puertos predeterminados son 5432 y 1433. Las conexiones secundarias se habilitan al definir `IVS_SAT_USER` y `SQLSERVER_DB`, respectivamente. La base principal usa por defecto `inet-ivs` en `192.168.0.8`; configura `POSTGRES_USER` y `POSTGRES_PASSWORD` y, si corresponde, cambia `POSTGRES_DB` y `POSTGRES_HOST`. El nombre `IVS_SAT` respeta mayúsculas. SQL Server utiliza `mssql-django` y `mssql-python`, que incluye el controlador ODBC 18; el servidor debe disponer de un certificado confiable válido para el host configurado. Consulta los requisitos de sistema de [mssql-python](https://github.com/microsoft/mssql-python#installation).

Consulta las bases secundarias explícitamente con `Modelo.objects.using('ivs_sat')` o `Modelo.objects.using('sqlserver')`, o mediante `django.db.connections` para SQL parametrizado. El router impide aplicar operaciones de migración de modelos en esos dos alias; no ejecutes `migrate --database` sobre ellos, ya que Django podría crear su tabla de registro de migraciones. Usa cuentas con los permisos mínimos necesarios. La cuenta de IVS SAT requiere lectura de `public.ivs_sysusuarios`.

En Compose, `POSTGRES_HOST` permite seleccionar el servidor externo; el servicio local `db` sigue existiendo y no contiene automáticamente los datos de ese servidor. **El servicio `web` ejecuta `migrate` automáticamente contra `default` al iniciar**: verifica nombre, permisos y respaldo antes de apuntarlo a una base existente. Cambiar de SQLite o del PostgreSQL local a otro servidor no transfiere datos.

Uvicorn ejecuta ASGI, necesario para WebSockets. Django `runserver` no utiliza el enrutador ASGI de Channels con esta configuración.

Para ejecutar tareas y tareas programadas, abre dos terminales adicionales, activa `.venv` en cada una y ejecuta:

```bash
celery -A inet_ivs worker --loglevel=info
```

```bash
celery -A inet_ivs beat --loglevel=info --schedule=celerybeat-schedule
```

Inicia solo una instancia de Beat para evitar duplicar tareas programadas. El archivo de agenda local está excluido de Git. El worker debe reiniciarse cuando cambia el código de tareas; Beat, cuando cambia su programación.

## Tareas y programación

### Pedidos AnyMarket

Los documentos recibidos por tablas tienen una vista independiente en
**Pedidos y atenciones** (`/documentos-inet/`), con filtros, detalle y envío
individual confirmado a I-NET. Requiere permisos propios de `pedidos_inet`;
ver [contrato y operación de la cola](modulo/pedidos_inet/README.md#vista-web-de-pedidos-y-atenciones).

#### Creación manual en I-NET (pruebas)

#### Maestro de documentos I-NET

En Django Admin, **AnyMarket → Reglas de documentos I-NET** permite mantener los códigos para boleta, factura y pedido. Asigna al personal autorizado los permisos de visualización y modificación del modelo. Cada regla incluye tipo, código I-NET, descripción, canal y estado activo. Usa el código original `marketPlace` de AnyMarket como canal; deja el canal vacío para la regla general. La resolución disponible prioriza una regla activa del canal y, si no existe, usa la general. No se admiten dos reglas para el mismo tipo y canal, aunque difieran en mayúsculas; para cambiar un código, edita la regla existente.

El botón de creación utiliza estas reglas para elegir el código de boleta o factura según el indicador de AnyMarket. El envío es manual y registra el resultado en la columna I-NET.

El listado AnyMarket permite crear manualmente boletas o facturas para pedidos pagados pendientes de despacho; requiere `anymarket.change_pedido`. La columna I-NET muestra el número devuelto, los errores y el historial de intentos. Las referencias son `ANYMARKET-<id de AnyMarket>` y deben ser únicas en I-NET. Se incluye recaudación por el total de la venta con una sola forma de pago; `INET_RECAUDACION_EQUIPO` (por defecto 1), `INET_RECAUDACION_CAJERO` (0) e `INET_RECAUDACION_FORMA_PAGO` (0, efectivo en esta instalación) deben corresponder a los maestros I-NET. No se determina automáticamente la forma de pago real de AnyMarket. Otras formas de pago podrían requerir datos adicionales y no están implementadas. Para facturas se validan RUT, razón social, giro y dirección; si faltan, se informa el error antes de contactar I-NET.

Las nuevas atenciones AnyMarket no envían `Encabezado.Despacho`: I-NET no persistía su dirección aunque WSComercial confirmara la creación. La dirección original de `shippingAddress` (o, si falta, `billingAddress`) se envía en `Referencias.ObservacionDos`. Este campo admite 80 caracteres: si la dirección es más larga, se envían los primeros 77 y `...`, y la dirección íntegra permanece en `Pedido.datos`. Si hay dirección, el resumen del comprador se limita a `ObservacionUno`; si no hay, no se inventa ninguna dirección. La OC no se repite en `ObservacionUno`; sigue en `NroOrdenCompra` (últimos 15 caracteres cuando la OC tiene 16) y completa en los datos originales de AnyMarket. La respuesta «creado» no pasa a `revision` por la ausencia de despacho. Las atenciones ya creadas no se modifican ni se reenvían: WSComercial solo documenta `INSERTAR`.

Los pedidos cuyo campo `fulfillment` es el booleano `true` no se envían a I-NET; la interfaz los identifica como no aplicables y la API también rechaza su envío. El servicio común `modulo.informat.services.comercial.crear_documento` recibe un documento ya construido, envía al servicio y clasifica el resultado; es independiente de AnyMarket. Cada integración que lo utilice debe validar sus datos y cliente, autorizar la operación, conservar la solicitud y controlar concurrencia y resultados inciertos antes de reintentar. La integración de AnyMarket realiza esos controles y conserva su propio historial.

Antes de enviar, se comprueba que el cliente incluido en el documento exista en `dbo.CLIENTD` de SQL Server con `CliTip=1` y la secuencia indicada (actualmente 0). El usuario SQL requiere permiso de lectura sobre esa tabla. Si no existe o la consulta no está disponible, el documento queda pendiente y el historial explica el motivo; se puede reintentar después de crear el cliente manualmente. La verificación no certifica que el cliente esté vigente o habilitado para facturar: esas reglas las valida I-NET. En boletas se consulta el cliente genérico configurado; en facturas, el RUT de facturación de AnyMarket.

Los códigos iniciales de documento, bodega, sucursal, lista de precio, condición, vendedor y cliente se pueden cambiar con `INET_PEDIDO_DOCUMENTO`, `INET_PEDIDO_BODEGA`, `INET_PEDIDO_SUCURSAL`, `INET_PEDIDO_LISTA`, `INET_PEDIDO_CONDICION`, `INET_PEDIDO_VENDEDOR` e `INET_PEDIDO_CLIENTE`. El envío usa `sku.partnerId` como producto y `freight` como producto `60000`. Se asume IVA incluido del 19 % para todas las líneas; los descuentos de línea se reflejan en su precio final. El sistema rechaza pedidos cuyo total no coincida con la suma de líneas y envío. Confirma en un entorno de pruebas que los conceptos y precios correspondan a la configuración del documento y los productos; los impuestos adicionales no se calculan.

Si se pierde la respuesta o el proceso se interrumpe durante el envío, el estado queda en revisión o enviando y no se permite reintentar automáticamente. Consulta la referencia en I-NET y concilia el resultado antes de cualquier corrección manual. Los errores de I-NET se conservan en la base principal y son visibles para usuarios con permiso de modificación; aplica la política de retención y acceso correspondiente.

Los nuevos intentos conservan cifrados el cuerpo comercial y la respuesta de I-NET, consultables desde **Historial I-NET** por usuarios con `anymarket.change_pedido`. No se guardan tokens; si la respuesta no llegó o el intento es anterior a esta función, el detalle aparecerá como no disponible. La solicitud se conserva antes del envío para facilitar la revisión de resultados inciertos. El cifrado depende de `DJANGO_SECRET_KEY`: cambiarla sin una estrategia de migración de claves impide leer los detalles anteriores. Los mensajes contienen datos de clientes; protege los respaldos y define su retención de acuerdo con la política aplicable.

La integración consulta pedidos creados desde el 27-10-2026 a las 00:00 en `ANYMARKET_TIME_ZONE` (por defecto `America/Santiago`, horario de Chile continental). La carga inicial importa pedidos en estado `PAID_WAITING_SHIP`; las consultas incrementales incorporan los que alcancen ese estado y actualizan los ya importados, incluso si se cancelan. La consulta inicial no incluye pedidos que ya hayan avanzado a otro estado. Los datos completos se guardan en la base principal; el envío a I-NET se hace manualmente. Define el acceso y la retención de esta base teniendo en cuenta que los pedidos contienen datos personales.

Configura `ANYMARKET_TOKEN` en el entorno privado, `ANYMARKET_ENVIRONMENT` como `sandbox` o `production` (predeterminado production) y `ANYMARKET_PLATFORM` con el nombre registrado ante AnyMarket. Activa la ejecución automática con `ANYMARKET_ENABLED=true` y reinicia worker y beat tras aplicar las migraciones. El planificador consulta cada minuto; requiere worker, beat y acceso a PostgreSQL y AnyMarket. El token debe estar disponible en el worker y no debe registrarse en logs.

La integración usa consultas paginadas y no marca el feed como leído. La primera ejecución recorre el historial en intervalos de hasta 119 días; las siguientes consultan cambios en intervalos de hasta 6 días, con un solapamiento de cinco minutos. Los pedidos se guardan en lotes de 100 mediante transacciones cortas; el punto de control avanza únicamente al completar cada intervalo, de modo que tras un fallo puede repetirse sin duplicar pedidos. Un bloqueo de sesión PostgreSQL evita que se solapen la sincronización y la reconciliación; requiere conexión directa o un pool con afinidad de sesión (no PgBouncer en modo transacción).

**Corte Lanix del 31/12/2026:** configura `ANYMARKET_IMPORTAR_DESPUES_ID=417421`
en todos los procesos (`web`, `worker` y `beat`) para admitir únicamente IDs de
AnyMarket mayores que 417421, en todos los canales y estados. Con el corte
activo, la carga inicial ya no limita el feed a pedidos pagados; la emisión a
I-NET sigue exigiendo sus condiciones habituales y la emisión automática
excluye también pedidos anteriores al corte que ya estuvieran guardados.
El filtro se aplica tanto
a nuevas importaciones como a reconciliaciones y actualizaciones; no borra
pedidos que ya estén en la base. En **Configuración → Control de tareas**, fija
`importar_desde=31/12/2026` para limitar la consulta por fecha, pero **la fecha
sola no define el corte**, porque varios pedidos pueden compartir ese día.
Comprueba primero que 417421 corresponde al ID de AnyMarket y que el cursor
de `Sincronizacion(clave='pedidos')` no haya pasado el intervalo: cambiar el
filtro o la fecha **no retrocede el cursor**. Si ya pasó, se requiere una
recuperación explícita. Con importación y emisión pausadas, respaldo y el
corte configurado, ejecuta `python manage.py recuperar_pedidos_lanix` para
previsualizar el intervalo y el total local; después de comprobar que no hay
documentos duplicados en I-NET, ejecuta
`python manage.py recuperar_pedidos_lanix --aplicar`. Este último consulta
AnyMarket desde el inicio local del 31/12/2026, guarda pedidos de todos los
estados con ID posterior al corte y **no modifica** el cursor incremental ni
envía documentos a I-NET. Si falla a mitad, repite el comando: la importación
es idempotente por ID. Revisa los totales y estados antes de reanudar tareas;
al reanudar la emisión automática podría generar documentos de pedidos
elegibles. No reinicies a ciegas el checkpoint.
Verifica la cobertura de estados y páginas en AnyMarket antes de emitir.

Para los pedidos cuya fecha original **local en `ANYMARKET_TIME_ZONE`** es
31/12/2026, los documentos nuevos enviados a I-NET llevan 01/01/2027 en
`FechaEmision` y `FechaAtencion` (ventas), o `FechaAtencion` y `FechaEntrega`
(pedido comercial). No se altera `Pedido.creado_en` ni el JSON de AnyMarket,
ni se modifican documentos ya enviados. Las demás fechas mantienen su
comportamiento anterior: las ventas usan el día del envío y los pedidos
comerciales el día de creación local.

Con `ANYMARKET_ENABLED=true`, Beat también programa una reconciliación diaria a las 03:00 en `DJANGO_TIME_ZONE` (UTC por defecto), que vuelve a consultar actualizaciones de los últimos 7 días y actualiza los pedidos ya importados. Los pedidos no importados solo se incorporan si están actualmente en `PAID_WAITING_SHIP`. Si la reconciliación coincide con otro proceso, Celery la reintenta; supervisa los fallos y los límites de la API. La pantalla muestra la última ejecución correcta y el último error de ambos procesos. Una demora de indexación o interrupción superior a siete días requiere una recuperación adicional. Mantén una sola cuenta y ambiente por base de datos: cambiar token o ambiente requiere una estrategia de migración de datos y punto de control.

La sincronización **no crea documentos en I-NET**. Para emitir automáticamente
boletas y facturas de pedidos nuevos, tras desplegar y migrar configura
`ANYMARKET_AUTO_DOCUMENTOS_ENABLED=true` y
`ANYMARKET_AUTO_DOCUMENTOS_DESDE=<fecha ISO 8601 con zona horaria>` (por ejemplo
`2026-12-14T20:00:00-03:00`), además de `ANYMARKET_ENABLED=true`. Define la fecha
del momento de activación, no una fecha histórica: se usa la creación original
del pedido en AnyMarket, no la hora de importación. Reinicia `web`, `beat` y
`worker` para que compartan la configuración. Por defecto está desactivada.
Solo se emiten automáticamente pedidos pagados pendientes de despacho,
no fulfillment, con tipo boleta/factura inequívoco y sin intentos anteriores.
La sincronización actualiza la elegibilidad cuando cambian estado o datos;
un pedido cancelado se excluye. Las reservas y los resultados inciertos
**no se reintentan automáticamente**: requieren revisión manual.
La tarea toma hasta cinco pedidos por ejecución, cada minuto. Asegura
la configuración comercial y el acceso a I-NET antes de activarla.
Si `ClienteDireccion` supera 70 caracteres o `ClienteComuna` supera 15,
se compactan los espacios y se envía una versión abreviada con `...`; los valores
originales permanecen en los datos del pedido. Un intento ya registrado con error
no se reintenta automáticamente después de actualizar el código, salvo que se
habilite la opción segura siguiente.

Opcional: `ANYMARKET_AUTO_REINTENTOS_ENABLED=true` (requiere emisión automática
activa). Beat revisa cada diez minutos y reintenta hasta diez pedidos por ciclo,
con al menos diez minutos entre intentos de cada pedido. Los errores previos al
envío reciben hasta dos reintentos adicionales solo si la emisión automática los
reservó, fueron creados desde `ANYMARKET_AUTO_DOCUMENTOS_DESDE` y siguen
pagados pendientes de despacho. Un rechazo explícito de I-NET
(`RespuestaProceso.Tipo=1`) también puede reintentarse después de corregir la
configuración o los datos, incluso para pedidos históricos, enviados manualmente,
concluidos, pendientes de entrega o cancelados. Esto **puede crear documentos
para ventas anuladas o ya despachadas**: verifica la política comercial antes
de habilitar la opción. Se exige que el documento comercial resultante cambie
respecto de **todos** los envíos anteriores y que todos ellos tengan rechazo
explícito.
Las fechas generadas al enviar no cuentan como cambio. Así, una lista de precios
o sucursal corregida permite reintentar, pero no se repite indefinidamente el
mismo documento rechazado. Los pedidos fulfillment, una respuesta perdida, un
resultado incierto o una reserva interrumpida nunca se reenvían automáticamente.
Si el proceso se
interrumpe durante el reintento, la reserva permanece para revisión manual.
Aplica `python manage.py migrate anymarket` (migración aditiva 0017) y reinicia
`web`, `beat` y `worker` antes de activar la opción.

Solo para una base de pruebas aislada: `python manage.py reiniciar_errores_inet_pruebas`
previsualiza cuántos pedidos con estado I-NET `error` e intentos se afectarían.
Tras respaldar la base y detener `worker` y `beat`, ejecutar:

```bash
INET_PERMITIR_REINICIO_PRUEBAS=si python manage.py reiniciar_errores_inet_pruebas --aplicar --confirmar-pruebas
```

Esto borra **todos** sus intentos I-NET y los deja
`pendiente` sin número ni error. Los demás pedidos quedan intactos. No contacta
I-NET y bloquea la reemisión automática de los registros reiniciados, incluso
si se sincronizan otra vez. La acción manual sigue su validación habitual:
no admite pedidos cancelados ni fulfillment. Los documentos ya creados en el
I-NET de pruebas no se borran.

La migración `anymarket.0016` no habilita pedidos históricos. Para revisar
todos los guardados desde `ANYMARKET_AUTO_DOCUMENTOS_DESDE` que no tengan
intentos ni reservas, con la emisión activada, ejecuta primero:

Si desarrollo y producción comparten PostgreSQL, un sincronizador con
`ANYMARKET_AUTO_DOCUMENTOS_ENABLED=false` no revoca la elegibilidad de pedidos
existentes, pero los pedidos importados por primera vez desde ese entorno quedan
sin autorización automática. Despliega la corrección en ambos entornos y usa la
previsualización siguiente para identificar los que requieren revisión explícita.
Comprueba también que `ANYMARKET_ENABLED=true` esté presente en `web`, `worker`
y `beat` de producción y que estos últimos estén ejecutándose.

```bash
python manage.py revisar_elegibilidad_inet
```

El comando solo muestra el total que se habilitaría ahora y el total revisable.
Después de verificar en I-NET que no haya documentos previos para esos pedidos,
autoriza la revisión histórica explícitamente con
`python manage.py revisar_elegibilidad_inet --aplicar`. Esto habilita la emisión
en el siguiente ciclo de Celery: **puede crear documentos reales**. Los pedidos
cancelados no se envían; si AnyMarket los vuelve a marcar como pagados y la
sincronización recibe el cambio, se reevalúan. No ejecutes el comando mientras
se despliega una versión anterior del worker o del servicio web.

El listado está disponible en `/pedidos/` para usuarios con el permiso `anymarket.view_pedido`, que un administrador puede asignar directamente o mediante un grupo en Django Admin. El acceso se deniega por defecto. Astro usa Tabulator para la tabla y requiere JavaScript; las rutas antiguas `/login/` y `/anymarket/pedidos/` redirigen a las nuevas rutas. Las rutas antiguas de exportación y sincronización se conservan, además de las rutas de la API.

La columna Status corresponde al estado del marketplace; si AnyMarket informa `CANCELED`, el listado muestra «Cancelado» y resalta la fila en rojo. La exportación Excel incluye todos los pedidos que coinciden con los filtros, con un máximo de 50 000 por descarga; para instalar la dependencia de exportación, actualiza el entorno con `pip install -r requirements.txt` y reconstruye la imagen si usas Docker.

Los filtros de fecha usan Litepicker 2.0.12, servido localmente desde `static/vendor/litepicker/` bajo licencia MIT. Los campos aceptan fechas escritas como `AAAA-MM-DD` y conservan el selector de fecha nativo cuando JavaScript no está disponible. La validación y la zona horaria se aplican en el servidor.

Define tareas con `@shared_task` en `tasks.py` dentro de una aplicación de Django incluida en `INSTALLED_APPS`. Envíalas con `nombre_de_tarea.delay(...)`. Define la programación en `CELERY_BEAT_SCHEDULE` de `inet_ivs/settings.py`. Para configurar la zona horaria, usa `DJANGO_TIME_ZONE` (por defecto `UTC`).

Channels usa la base Redis 0, Celery usa la 1 como cola y la 2 para resultados. El Redis de Compose mantiene los datos en un volumen con AOF; esto no reemplaza los respaldos ni garantiza por sí solo la ejecución exacta de cada tarea. El planificador de Beat mantiene su estado en otro volumen y debe ejecutarse como una sola instancia. No hay administración de horarios desde Django Admin: el programador integrado usa la configuración del código.

## Desarrollo local con Docker

1. Copia `.env.dev.example` a `.env.dev` y reemplaza la clave y la contraseña por valores locales. Genera una clave con:

   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(50))"
   ```

2. Levanta Django con ASGI y recarga automática, PostgreSQL, Redis, Celery Worker y Beat:

   ```bash
   docker compose --env-file .env.dev -p inet-ivs-dev -f docker-compose.yml -f compose.local.yml up --build
   ```

3. Inicia Astro con `npm run dev` desde `frontend/` y abre `http://127.0.0.1:4321/`. Para importar los usuarios desde otra terminal:

   ```bash
   docker compose --env-file .env.dev -p inet-ivs-dev -f docker-compose.yml -f compose.local.yml exec web python manage.py sincronizar_usuarios_ivs
   ```

Los archivos se montan desde el equipo y Uvicorn recarga el código Python al cambiarlo. Si cambias `requirements.txt`, reconstruye con `up --build`. Para crear migraciones, usa el mismo comando `docker compose ... exec web python manage.py makemigrations`.

El usuario del contenedor es `1000:1000` por defecto para que las migraciones creadas sean editables en Linux. Si tu usuario tiene otro UID o GID, añade `LOCAL_UID` y `LOCAL_GID` a `.env.dev` con los valores de `id -u` e `id -g`.

Para detener el entorno sin borrar datos:

```bash
docker compose --env-file .env.dev -p inet-ivs-dev -f docker-compose.yml -f compose.local.yml down
```

La base se conserva en el volumen local del proyecto Compose. La base SQLite local existente no se importa automáticamente a PostgreSQL. El entorno local no expone PostgreSQL ni Redis fuera de la red Docker. El código de worker y beat también se monta localmente, pero debes reiniciar esos servicios al cambiar tareas o su programación.

## Dockploy

1. Sube el repositorio a GitHub sin `.env`, SQLite ni el entorno virtual.
2. Crea un servicio **Compose** en Dockploy y conecta el repositorio y la rama. Selecciona `docker-compose.yml`; no incluyas `compose.local.yml`.
3. Configura en las variables del servicio Compose los valores de `.env.example`. Usa una clave y contraseña nuevas, `DJANGO_DEBUG=False`, el dominio en `DJANGO_ALLOWED_HOSTS` y `https://tu-dominio` en `DJANGO_CSRF_TRUSTED_ORIGINS`.
4. Configura el dominio para el servicio `web` y su puerto interno `8000`. Si usas Cloudflare Tunnel con destino HTTP al proxy de Dockploy, configura el dominio HTTP en Dockploy y HTTPS en Cloudflare. Despliega y revisa los logs de `web`, `worker` y `beat`.
5. En la terminal del contenedor `web`, ejecuta `python manage.py sincronizar_usuarios_ivs` para realizar la importación inicial.

Las migraciones y la recopilación de estáticos se ejecutan al iniciar `web`. Conserva el volumen y las credenciales de PostgreSQL entre despliegues; cambiar las variables de inicialización no cambia la contraseña de una base ya creada. El contenedor confía en las cabeceras del proxy: no publiques su puerto directamente en producción, y usa un proxy confiable que las sobrescriba.

Esta instalación no envía correo: con `DJANGO_DEBUG=False` se descartan los mensajes salientes en vez de imprimirlos en los logs; por esa decisión se silencia únicamente el chequeo `mail.E001`. No habilites flujos que dependan de correo (por ejemplo, recuperación por email) sin configurar antes un servicio de envío real y restaurar ese chequeo. El proxy público debe forzar HTTPS y establecer HSTS solo después de verificar que el dominio completo funciona exclusivamente por HTTPS; Django no aplica esas políticas detrás del proxy.

### Proxy HTTPS interno de Informat (opcional)

Usa las URLs HTTPS de Informat directamente si están disponibles. Para un servicio HTTP legado, el perfil `informat-proxy` añade un Nginx **sin puerto publicado** al mismo Compose. No le asignes un dominio público en Dockploy. Usa HTTP entre el proxy e Informat solo por una red privada controlada o un túnel cifrado: **no** reenvíes credenciales SSI por HTTP a través de Internet. Si SSI está fuera de la red privada, pide su URL HTTPS a Informat.

En el host Docker, prepara `fullchain.pem` y `privkey.pem` en `INFORMAT_PROXY_TLS_DIR` (ruta absoluta, solo accesible por administradores). El certificado debe cubrir `INFORMAT_PROXY_HOST`, un nombre DNS válido de tu dominio, y Django debe confiar en su CA. Si es una CA privada, instala su certificado público en el almacén de confianza de las imágenes `web` y `worker` antes de desplegar; no desactives la verificación TLS. El alias de Compose resuelve ese nombre dentro del proyecto.

Ejemplo de variables para activar el perfil y usar el proxy para ambos servicios:

```dotenv
COMPOSE_PROFILES=informat-proxy
INFORMAT_PROXY_HOST=informat-interno.ejemplo.cl
INFORMAT_PROXY_TLS_DIR=/etc/inet-ivs/informat-tls
INFORMAT_PROXY_SSI_ORIGIN=https://ssi.ejemplo.cl/ruta-de-autenticacion
INFORMAT_PROXY_PRODUCTOS_ORIGIN=http://192.168.0.10/ruta-real/wsproductosventas
URLTOKEN=https://informat-interno.ejemplo.cl/ssi
URL_WSPRODUCTOSVENTAS=https://informat-interno.ejemplo.cl/productos
DJANGO_DEBUG=False
PEDIDOS_INET_ENABLED=false
```

Sustituye los orígenes de ejemplo por los endpoints exactos, sin credenciales en las URLs. Si usas SSI HTTPS directamente, conserva esa URL en `URLTOKEN` y no necesitas configurar `INFORMAT_PROXY_SSI_ORIGIN`. Activa el perfil en el entorno con el que Dockploy ejecuta Compose (o usa `docker compose --profile informat-proxy` al desplegar el mismo proyecto). El proxy no expone la API comercial ni habilita envíos. Tras redesplegar, prueba un solo SKU en Stock Informat antes de ejecutar `python /app/manage.py cargar_atributos_catalogo --pausa 1 --limite 100`. No es necesario reconstruir el catálogo.

### Informat sin HTTPS (excepción explícita)

Si Informat solo publica HTTP y no puedes terminar TLS delante de él, activa la excepción con `INFORMAT_PERMITIR_HTTP=true` y lista en `INFORMAT_HTTP_HOSTS_PERMITIDOS` los hosts o IPs autorizados, separados por comas (con o sin puerto). Aplica a `URLTOKEN`, `URL_WSPRODUCTOSVENTAS` y `URL_WSCOMERCIAL`; el resto de las validaciones de URL se mantiene (sin credenciales incrustadas ni fragmentos).

```dotenv
INFORMAT_PERMITIR_HTTP=true
INFORMAT_HTTP_HOSTS_PERMITIDOS=192.168.0.10
URLTOKEN=http://192.168.0.10/ruta-real/Pssi_ApiGetToken
URL_WSPRODUCTOSVENTAS=http://192.168.0.10/ruta-real/wsproductosventas
DJANGO_DEBUG=False
```

Esta excepción es un riesgo asumido: los valores cifrados de SSI y el token viajan en claro, y quien intercepte el tramo puede usarlos. Úsala solo si el recorrido entre el contenedor y Informat es una red privada o un túnel cifrado; nunca por Internet. `manage.py check` emite `informat.W001` mientras esté activa, `informat.W002` si la lista de hosts está vacía e `informat.W003` si alguna URL HTTP configurada usa un host que no está en la lista. La excepción queda registrada una vez por proceso en los logs. Preferir siempre HTTPS directo o el proxy interno; si Informat publica HTTPS más adelante, desactiva la bandera.

## WebSockets y archivos

La configuración ASGI incluye autenticación por sesión y validación de origen. Agrega consumidores y rutas a `websocket_urlpatterns` en `inet_ivs/asgi.py` cuando se definan las funciones de tiempo real; no hay endpoints WebSocket todavía.

WhiteNoise sirve los archivos estáticos de Django. Los archivos subidos por usuarios necesitarán almacenamiento persistente separado antes de implementar cargas de archivos.
