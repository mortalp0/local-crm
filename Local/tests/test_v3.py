from unittest import TestCase
from tempfile import TemporaryDirectory
from pathlib import Path
from contextlib import closing
import sqlite3,io
from openpyxl import load_workbook
import pandas as pd
from crm.ui.studio import excel,backup
from crm.core import init_db,crear_cliente
from respaldo import validate,restore,snapshot

class V3Tests(TestCase):
    def test_excel(self):
        table=pd.DataFrame({'Cuenta':['=1+2','Prueba',None],'Monto':[12,400,20]})
        wb=load_workbook(io.BytesIO(excel({'Cuentas':table,'Resumen':table})))
        self.assertEqual(wb.sheetnames,['Cuentas','Resumen'])
        self.assertEqual(wb.active['A2'].data_type,'s')
        self.assertEqual(wb.active['B3'].value,400)
        self.assertEqual(wb.active.freeze_panes,'B2')
        wb.close()

    def test_cycle(self):
        with TemporaryDirectory() as td:
            root=Path(td)
            path=root/'Datos'/'crm.db'
            path.parent.mkdir()
            with closing(sqlite3.connect(path)) as c:
                c.row_factory=sqlite3.Row
                init_db(c)
                crear_cliente(c,'Ejemplo','','','','Prospecto')
                first=backup(c,root/'Respaldos')
                crear_cliente(c,'Otra','','','','Cliente')
            second=snapshot(path,root/'Respaldos')
            previous=restore(root,first)
            self.assertEqual(validate(first),validate(path))
            self.assertEqual(validate(previous),validate(second))
            self.assertEqual(validate(previous)[1]['clientes'],2)
            self.assertEqual(validate(path)[1]['clientes'],1)

    def test_reject_empty(self):
        with TemporaryDirectory() as td:
            p=Path(td)/'test.db'
            p.touch()
            with self.assertRaises(RuntimeError):validate(p)

    def test_reject_unknown(self):
        with TemporaryDirectory() as td:
            root=Path(td)
            (root/'Respaldos').mkdir()
            p=root/'Respaldos'/'otro.db'
            with closing(sqlite3.connect(p)) as c:c.execute('CREATE TABLE otro(id INTEGER)')
            with self.assertRaises(sqlite3.Error):restore(root,p)
            self.assertFalse((root/'Datos'/'crm.db').exists())
