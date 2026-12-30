import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook
from crm import config, core, imports


class OrigenTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        core.init_db(self.db)

    def test_alta_edicion(self):
        cid = core.crear_cliente(self.db, "Ejemplo", "", "", "", "Prospecto", "Redes sociales")
        self.assertEqual(core.df_clientes(self.db).iloc[0].origen_lead, "Redes sociales")
        core.actualizar_datos_lead(self.db, cid, "Ejemplo", "Prospecto", "Visita presencial")
        core.actualizar_datos_lead(self.db, cid, "Ejemplo", "Cliente")
        core.init_db(self.db)
        self.assertEqual(core.obtener_cliente(self.db, cid)["origen_lead"], "Visita presencial")

    def test_excel(self):
        wb = load_workbook(io.BytesIO(imports.plantilla_xlsx(self.db)))
        wb["Clientes"].append(["Demo", "", "", "", "Prospecto", "Formulario web"])
        buf = io.BytesIO()
        wb.save(buf)
        wb.close()
        hojas, _ = imports.leer_archivos_importacion([("demo.xlsx", buf.getvalue())])
        plan = imports.validar_importacion(self.db, hojas)
        with tempfile.TemporaryDirectory() as folder, patch.object(config, "DATA_DIR", Path(folder)):
            imports.ejecutar_importacion(self.db, plan)
        self.assertEqual(core.df_clientes(self.db).iloc[0].origen_lead, "Formulario web")
        hojas["Clientes"].drop(columns=["origen_lead"], inplace=True)
        plan = imports.validar_importacion(self.db, hojas, actualizar_clientes=True)
        self.assertFalse(plan["clientes"]["actualizar"])
