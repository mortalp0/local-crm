import unittest

from streamlit.testing.v1 import AppTest


class EdicionFilasTests(unittest.TestCase):
    def test_directorio_continuo_y_regreso_con_filtros(self):
        app = AppTest.from_string("""
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import streamlit as st
from crm import core, config
from crm.ui import views

if "db" not in st.session_state:
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    st.session_state.db = db
    st.session_state['_crm_sqlite_connection'] = db
    with TemporaryDirectory() as carpeta, patch.object(config, "DATA_DIR", Path(carpeta)):
        core.init_db(db)
    for i in range(1, 16):
        core.crear_cliente(db, f"Cuenta {i:02}", "", "", "", "Prospecto")
views.vista_clientes(st.session_state.db)
""").run(timeout=25)
        self.assertFalse(app.exception)
        self.addCleanup(app.session_state.db.close)
        self.assertEqual(len([b for b in app.button if b.key.startswith("abrir_cuenta_")]), 15)
        self.assertFalse(app.dataframe)
        app.text_input(key="busqueda_clientes").input("Cuenta 15")
        app.multiselect(key="filtro_tipo_clientes").select("Prospecto").run()
        app.button(key="abrir_cuenta_15").click().run()
        self.assertEqual(app.selectbox(key="ficha_lead_id").value, 15)
        app.button_group(key="clientes_vista").set_value("Directorio").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.text_input(key="busqueda_clientes").value, "Cuenta 15")
        self.assertEqual(app.multiselect(key="filtro_tipo_clientes").value, ["Prospecto"])
        self.assertEqual(len(app.button), 3)

    def test_botones_de_contacto_y_proyecto(self):
        app = AppTest.from_string("""
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import streamlit as st
from crm import core, config
from crm.ui import views

if "db" not in st.session_state:
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    st.session_state.db = db
    st.session_state['_crm_sqlite_connection'] = db
    with TemporaryDirectory() as carpeta, patch.object(config, "DATA_DIR", Path(carpeta)):
        core.init_db(db)
    cid = core.crear_cliente(db, "Demo", "Ana", "", "", "Prospecto")
    core.crear_oportunidad(db, cid, "Red", core.CATEGORIAS_TI[0], core.ETAPAS[0], 100, 50, core.q_actual())
views._clientes_ficha(st.session_state.db, core.df_clientes(st.session_state.db))
""").run(timeout=25)
        self.assertFalse(app.exception)
        db = app.session_state.db
        self.addCleanup(db.close)
        for registro in ("contacto_1", "ficha_proyecto_1"):
            for accion in ("editar", "eliminar"):
                self.assertIsNotNone(app.button(key=f"{registro}_{accion}"))
        app.button(key="ficha_proyecto_1_eliminar").click().run()
        self.assertFalse(app.exception)
        self.assertIsNotNone(app.button(key="baja_proyecto_1"))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM oportunidades").fetchone()[0], 1)

    def test_editar_historial_por_id_y_cancelar_baja(self):
        app = AppTest.from_string("""
import sqlite3
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import streamlit as st
from crm import core, config
from crm.ui import views

if "db" not in st.session_state:
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    st.session_state.db = db
    st.session_state['_crm_sqlite_connection'] = db
    with TemporaryDirectory() as carpeta, patch.object(config, "DATA_DIR", Path(carpeta)):
        core.init_db(db)
    accion = db.execute("SELECT id FROM catalogo_acciones WHERE activa=1").fetchone()[0]
    for _ in range(13):
        core.crear_actividad(db, date.today(), None, accion, "Seguimiento")
views.vista_bitacora(st.session_state.db)
""").run(timeout=25)
        self.assertFalse(app.exception)
        db = app.session_state.db
        self.addCleanup(db.close)
        app.button(key="pag_historial_chevron_right").click().run()
        app.button(key="historial_1_extra").click().run()
        next(s for s in app.selectbox if s.label == "Categoría").select("Gestión interna")
        next(b for b in app.button if b.label == "Guardar").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(db.execute("SELECT categoria FROM actividades WHERE id=1").fetchone()[0], "Gestión interna")
        app.button(key="historial_1_editar").click().run()
        app.text_input(key="ed_not_1").input("Reunión interna")
        next(b for b in app.button if b.label == "Guardar cambios").click().run()
        self.assertEqual(db.execute("SELECT notas FROM actividades WHERE id=1").fetchone()[0], "Reunión interna")
        app.button(key="historial_1_eliminar").click().run()
        app.button(key="cancel_del_act_1").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM actividades").fetchone()[0], 13)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM actividades WHERE notas='Seguimiento'").fetchone()[0], 12)

