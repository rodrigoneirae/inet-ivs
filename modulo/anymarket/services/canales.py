"""Identidad comercial de la tienda informada por AnyMarket."""

from typing import Any

from django.db.models import Case, QuerySet, TextField, When
from django.db.models.fields.json import KeyTextTransform


def codigo_canal(datos: dict[str, Any]) -> str:
    plataforma = datos.get('marketPlace')
    if not isinstance(plataforma, str):
        return ''
    if plataforma.strip().casefold() == 'shopify':
        tienda = datos.get('accountName')
        return tienda.strip() if isinstance(tienda, str) else ''
    return plataforma.strip()


def nombre_canal(codigo: str) -> str:
    return {
        'c52434-09': 'YAKU',
        'www-wens-cl': 'WENS',
        'portomenaje': 'PORTOMENAJE',
        'mercado_livre': 'MERCADO LIBRE',
    }.get(codigo.casefold(), codigo)


def con_canal(queryset: QuerySet) -> QuerySet:
    """Anota el código de tienda para filtrar y agrupar sin mezclar Shopify."""
    return queryset.annotate(codigo_canal=Case(
        When(datos__marketPlace__iexact='shopify', then=KeyTextTransform('accountName', 'datos')),
        default=KeyTextTransform('marketPlace', 'datos'),
        output_field=TextField(),
    ))
