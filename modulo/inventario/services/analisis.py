from collections import defaultdict
from decimal import Decimal

from django.contrib.auth.base_user import AbstractBaseUser
from django.db.models import Prefetch, QuerySet

from modulo.inventario.models import (Asignacion, Conteo, Inventario, ProductoSnapshot,
                                       ValidacionConteo)


def analizar(inventario: Inventario) -> list[dict[str, object]]:
    """Compare totals by location and product, never across distinct locations."""
    asignaciones: QuerySet[Asignacion] = inventario.asignaciones.select_related(
        'ubicacion', 'ubicacion__zona', 'zona', 'usuario', 'usuario__capturador_inventario',
    ).prefetch_related(Prefetch('conteos', queryset=Conteo.objects.select_related('ubicacion__zona'))).order_by('ubicacion_id', 'tipo')
    por_zona: dict[tuple[str, int], dict[str, Asignacion]] = defaultdict(dict)
    for asignacion in asignaciones:
        clave = (('zona', asignacion.zona_id) if asignacion.zona_id else
                 ('ubicacion', asignacion.ubicacion_id) if asignacion.ubicacion_id else ('global', inventario.pk))
        por_zona[clave][asignacion.tipo] = asignacion
    validaciones = {
        (validacion.ubicacion_id, validacion.producto_codigo): validacion
        for validacion in ValidacionConteo.objects.filter(inventario=inventario).select_related(
            'validado_por', 'validado_por__capturador_inventario')
    }
    resultados: list[dict[str, object]] = []
    for turnos in por_zona.values():
        unico = turnos.get(Asignacion.Tipo.UNICO)
        a = turnos.get(Asignacion.Tipo.A)
        b = turnos.get(Asignacion.Tipo.B)
        totales: dict[tuple[int, int, str], dict[str, Decimal]] = defaultdict(dict)
        ubicaciones: dict[object, object] = {}
        for turno in turnos.values():
            for conteo in turno.conteos.all():
                ubicacion = conteo.ubicacion or turno.ubicacion
                ubicaciones[ubicacion.pk] = ubicacion
                clave = (ubicacion.zona_id, ubicacion.pk, conteo.producto_codigo)
                anterior = totales[clave].get(turno.tipo, Decimal('0'))
                totales[clave][turno.tipo] = anterior + conteo.cantidad
        for (_, ubicacion_id, producto), cantidades in sorted(totales.items()):
            ubicacion = ubicaciones[ubicacion_id]
            cantidad_a = cantidades.get(Asignacion.Tipo.A)
            cantidad_b = cantidades.get(Asignacion.Tipo.B)
            cantidad_unica = cantidades.get(Asignacion.Tipo.UNICO)
            if unico:
                estado = 'coincidente' if unico.finalizada_en else 'pendiente'
            elif not a or not b or not a.finalizada_en or not b.finalizada_en:
                estado = 'pendiente'
            elif cantidad_a is None or cantidad_b is None:
                estado = 'faltante'
            elif cantidad_a == cantidad_b:
                estado = 'coincidente'
            else:
                estado = 'diferencia'
            estado_original = estado
            validacion = validaciones.get((ubicacion_id, producto))
            validado = _validacion_vigente(validacion, estado_original, cantidad_a, cantidad_b)
            if validado:
                estado = 'coincidente'
            resultados.append({
                'ubicacion': str(ubicacion.public_id),
                'ubicacion_codigo': ubicacion.codigo,
                'zona': ubicacion.zona.codigo,
                'zona_nombre': ubicacion.zona.nombre,
                'producto': producto,
                'a': str(cantidad_a) if cantidad_a is not None else None,
                'b': str(cantidad_b) if cantidad_b is not None else None,
                'unico': str(cantidad_unica) if cantidad_unica is not None else None,
                'contador_a': _nombre_turno(a) if cantidad_a is not None else None,
                'contador_b': _nombre_turno(b) if cantidad_b is not None else None,
                'contador_unico': _nombre_turno(unico) if cantidad_unica is not None else None,
                'estado': estado,
                'estado_original': estado_original,
                'validado': validado,
                'validado_en': validacion.validado_en.isoformat() if validado else None,
                'validado_por': _nombre_usuario(validacion.validado_por) if validado else None,
                'origen_validado': (validacion.origen_validado or None) if validado else None,
                'cantidad_validada': (str(validacion.cantidad_validada)
                                      if validado and validacion.cantidad_validada is not None else None),
                'cantidad_corregida': (str(validacion.cantidad_corregida)
                                       if validado and validacion.cantidad_corregida is not None else None),
            })
    descripciones: dict[str, str] = dict(ProductoSnapshot.objects.filter(
        codigo__in={str(fila['producto']) for fila in resultados},
    ).values_list('codigo', 'descripcion'))
    for fila in resultados:
        fila['descripcion'] = descripciones.get(str(fila['producto']), '')
    return resultados


def _validacion_vigente(validacion: ValidacionConteo | None, estado: str,
                        cantidad_a: Decimal | None, cantidad_b: Decimal | None) -> bool:
    """La validación solo aplica al resultado exacto que revisó el supervisor."""
    if validacion is None or validacion.estado_original != estado:
        return False
    return validacion.cantidad_a == cantidad_a and validacion.cantidad_b == cantidad_b


def _nombre_turno(turno: Asignacion | None) -> str | None:
    if turno is None:
        return None
    return _nombre_usuario(turno.usuario)


def _nombre_usuario(usuario: AbstractBaseUser) -> str:
    capturador = getattr(usuario, 'capturador_inventario', None)
    return capturador.nombre if capturador else usuario.get_username()
