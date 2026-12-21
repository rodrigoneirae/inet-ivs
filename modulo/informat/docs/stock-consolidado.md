# Consolidado de stock por producto y bodega

`GET /api/v1/informat/stock/consolidado/` entrega el stock de **todos los productos** por bodega, con una fila por producto y bodega. Requiere sesión iniciada y el permiso `informat.consultar_stock`; la consulta es de solo lectura sobre SQL Server (`sqlserver`).

Filtros opcionales por query string:

- `producto`: texto de hasta 60 caracteres; busca por código o descripción del producto. Los comodines `%`, `_` y `[` se escapan.
- `items`: códigos exactos de producto separados por coma o repetidos como parámetro (`?items=16065114,16495013` o `?items=16065114&items=16495013`). Admite hasta 200 códigos de hasta 30 caracteres cada uno.
- `bodega`: código numérico de hasta 4 dígitos; puede repetirse para seleccionar varias bodegas (`?bodega=1&bodega=5`). Admite hasta 200 códigos. Si se omite, incluye todas las bodegas.

Los filtros indicados se combinan con `AND`. Ejemplo:

```text
GET /api/v1/informat/stock/consolidado/?items=16065114,16495013&bodega=1&bodega=5
```

Respuesta:

```json
{
  "periodo": {"anio": 2026, "mes": 1},
  "bodegas": [
    {"codigo": "1", "nombre": "HUECHURABA"}
  ],
  "productos": [
    {
      "producto": "10010015",
      "descripcion": "GANCHERAS EXHIBIDORAS SWEET COOK",
      "bodega": "1",
      "bodega_nombre": "HUECHURABA",
      "stock_sistema": 10,
      "stock_virtual": 4,
      "stock_disponible": 6
    }
  ]
}
```

Cálculo:

- **Stock sistema (`stock_sistema`)**: suma de `EstExi1.EboStoAct` del producto en la bodega durante el último período disponible (`EstAno`, `EstMes` máximos de `EstExi1`).
- **Stock virtual o pendiente (`stock_virtual`)**: suma de lo pendiente en atenciones no emitidas (`ATECLIEN.AteEst = 0`) para el producto y bodega, agrupada por `ATECLIEN.AteBodCod` y `ATECLI2.BarCod`. Por línea de `ATECLI2` se considera `AteCanVen - AteCanDes - AteCanNCr - ATECANFOR`, sin permitir valores negativos por línea. Estas atenciones todavía no generan movimientos en `INVMOV`, por lo que no descuentan el stock del sistema.
- **Stock real disponible (`stock_disponible`)**: `stock_sistema - stock_virtual`. Se conserva el signo para evidenciar faltantes.
- **Descripción y bodega**: se completan desde `PRODUCTO.PrdDesTra` y `BODEGAS.BodNom`.

Se incluye toda combinación producto/bodega presente en el último período de `EstExi1` o en atenciones pendientes, aunque tenga stock cero. Si SQL Server o la conexión no están disponibles, la API responde `503` sin exponer detalles internos. La página `/stock/` muestra esta información en la única pestaña **Consolidado**; la pestaña de consulta individual fue retirada.
