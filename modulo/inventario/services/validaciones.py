"""Validación del supervisor sobre resultados con diferencia o faltante.

El supervisor indica qué conteo corresponde: en una diferencia elige la parte
A o la contraparte B; en un faltante confirma el único conteo registrado.
Además puede corregir la cantidad real: si el conteo fue 45 pero en verdad
son 46, guarda la cantidad corregida y el resultado queda como coincidente
con ese valor. Se guarda una instantánea de las cantidades para que la
validación deje de aplicar si un turno reabierto cambia el conteo.

Los conteos de los capturadores (``Conteo``) nunca se modifican: la corrección
del supervisor vive solo en ``ValidacionConteo`` y el análisis sigue
mostrando los conteos originales de cada lado.
"""

from decimal import Decimal
from uuid import UUID

from django.contrib.auth.base_user import AbstractBaseUser
from django.db import transaction

from modulo.inventario.models import Inventario, Ubicacion, ValidacionConteo, Zona
from modulo.inventario.services.analisis import analizar

ESTADOS_VALIDABLES = ('diferencia', 'faltante')


class ErrorValidacion(Exception):
    """Solicitud de validación rechazada por el estado del resultado."""

    def __init__(self, mensaje: str, estado: int = 409) -> None:
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.estado = estado


@transaction.atomic
def validar_resultado(inventario: Inventario, ubicacion_public_id: UUID, producto: str,
                      usuario: AbstractBaseUser, origen: str = '',
                      cantidad: Decimal | None = None) -> dict[str, object]:
    """Marca como coincidente el conteo elegido sobre un resultado no coincidente o faltante.

    ``cantidad`` es la corrección del conteo real: si se envía, el resultado
    queda como coincidente con esa cantidad en lugar de la registrada.

    Esta función nunca escribe en ``Conteo``: los conteos originales de los
    capturadores son inmutables y la corrección queda solo en la validación.
    """
    inventario = Inventario.objects.select_for_update().get(pk=inventario.pk)
    if inventario.estado != Inventario.Estado.ABIERTO:
        raise ErrorValidacion('Inventario cerrado.')
    fila = next((item for item in analizar(inventario)
                 if item['ubicacion'] == str(ubicacion_public_id) and item['producto'] == producto), None)
    if fila is None:
        raise ErrorValidacion('Resultado no encontrado.', 404)
    if fila['validado']:
        return {'validado': True, 'estado': 'coincidente', 'resultado': fila}
    if fila['estado'] == 'pendiente':
        raise ErrorValidacion('El resultado está pendiente: finaliza los turnos antes de validarlo.')
    if fila['estado'] == 'coincidente':
        raise ErrorValidacion('El resultado ya es coincidente.')
    if fila['estado'] not in ESTADOS_VALIDABLES:
        raise ErrorValidacion('El resultado no se puede validar.')
    elegido, cantidad_registrada = _conteo_elegido(fila, (origen or '').strip().lower())
    ubicacion = Ubicacion.objects.select_related('zona').filter(public_id=ubicacion_public_id).first()
    if ubicacion is None:
        raise ErrorValidacion('Resultado no encontrado.', 404)
    correccion = _cantidad_corregida(cantidad, cantidad_registrada)
    ValidacionConteo.objects.update_or_create(
        inventario=inventario, ubicacion=ubicacion, producto_codigo=producto,
        defaults={
            'zona': ubicacion.zona,
            'estado_original': fila['estado'],
            'cantidad_a': _decimal(fila['a']),
            'cantidad_b': _decimal(fila['b']),
            'origen_validado': elegido,
            'cantidad_validada': _decimal(cantidad_registrada),
            'cantidad_corregida': correccion,
            'validado_por': usuario,
        },
    )
    validado = next(item for item in analizar(inventario)
                    if item['ubicacion'] == str(ubicacion_public_id) and item['producto'] == producto)
    return {'validado': True, 'estado': 'coincidente', 'resultado': validado}


def _conteo_elegido(fila: dict[str, object], origen: str) -> tuple[str, object]:
    """Valida que el origen elegido exista en el resultado y devuelve su cantidad."""
    if fila['estado'] == 'diferencia':
        if origen not in ('a', 'b'):
            raise ErrorValidacion('Indica qué conteo corresponde: parte A o contraparte B.', 400)
        return origen, fila[origen]
    lado = 'a' if fila['a'] is not None else 'b' if fila['b'] is not None else 'unico'
    if origen and origen != lado:
        raise ErrorValidacion('El conteo indicado no existe en este resultado.', 400)
    return lado, fila[lado]


def _cantidad_corregida(cantidad: object, cantidad_registrada: object) -> Decimal | None:
    """Normaliza la cantidad corregida: None si no se corrigió o si coincide con la registrada."""
    if cantidad is None:
        return None
    valor = _decimal(cantidad)
    if valor is None:
        return None
    if valor < Decimal('0'):
        raise ErrorValidacion('La cantidad corregida no puede ser negativa.', 400)
    if valor != valor.to_integral_value():
        raise ErrorValidacion('La cantidad corregida debe ser un número entero.', 400)
    if cantidad_registrada is not None and valor == _decimal(cantidad_registrada):
        return None
    return valor


@transaction.atomic
def limpiar_validaciones_zona(inventario: Inventario, zona_codigo: str) -> dict[str, object]:
    """Borra las validaciones de una zona del inventario para volver a validarlas.

    Solo elimina ``ValidacionConteo`` (decisión del supervisor). No modifica
    ``Conteo`` ni ningún dato capturado.
    """
    inventario = Inventario.objects.select_for_update().get(pk=inventario.pk)
    if inventario.estado != Inventario.Estado.ABIERTO:
        raise ErrorValidacion('Inventario cerrado.')
    zona = (zona_codigo or '').strip()
    if not zona:
        raise ErrorValidacion('Selecciona una zona.', 400)
    if not Zona.objects.filter(codigo=zona).exists():
        raise ErrorValidacion('Zona no encontrada.', 404)
    eliminadas, _ = ValidacionConteo.objects.filter(inventario=inventario, zona__codigo=zona).delete()
    return {'zona': zona, 'eliminadas': eliminadas}


def _decimal(valor: object) -> Decimal | None:
    return Decimal(str(valor)) if valor is not None else None
