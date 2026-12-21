# PDF DTE no cedibles

La API `GET /api/v1/dte-pdf/nc/?tipo_doc=33&folio=501` sirve exclusivamente
PDF `NC` de INVERSIERRA. Requiere sesión autenticada y el permiso Django
`dte_pdf.view_documentopdf`; no acepta rutas ni nombres de empresa del cliente.
En `/pedidos/`, el botón de factura exige también `anymarket.view_pedido`.
El servidor resuelve nuevamente el folio SII y traduce el tipo interno I-NET
mediante `TIPDOC.DOCCODSII` (facturas 33/34) antes de abrir el índice, sin
confiar en la información de la tabla del navegador. El permiso de descarga
se puede asignar a un perfil personalizado en `/usuarios/`; el comando
`configurar_perfiles` lo concede al grupo Administrador.
Devuelve 400 por parámetros inválidos, 401/403 por acceso, 404 si no está
indexado, 409 si hay varios NC para la misma clave y 503 si el archivo
indexado no puede abrirse.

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
worker para la carga inicial. Celery Beat repite el recorrido cada hora
cuando `DTE_PDF_SOURCE_DIR` está configurada. Se aceptan nombres
`DTE_<tipo>_<folio>_NC_<identificador>.PDF` bajo `AAAA/MM/DD/`.
El índice conserva los registros previos si el recorrido no encuentra
ningún PDF (para no invalidar el catálogo ante una caída del montaje).
Los archivos desaparecidos responden 503 hasta que un recorrido completo
con al menos un PDF los desactive. Los duplicados requieren revisión manual.
