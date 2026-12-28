"""Copia de consulta del pedido I-NET con formato de impresión comercial."""

from io import BytesIO
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

AZUL = colors.HexColor('#1e3a5f')
ROJO = colors.HexColor('#e00000')
NEGRO = colors.black
MARGEN = 12 * mm
ANCHO = A4[0] - 2 * MARGEN
FUENTE = ParagraphStyle('pedido-texto', fontName='Helvetica', fontSize=7, leading=9)


def _texto(valor: object) -> str:
    return escape(str(valor).strip()) if valor is not None and str(valor).strip() else ''


def _numero(valor: object, decimales: int = 0) -> str:
    if valor is None or valor == '':
        return ''
    return f'{valor:,.{decimales}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def _fecha(valor: str | None) -> str:
    if not valor:
        return ''
    fecha, _, hora = valor.partition('T')
    anio, mes, dia = fecha.split('-')
    return f'{dia}-{mes}-{anio}' + (f' {hora[:8]}' if hora else '')


def _identificacion(datos: dict[str, Any]) -> tuple[str, object]:
    if datos.get('pedido'):
        return 'Pedido', datos['pedido']
    if datos.get('atencion'):
        return 'Atención', datos['atencion']
    raise ValueError('No hay un pedido ni una atención para generar el PDF.')


def _parrafo(lienzo: canvas.Canvas, texto: object, x: float, arriba: float,
             ancho: float, estilo: ParagraphStyle = FUENTE) -> float:
    parrafo = Paragraph(_texto(texto), estilo)
    _, alto = parrafo.wrap(ancho, A4[1])
    parrafo.drawOn(lienzo, x, arriba - alto)
    return alto


def _campo(lienzo: canvas.Canvas, titulo: str, valor: object, x: float, y: float,
           ancho: float, etiqueta: float = 74) -> None:
    lienzo.setFont('Helvetica-Bold', 7)
    lienzo.drawString(x, y, titulo)
    lienzo.setFont('Helvetica', 7)
    lienzo.drawString(x + etiqueta - 8, y, ':')
    _parrafo(lienzo, valor, x + etiqueta, y + 8, ancho - etiqueta)


