from django.apps import AppConfig


class InformatConfig(AppConfig):
    name = 'modulo.informat'
    verbose_name = 'Informat'

    def ready(self) -> None:
        from . import checks  # noqa: F401  # Registra las comprobaciones de configuración.
