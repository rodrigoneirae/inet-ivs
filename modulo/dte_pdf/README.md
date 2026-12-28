# PDF DTE no cedibles

La API `GET /api/v1/dte-pdf/nc/?tipo_doc=33&folio=501` sirve exclusivamente
PDF `NC` de INVERSIERRA. La web usa sesión autenticada y el permiso Django
`dte_pdf.view_documentopdf`. Una integración externa puede usar un Bearer token
de solo lectura exclusivo para este endpoint; no acepta rutas ni nombres de
empresa del cliente.
En `/pedidos/`, el botón PDF DTE aparece para pedidos creados con folio SII,
incluidas las boletas; exige también `anymarket.view_pedido`. La ruta
`/api/v1/pedidos/<uuid>/dte/` comprueba de nuevo el tipo SII en I-NET y el
folio asociado al pedido antes de consultar el índice. La ruta existente
`/factura/` conserva su restricción a facturas.
En `/ventas/estado/`, el botón consulta esta API estándar por tipo SII y folio
sin depender de un pedido AnyMarket; el listado de ventas requiere
`informat.consultar_ventas`; muestra el botón cuando I-NET informa tipo SII y
folio. La descarga exige `dte_pdf.view_documentopdf` y un PDF indexado activo.
El servidor resuelve nuevamente el folio SII y traduce el tipo interno I-NET
mediante `TIPDOC.DOCCODSII` (facturas 33/34) antes de abrir el índice, sin
confiar en la información de la tabla del navegador. El permiso de descarga
se puede asignar a un perfil personalizado en `/usuarios/`; el comando
`configurar_perfiles` lo concede al grupo Administrador.
Devuelve 400 por parámetros inválidos, 401/403 por acceso, 404 si no está
indexado, 409 si hay varios NC para la misma clave y 503 si el archivo
indexado no puede abrirse.

## Integraciones externas

Tras ejecutar las migraciones, emitir el token en una terminal protegida del
contenedor web (o worker):

```bash
python manage.py crear_token_pdf --nombre "Integración externa" --dias 90
```

Si necesitas un token permanente, usa explícitamente
`python manage.py crear_token_pdf --nombre "Integración externa" --sin-vencimiento`.
Los tokens existentes conservan su vencimiento y los nuevos siguen venciendo
a los 90 días salvo que se indique esa opción. Los permanentes aumentan el
riesgo si se filtran: usa uno por integración, protégelo como una contraseña,
revócalo cuando deje de usarse y rota el secreto periódicamente.

Se muestra **una sola vez**; guardar el secreto en un gestor seguro. Enviar
desde Postman o la aplicación externa únicamente por HTTPS:

```http
GET /api/v1/dte-pdf/nc/?tipo_doc=33&folio=21
Authorization: Bearer <token>
```

No enviar el token como parámetro de URL ni incluirlo en logs. No concede
acceso al endpoint por UUID de pedido ni a otras API. Si tiene vencimiento,
la vigencia permitida es de 1–365 días; se puede emitir otro token y revocar el
anterior con `python manage.py revocar_token_pdf <UUID_DEL_TOKEN>`. La base de
datos guarda solo SHA-256 del secreto; cualquier copia temporal del valor
emitido debe tratarse como credencial. El límite compartido Redis es 60
consultas/minuto por token y 120/minuto por IP, con denegación si Redis no
está disponible. La sesión web sigue funcionando sin header Authorization;
si el header está presente, debe contener un Bearer válido.

La raíz se configura con `DTE_PDF_SOURCE_DIR` (vacía fuera del despliegue).
En Compose, `web` y `worker` montan
`${DTE_PDF_HOST_SOURCE_DIR:-/mnt/idte/Empresas/INVERSIERRA/DTEPDF}`
solo lectura en `/mnt/idte/Empresas/INVERSIERRA/DTEPDF`. El host debe tener
el recurso CIFS montado antes de desplegar; Docker no debe crear una carpeta
vacía si falta. Ambos servicios incorporan el GID 33 para poder atravesar
directorios `www-data` con permisos 0750. Ajustar este GID si cambia la
configuración CIFS del host. Verificar desde el contenedor que el usuario
`app` puede leer los archivos, no solo desde el host.

Tras migrar, ejecutar `python manage.py indexar_dte_pdf` en el servicio
worker para la carga inicial. Con `DTE_PDF_SOURCE_DIR` configurada, Celery Beat
indexa cada minuto los últimos tres días (sin reescribir registros activos)
y reconcilia todo el histórico cada hora. Ambas tareas comparten un bloqueo
Redis para evitar recorridos simultáneos; el bloqueo no permite indexar si
Redis no está disponible. El recorrido frecuente espera 15 segundos desde la
última modificación de cada archivo nuevo para evitar copias SMB incompletas.
Los documentos de fechas anteriores a esa ventana
entran en el siguiente recorrido completo. Se aceptan nombres
`DTE_<tipo>_<folio>_NC_<identificador>.PDF` bajo `AAAA/MM/DD/`.
Para incorporar solo una fecha sin desactivar documentos de otras fechas,
usar `python manage.py indexar_dte_pdf --fecha 2026-12-28`.
El índice conserva los registros previos si el recorrido no encuentra
ningún PDF (para no invalidar el catálogo ante una caída del montaje).
Los archivos desaparecidos responden 503 hasta que un recorrido completo
con al menos un PDF los desactive. Los duplicados requieren revisión manual.