def _encabezado(lienzo: canvas.Canvas, datos: dict[str, Any]) -> None:
    clase, numero = _identificacion(datos)
    marca = getattr(settings, 'PEDIDO_PDF_MARCA', '')
    logo = Path(settings.BASE_DIR) / 'frontend' / 'public' / 'LOGO-INVERSIERRA.png'
    if marca:
        lienzo.setFont('Helvetica-Bold', 17)
        lienzo.setFillColor(AZUL)
        lienzo.drawString(MARGEN + 2, 805, marca)
    elif logo.is_file():
        lienzo.drawImage(str(logo), MARGEN + 2, 789, width=132, height=27,
                         preserveAspectRatio=True, anchor='sw', mask='auto')
        lienzo.setFont('Helvetica-Bold', 8)
        lienzo.setFillColor(AZUL)
        lienzo.drawString(MARGEN + 3, 783, 'HOME')
    else:
        lienzo.setFont('Helvetica-Bold', 16)
        lienzo.setFillColor(AZUL)
        lienzo.drawString(MARGEN + 2, 801, f'{clase.upper()} DE VENTA')
    lienzo.setFillColor(NEGRO)
    empresa = [
        ('Razón Social', getattr(settings, 'PEDIDO_PDF_RAZON_SOCIAL', '')),
        ('Rut', getattr(settings, 'PEDIDO_PDF_RUT', '')),
        ('Dirección', getattr(settings, 'PEDIDO_PDF_DIRECCION', '')),
        ('Giro', getattr(settings, 'PEDIDO_PDF_GIRO', '')),
    ]
    for indice, (nombre, valor) in enumerate(empresa):
        _campo(lienzo, nombre, valor, MARGEN + 2, 762 - indice * 15, ANCHO * 0.73, 82)

    x = MARGEN + ANCHO * 0.73
    ancho_cuadro = ANCHO * 0.27
    lienzo.setStrokeColor(ROJO)
    lienzo.setLineWidth(2)
    lienzo.rect(x, 719, ancho_cuadro, 106)
    lienzo.setFillColor(ROJO)
    lienzo.setFont('Helvetica-Bold', 11)
    rut = getattr(settings, 'PEDIDO_PDF_RUT', '')
    lienzo.drawCentredString(x + ancho_cuadro / 2, 807, f'R.U.T.: {rut}' if rut else clase.upper())
    lienzo.drawCentredString(x + ancho_cuadro / 2, 789, clase.upper())
    lienzo.drawCentredString(x + ancho_cuadro / 2, 764, f'N.º {numero}')
    lienzo.setFont('Helvetica', 9)
    lienzo.drawCentredString(x + ancho_cuadro / 2, 746, _fecha(datos.get('fecha_ingreso')))
    lienzo.setFillColor(NEGRO)
    lienzo.setStrokeColor(NEGRO)

    cliente = datos['cliente']
    despacho = datos['despacho']
    entregas = [linea['fecha_entrega'] for linea in datos['detalle'] if linea.get('fecha_entrega')]
    entrega = _fecha(min(entregas)).split(' ')[0] if entregas else ''
    lienzo.setLineWidth(0.5)
    lienzo.rect(MARGEN, 600, ANCHO, 91)
    ancho_izquierdo = ANCHO * 0.60
    izquierda = [
        ('SEÑOR(ES)', cliente['nombre']),
        ('RUT', f"{cliente.get('rut', '')}    SUC: {cliente.get('secuencia', '')}"),
        ('GIRO', cliente.get('giro')),
        ('DIRECCIÓN', cliente.get('direccion')),
        ('COMUNA', cliente.get('comuna')),
        ('CIUDAD', cliente.get('ciudad')),
    ]
    derecha = [
        ('TELÉFONO', cliente.get('telefono')),
        ('COND. VENTA', datos['condicion']['nombre']),
        ('FECHA ENTREGA', entrega),
        ('VENDEDOR', datos['vendedor']['nombre']),
        ('N.º O/COMPRA', datos['oc']),
        ('N.º COTIZACIÓN', ''),
    ]
    for indice, (nombre, valor) in enumerate(izquierda):
        _campo(lienzo, nombre, valor, MARGEN + 4, 677 - indice * 14, ancho_izquierdo, 70)
    for indice, (nombre, valor) in enumerate(derecha):
        _campo(lienzo, nombre, valor, MARGEN + ancho_izquierdo + 4, 677 - indice * 14,
               ANCHO - ancho_izquierdo - 8, 78)
    lienzo.setFont('Helvetica-Bold', 7.5)
    lienzo.drawString(MARGEN + 3, 584, 'DIRECCIÓN DE DESPACHO :')
    _parrafo(lienzo, f"{despacho['direccion']}   {despacho['comuna']}   {despacho['ciudad']}",
             MARGEN + 118, 592, ANCHO - 122)


def _tabla(lienzo: canvas.Canvas, arriba: float, abajo: float) -> list[float]:
    proporciones = [0.11, 0.29, 0.055, 0.055, 0.08, 0.095, 0.06, 0.06, 0.09, 0.105]
    limites = [MARGEN]
    for ancho in proporciones:
        limites.append(limites[-1] + ANCHO * ancho)
    lienzo.setLineWidth(0.45)
    lienzo.rect(MARGEN, abajo, ANCHO, arriba - abajo)
    lienzo.line(MARGEN, arriba - 32, MARGEN + ANCHO, arriba - 32)
    for indice, x in enumerate(limites[1:-1], start=1):
        inicio = arriba - 16 if indice in (7, 8) else arriba
        lienzo.line(x, abajo, x, inicio)
    lienzo.line(limites[6], arriba - 16, limites[9], arriba - 16)
    lienzo.setFont('Helvetica-Bold', 7)
    lienzo.drawCentredString((limites[6] + limites[9]) / 2, arriba - 11, 'Descuentos')
    titulos = {0: 'Código', 1: 'Descripción', 2: 'Cajas', 3: 'EMB',
               4: 'Cantidad', 5: 'Unitario', 9: 'Total'}
    for indice, texto in titulos.items():
        lienzo.drawCentredString((limites[indice] + limites[indice + 1]) / 2,
                                arriba - 22, texto)
    for indice, texto in ((6, 'D1 %'), (7, 'D2 %'), (8, 'Valor Desctos')):
        lienzo.drawCentredString((limites[indice] + limites[indice + 1]) / 2,
                                arriba - 27, texto)
    return limites


