from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from ..services.catalogos_comerciales import consultar_catalogos_comerciales, sucursal_para_bodega


class CatalogosComercialesTests(SimpleTestCase):
    def test_consulta_maestros_correctos_y_limpia_nombres(self) -> None:
        cursor = MagicMock()
        cursor.fetchall.side_effect = [
            [(1, ' General  '), (60, None)], [(0, 'Efectivo  ')], [(0, ' Contado  ')],
            [(12345678, ' Vendedor prueba  ')],
            [(720, ' Boleta  ', 39), (775, ' Factura ', 33)],
            [(5, ' Tienda Huechuraba ', 2)],
        ]
        with patch('modulo.informat.services.catalogos_comerciales.connections') as conexiones:
            conexiones['sqlserver'].cursor.return_value.__enter__.return_value = cursor
            datos = consultar_catalogos_comerciales()
        self.assertEqual(datos, {
            'listas_precio': [{'codigo': 1, 'nombre': 'General'}, {'codigo': 60, 'nombre': ''}],
            'formas_pago': [{'codigo': 0, 'nombre': 'Efectivo'}],
            'condiciones_venta': [{'codigo': 0, 'nombre': 'Contado'}],
            'vendedores': [{'codigo': 12345678, 'nombre': 'Vendedor prueba'}],
            'documentos_boleta': [{'codigo': 720, 'nombre': 'Boleta'}],
            'documentos_factura': [{'codigo': 775, 'nombre': 'Factura'}],
            'bodegas': [{'codigo': 5, 'nombre': 'Tienda Huechuraba', 'sucursal': 2}],
        })
        consultas = [llamada.args[0] for llamada in cursor.execute.call_args_list]
        self.assertIn('dbo.LISTPREC', consultas[0])
        self.assertIn('dbo.TIPCANCE', consultas[1])
        self.assertIn('COALESCE(TccInacti, 0) = 0', consultas[1])
        self.assertIn('dbo.CONDVENT', consultas[2])
        self.assertIn('dbo.VENDORES', consultas[3])
        self.assertIn('a.AnaTip = v.VenTip', consultas[3])
        self.assertIn("v.VenTip = 1 AND v.VenSec = 0 AND v.VenEst = 'A'", consultas[3])
        self.assertIn('DocEst = 1 AND DOCCODSII IN (33, 39)', consultas[4])

    def test_maestros_vacios(self) -> None:
        with patch('modulo.informat.services.catalogos_comerciales.connections') as conexiones:
            cursor = conexiones['sqlserver'].cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = []
            self.assertEqual(consultar_catalogos_comerciales(), {
                'listas_precio': [], 'formas_pago': [], 'condiciones_venta': [], 'vendedores': [],
                'documentos_boleta': [], 'documentos_factura': [],
                'bodegas': [],
            })

    def test_valida_bodega_y_lista_por_sucursal_con_parametros(self) -> None:
        for sucursal_lista in (None, 0, 2):
            with self.subTest(sucursal_lista=sucursal_lista), patch(
                'modulo.informat.services.catalogos_comerciales.connections',
            ) as conexiones:
                cursor = conexiones['sqlserver'].cursor.return_value.__enter__.return_value
                cursor.fetchone.side_effect = [(2,), (sucursal_lista,)]
                self.assertEqual(sucursal_para_bodega(5, 900), 2)
                self.assertEqual(cursor.execute.call_args_list[0].args[1], [5])
                self.assertEqual(cursor.execute.call_args_list[1].args[1], [900])

    def test_rechaza_bodega_o_lista_inexistente_y_sucursales_incompatibles(self) -> None:
        for filas in ([None], [(None,)], [(100,)], [(2,), None], [(1,), (2,)]):
            with self.subTest(filas=filas), patch(
                'modulo.informat.services.catalogos_comerciales.connections',
            ) as conexiones:
                cursor = conexiones['sqlserver'].cursor.return_value.__enter__.return_value
                cursor.fetchone.side_effect = filas
                with self.assertRaises(ValueError):
                    sucursal_para_bodega(5, 900)
