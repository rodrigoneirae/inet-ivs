"""Informe PDF vertical del análisis A/B por zona y ubicación.

El informe es de un solo tipo de resultado: faltantes o no coincidentes. Cada
tabla es plana con Bodega, Zona y Posición, y muestra siempre las dos columnas
de conteo (Conteo A y Conteo B), dejando «—» en el lado no contado.
"""

from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from modulo.inventario.models import Inventario
from modulo.inventario.services.analisis import analizar

SECCIONES = {
    'diferencia': 'No coincidentes',
    'faltante': 'Faltantes',
}
COLOR_ENCABEZADO = colors.HexColor('#2E86C1')
COLOR_TITULO = colors.HexColor('#1e293b')
COLOR_LINEA = colors.HexColor('#d7dde5')
COLOR_FONDO = colors.HexColor('#f2f5f8')
MARGEN = 15 * mm


class _CanvasNumerado(canvas.Canvas):
    """Agrega numeración de páginas al informe."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, object]] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._saved_page_states)
        for estado in self._saved_page_states:
            self.__dict__.update(estado)
            self.setFont('Helvetica', 7.5)
            self.setFillColor(colors.HexColor('#64748b'))
            self.drawRightString(A4[0] - MARGEN, 8 * mm,
                                 f'Página {self._pageNumber} de {total}')
            super().showPage()
        super().save()


def generar_informe(inventario: Inventario, zona: str | None = None,
                    estado: str = 'diferencia') -> bytes:
    """Construye el PDF vertical solo con faltantes o no coincidentes."""
    if estado not in SECCIONES:
        raise ValueError('Tipo de informe inválido.')
    resultados = [fila for fila in analizar(inventario) if fila['estado'] == estado]
    if zona:
        resultados = [fila for fila in resultados if fila['zona'] == zona]
    resultados.sort(
        key=lambda fila: (str(fila['zona']), str(fila['ubicacion_codigo']), str(fila['producto'])),
    )
    bodega = inventario.bodega.nombre or inventario.bodega.codigo
    titulo = SECCIONES[estado]
    buffer = BytesIO()
    estilos = _estilos()
    documento = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=MARGEN, rightMargin=MARGEN,
        topMargin=12 * mm, bottomMargin=14 * mm, title=f'Informe de {titulo.lower()}',
        author='INET IVS',
    )
    elementos: list[object] = [
        Paragraph(f'Informe de {titulo.lower()}', estilos['titulo']),
        Paragraph(
            f'Inventario: {escape(inventario.nombre)} · Bodega: {escape(_bodegas(inventario))} · '
            + (f'Zona: {escape(zona)} · ' if zona else '')
            + f'Generado: {timezone.localtime().strftime("%d-%m-%Y %H:%M")}',
            estilos['subtitulo'],
        ),
        Spacer(1, 4 * mm),
    ]
    if not resultados:
        elementos.append(Paragraph('Sin resultados en esta categoría.', estilos['vacio']))
    else:
        elementos.append(_tabla_seccion(resultados, bodega, estilos))
    documento.build(elementos, onFirstPage=_pie, onLaterPages=_pie,
                    canvasmaker=_CanvasNumerado)
    return buffer.getvalue()


def _pie(canvas_pdf: canvas.Canvas, documento: SimpleDocTemplate) -> None:
    canvas_pdf.saveState()
    canvas_pdf.setFont('Helvetica', 7.5)
    canvas_pdf.setFillColor(colors.HexColor('#64748b'))
    canvas_pdf.drawString(MARGEN, 8 * mm, 'INET IVS · Inventario físico · Análisis A/B')
    canvas_pdf.restoreState()


def _bodegas(inventario: Inventario) -> str:
    codigos = [bodega.codigo for bodega in inventario.bodegas.all()]
    return ', '.join(codigos) if codigos else inventario.bodega.codigo


def _estilos() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        'titulo': ParagraphStyle('TituloInventario', parent=base['Title'], fontSize=16, leading=20,
                                 alignment=0, textColor=COLOR_TITULO, spaceAfter=2 * mm),
        'subtitulo': ParagraphStyle('SubtituloInventario', parent=base['Normal'], fontSize=8.5, leading=11,
                                    textColor=colors.HexColor('#475569')),
        'seccion': ParagraphStyle('SeccionInventario', parent=base['Heading2'], fontSize=12, leading=15,
                                  textColor=COLOR_TITULO, spaceBefore=2 * mm),
        'celda': ParagraphStyle('CeldaInventario', parent=base['Normal'], fontSize=8, leading=10),
        'descripcion': ParagraphStyle('DescripcionInventario', parent=base['Normal'], fontSize=7.5,
                                      leading=9),
        'encabezado': ParagraphStyle('EncabezadoInventario', parent=base['Normal'], fontSize=8, leading=10,
                                     fontName='Helvetica-Bold', textColor=colors.white),
        'vacio': ParagraphStyle('VacioInventario', parent=base['Normal'], fontSize=8.5, leading=11,
                                textColor=colors.HexColor('#64748b'), fontStyle='italic'),
    }


def _tabla_seccion(filas: list[dict[str, object]], bodega: str,
                   estilos: dict[str, ParagraphStyle]) -> Table:
    encabezados = ('Bodega', 'Zona', 'Posición', 'Producto', 'Descripción', 'Conteo A', 'Conteo B')
    anchos = [25 * mm, 16 * mm, 26 * mm, 22 * mm, 51 * mm, 20 * mm, 20 * mm]
    datos = [[_celda(texto, estilos['encabezado']) for texto in encabezados]]
    for fila in filas:
        datos.append(_fila_base(fila, bodega, estilos, anchos[4]) + [
            _celda(_cantidad(fila['a']), estilos['celda']),
            _celda(_cantidad(fila['b']), estilos['celda']),
        ])
    tabla = Table(datos, colWidths=anchos, repeatRows=1)
    tabla.setStyle(_estilo_tabla())
    return tabla


def _fila_base(fila: dict[str, object], bodega: str,
               estilos: dict[str, ParagraphStyle], ancho_descripcion: float) -> list[Paragraph]:
    return [
        _celda(bodega, estilos['celda']),
        _celda(fila['zona'], estilos['celda']),
        _celda(fila['ubicacion_codigo'], estilos['celda']),
        _celda(fila['producto'], estilos['celda']),
        _celda_descripcion(fila['descripcion'], estilos['descripcion'], ancho_descripcion),
    ]


def _celda_descripcion(valor: object, estilo: ParagraphStyle,
                       ancho_disponible: float) -> Paragraph:
    """Ajusta el tamaño de la descripción para intentar mantenerla en una línea."""
    texto = _texto(valor)
    disponible = ancho_disponible - 8
    base = estilo.fontSize or 7.5
    ancho = stringWidth(texto, estilo.fontName, base)
    tamano = base
    if ancho > disponible and ancho > 0:
        tamano = max(5.0, base * disponible / ancho)
    ajustado = ParagraphStyle(
        f'{estilo.name}Ajustado', parent=estilo, fontSize=tamano,
        leading=max(tamano + 1.5, 6.5),
    )
    return _celda(texto, ajustado)


def _estilo_tabla() -> TableStyle:
    return TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), COLOR_ENCABEZADO),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, COLOR_FONDO]),
        ('LINEBELOW', (0, 0), (-1, 0), 0.4, COLOR_ENCABEZADO),
        ('LINEBELOW', (0, 1), (-1, -1), 0.4, COLOR_LINEA),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ])


def _celda(valor: object, estilo: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(_texto(valor)), estilo)


def _texto(valor: object) -> str:
    return '—' if valor is None or valor == '' else str(valor)


def _cantidad(valor: object) -> str:
    if valor is None:
        return '—'
    texto = str(valor)
    return texto.rstrip('0').rstrip('.') if '.' in texto else texto
