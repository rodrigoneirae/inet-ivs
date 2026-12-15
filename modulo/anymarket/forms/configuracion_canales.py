from django import forms
from django.db import DatabaseError

from modulo.informat.services.catalogos_comerciales import sucursal_para_bodega

from ..models import ConfiguracionCanalInet


class ConfiguracionCanalInetForm(forms.ModelForm):
    bodega = forms.IntegerField(required=False, min_value=1, max_value=99999)

    def __init__(self, *args: object, **kwargs: object) -> None:
        if args and args[0] is not None:
            datos = args[0].copy()
            instancia = kwargs.get('instance')
            if 'modo_cliente' not in datos:
                datos['modo_cliente'] = instancia.modo_cliente if isinstance(instancia, ConfiguracionCanalInet) else 'actual'
            if 'producto_despacho' not in datos:
                datos['producto_despacho'] = instancia.producto_despacho if isinstance(instancia, ConfiguracionCanalInet) else ''
            if 'forma_pago_cupon' not in datos:
                datos['forma_pago_cupon'] = (
                    instancia.forma_pago_cupon if isinstance(instancia, ConfiguracionCanalInet) else ''
                )
            if 'boleta_si_falta_tipo' not in datos:
                datos['boleta_si_falta_tipo'] = (
                    'true' if isinstance(instancia, ConfiguracionCanalInet) and instancia.boleta_si_falta_tipo else ''
                )
            args = (datos, *args[1:])
        super().__init__(*args, **kwargs)

    class Meta:
        model = ConfiguracionCanalInet
        fields = ['canal', 'lista_precio', 'forma_pago', 'forma_pago_cupon', 'vendedor',
                  'documento_boleta', 'documento_factura', 'bodega', 'activa',
                  'producto_despacho', 'modo_cliente', 'boleta_si_falta_tipo']

    def clean_producto_despacho(self) -> str:
        codigo = self.cleaned_data['producto_despacho'].strip()
        if codigo and (len(codigo) > 30 or not codigo.isascii() or not all(
            caracter.isalnum() or caracter in '-_.' for caracter in codigo
        )):
            raise forms.ValidationError('El código de despacho debe contener solo letras, números, guion, punto o guion bajo.')
        return codigo

    def clean(self) -> dict[str, object]:
        datos = super().clean()
        if (datos.get('forma_pago_cupon') is not None
                and datos.get('forma_pago_cupon') == datos.get('forma_pago')):
            self.add_error('forma_pago_cupon', 'La forma de pago CUPÓN debe ser distinta de la principal.')
        bodega = datos.get('bodega')
        lista = datos.get('lista_precio')
        if bodega is None:
            self.instance.sucursal = None
        elif isinstance(bodega, int) and isinstance(lista, int) and 1 <= lista <= 9999:
            try:
                self.instance.sucursal = sucursal_para_bodega(bodega, lista)
            except ValueError as exc:
                self.add_error('bodega', str(exc))
            except DatabaseError:
                self.add_error('bodega', 'No fue posible comprobar la bodega y lista en I-NET. Reintenta más tarde.')
        return datos

    def clean_canal(self) -> str:
        canal = self.cleaned_data['canal'].strip().lower()
        if not canal:
            raise forms.ValidationError('Ingresa el código original del canal AnyMarket.')
        return canal
