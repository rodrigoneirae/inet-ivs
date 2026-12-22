from django import forms

from modulo.inventario.models import Asignacion


class BodegaForm(forms.Form):
    codigo = forms.CharField(max_length=30)
    nombre = forms.CharField(max_length=120)


class ZonaForm(forms.Form):
    bodega = forms.UUIDField()
    codigo = forms.CharField(max_length=30)
    nombre = forms.CharField(max_length=120)


class UbicacionForm(forms.Form):
    zona = forms.UUIDField()
    codigo = forms.CharField(max_length=40)


class InventarioForm(forms.Form):
    nombre = forms.CharField(max_length=120)

    def clean(self) -> dict[str, object]:
        data = super().clean()
        bodegas = self.data.get('bodegas', self.data.get('bodega'))
        if isinstance(bodegas, str):
            bodegas = [bodegas]
        if (not isinstance(bodegas, list) or not 1 <= len(bodegas) <= 20
                or any(not isinstance(codigo, str) or not codigo.strip()
                       or len(codigo.strip()) > 30 for codigo in bodegas)
                or len({codigo.strip() for codigo in bodegas}) != len(bodegas)):
            raise forms.ValidationError('Selecciona entre 1 y 20 bodegas distintas.')
        data['bodegas'] = [codigo.strip() for codigo in bodegas]
        return data


class AsignacionForm(forms.Form):
    usuario = forms.CharField(max_length=150, required=False)
    dispositivo = forms.UUIDField(required=False)
    zona = forms.CharField(max_length=30, required=False)
    tipo = forms.ChoiceField(choices=Asignacion.Tipo.choices)

    def clean(self) -> dict[str, object]:
        data = super().clean()
        if bool(data.get('usuario')) == bool(data.get('dispositivo')):
            raise forms.ValidationError('Indica un usuario o un capturador.')
        return data


class TurnoForm(forms.Form):
    """Reconfiguración de la zona y el tipo de conteo de un turno."""

    zona = forms.CharField(max_length=30)
    tipo = forms.ChoiceField(choices=Asignacion.Tipo.choices, required=False)


class ConteoForm(forms.Form):
    evento = forms.UUIDField()
    zona = forms.CharField(max_length=30, required=False)
    ubicacion = forms.CharField(max_length=40, required=False)
    producto = forms.CharField(max_length=30)
    cantidad = forms.DecimalField(max_digits=15, decimal_places=3, min_value=0.001)


class ValidacionForm(forms.Form):
    ubicacion = forms.UUIDField()
    producto = forms.CharField(max_length=30, strip=True)
    origen = forms.ChoiceField(choices=Asignacion.Tipo.choices, required=False)
    cantidad = forms.IntegerField(min_value=0, required=False)


class ZonaValidacionForm(forms.Form):
    zona = forms.CharField(max_length=30, strip=True)


class PaginaForm(forms.Form):
    pagina = forms.IntegerField(min_value=1, required=False)
    tamano = forms.IntegerField(min_value=1, max_value=500, required=False)


class CorteFiltroForm(PaginaForm):
    linea = forms.CharField(max_length=50, strip=True, required=False)
    buscar = forms.CharField(max_length=120, strip=True, required=False)