def _fila(lienzo: canvas.Canvas, linea: dict[str, Any], limites: list[float],
          arriba: float) -> None:
    lienzo.setFont('Helvetica', 6.5)
    lienzo.drawRightString(limites[1] - 3, arriba - 10, str(linea['producto']))
    _parrafo(lienzo, linea['descripcion'], limites[1] + 3, arriba - 3,
             limites[2] - limites[1] - 6)
    numeros = {
        3: _numero(linea.get('embalajes')),
        4: _numero(linea['cantidad']),
        5: _numero(linea['precio']),
        6: f"{_numero(linea['descuento_uno'], 2)}%" if linea['descuento_uno'] is not None else '',
        7: f"{_numero(linea['descuento_dos'], 2)}%" if linea['descuento_dos'] is not None else '',
        8: _numero(linea.get('descuento_valor')),
        9: _numero(linea['total']),
    }
    for indice, texto in numeros.items():
        lienzo.drawRightString(limites[indice + 1] - 3, arriba - 10, texto)


def _pie(lienzo: canvas.Canvas, datos: dict[str, Any]) -> None:
    izquierdo = ANCHO * 0.57
    lienzo.setLineWidth(0.5)
    lienzo.rect(MARGEN, 27, izquierdo - 2, 171)
    lienzo.rect(MARGEN + izquierdo, 27, ANCHO - izquierdo, 171)
    lienzo.setFont('Helvetica-Bold', 9)
    lienzo.drawString(MARGEN + 5, 154, 'OBSERVACIONES :')
    y = 138.0
    for clave in ('glosa', 'observacion_uno', 'observacion_dos'):
        observacion = datos['otros'][clave]
        if observacion:
            alto = _parrafo(lienzo, observacion, MARGEN + 5, y, izquierdo - 14)
            y -= alto + 4
    if y < 32:
        raise ValueError('Las observaciones no caben en el formato de pedido.')
    y = 162.0
    for total in datos['totales']:
        if total['valor'] is None or (total['valor'] == 0 and total.get('codigo') != 200):
            continue
        _parrafo(lienzo, total['descripcion'], MARGEN + izquierdo + 10, y,
                 ANCHO - izquierdo - 87)
        lienzo.setFont('Helvetica', 8)
        lienzo.drawRightString(MARGEN + ANCHO - 9, y - 8,
                              f"$ {_numero(total['valor'])}")
        y -= 14
    if y < 31:
        raise ValueError('Los totales no caben en el formato de pedido.')


def generar_pdf_pedido(datos: dict[str, Any]) -> bytes:
    """Copia de consulta en A4; nunca reemplaza el documento original del ERP."""
    if datos['detalle_truncado'] or datos['totales_truncados']:
        raise ValueError('El documento supera el límite de líneas o totales para generar un PDF completo.')
    clase, numero = _identificacion(datos)
    buffer = BytesIO()
    lienzo = canvas.Canvas(buffer, pagesize=A4, pageCompression=1)
    lienzo.setTitle(f'{clase} {numero}')
    lienzo.setAuthor('INET IVS')
    _encabezado(lienzo, datos)
    arriba = 570.0
    limites = _tabla(lienzo, arriba, 203)
    y = arriba - 32
    for linea in datos['detalle']:
        parrafo = Paragraph(_texto(linea['descripcion']), FUENTE)
        _, alto_texto = parrafo.wrap(limites[2] - limites[1] - 6, A4[1])
        alto = max(19.0, alto_texto + 7)
        if y - alto < 203:
            lienzo.showPage()
            lienzo.setFont('Helvetica-Bold', 10)
            lienzo.drawString(MARGEN, 807, f'{clase} {numero} · continuación')
            arriba = 786
            limites = _tabla(lienzo, arriba, 203)
            y = arriba - 32
        _fila(lienzo, linea, limites, y)
        y -= alto
    _pie(lienzo, datos)
    lienzo.setFont('Helvetica', 6.5)
    lienzo.setFillColor(colors.HexColor('#475569'))
    lienzo.drawString(MARGEN, 16, 'Copia de consulta generada desde I-NET · No es un DTE SII')
    lienzo.save()
    return buffer.getvalue()
