import sqlite3
import tempfile
import unittest
from pathlib import Path
from datetime import date

import pandas as pd

import app
from crm import config


class CrmIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.old_globals = (config.APP_DIR, config.DATA_DIR, config.DB_PATH)
        config.APP_DIR = self.root
        config.DATA_DIR = self.root / "data"
        config.DATA_DIR.mkdir()
        config.DB_PATH = config.DATA_DIR / "crm.db"

        self.conn = sqlite3.connect(str(config.DB_PATH))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")

    def tearDown(self):
        self.conn.close()
        config.APP_DIR, config.DATA_DIR, config.DB_PATH = self.old_globals
        self.temp.cleanup()

    def test_normalizes_legacy_contacts_and_preserves_empty_accounts(self):
        legacy = sqlite3.connect(str(config.DB_PATH))
        legacy.executescript("""
            CREATE TABLE clientes (
                id INTEGER PRIMARY KEY, nombre_empresa TEXT NOT NULL, contacto TEXT,
                email TEXT, telefono TEXT, tipo TEXT NOT NULL DEFAULT 'Prospecto', creado_en TEXT NOT NULL
            );
            INSERT INTO clientes VALUES (1,'Cuenta con contacto','Ana','ana@example.com','555','Cliente','2026-01-01');
            INSERT INTO clientes VALUES (2,'Cuenta sin contacto','','','','Prospecto','2026-01-01');
        """)
        legacy.close()
        app.init_db(self.conn)
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(clientes)")}
        self.assertFalse({"contacto", "email", "telefono"} & columns)
        contact = self.conn.execute("SELECT nombre,email,telefono,principal FROM contactos").fetchone()
        self.assertEqual(tuple(contact), ("Ana", "ana@example.com", "555", 1))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM contactos").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_guards_opportunity_probability_and_contact_account_match(self):
        app.init_db(self.conn)
        lead_a = app.crear_cliente(self.conn, "Cuenta A", "Ana", "ana@example.com", "", "Prospecto")
        lead_b = app.crear_cliente(self.conn, "Cuenta B", "Beto", "beto@example.com", "", "Prospecto")
        contact_a = self.conn.execute(
            "SELECT id FROM contactos WHERE cliente_id=?", (lead_a,)
        ).fetchone()[0]
        with self.assertRaises(sqlite3.IntegrityError):
            app.crear_oportunidad(
                self.conn, lead_b, "Proyecto", app.CATEGORIAS_TI[0], app.ETAPAS[0],
                100, 50, app.q_actual(), contacto_id=contact_a,
            )
        self.conn.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            app.crear_oportunidad(
                self.conn, lead_b, "Proyecto", app.CATEGORIAS_TI[0], app.ETAPAS[0],
                100, 101, app.q_actual(),
            )
        self.conn.rollback()

    def test_client_without_known_contact_remains_valid(self):
        app.init_db(self.conn)
        lead = app.crear_cliente(self.conn, "Sin datos", "", "", "", "Prospecto")
        row = app.df_clientes(self.conn).query("id == @lead").iloc[0]
        self.assertEqual(row["contacto"], "")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM contactos WHERE cliente_id=?", (lead,)).fetchone()[0], 0)

    def test_first_run_creates_empty_database(self):
        app.asegurar_base_local()
        app.init_db(self.conn)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0], 0)

    def test_csv_escapes_formula_like_text_and_keeps_numeric_values(self):
        data = app.csv_bytes(pd.DataFrame({"texto": ["=1+1", " cliente", "normal"], "monto": [1.25, 2.0, 3.0]}))
        contenido = data.decode("utf-8-sig")
        self.assertIn("'=1+1", contenido)
        self.assertIn("1.25", contenido)
        self.assertIn(" cliente", contenido)

    def test_svg_upload_filter_blocks_active_content(self):
        self.assertTrue(app.svg_seguro(b'<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>'))
        self.assertFalse(app.svg_seguro(b'<svg onload="alert(1)"/>'))
        self.assertFalse(app.svg_seguro(b'<svg><script>alert(1)</script></svg>'))

    def test_app_version_is_documented(self):
        changelog = Path(__file__).resolve().parents[2] / "Docs" / "CHANGELOG.md"
        self.assertIn(app.APP_VERSION, changelog.read_text(encoding="utf-8"))

    def test_ai_and_project_attribution_are_documented(self):
        self.assertEqual(app.AUTOR_PROYECTO, "Ing. Manuel Eduardo Pabón Rodrigo")
        self.assertIn("CRM", app.USO_PROYECTO)
        self.assertEqual({item["herramienta"] for item in app.HERRAMIENTAS_IA},
                         {"Claude (Anthropic)", "OpenAI Codex"})
        claude = next(item for item in app.HERRAMIENTAS_IA if item["herramienta"] == "Claude (Anthropic)")
        self.assertIn("5.5", claude["version"])
        self.assertIn("Medio", claude["razonamiento"])
        disclosure = Path(__file__).resolve().parents[2] / "Docs" / "AI_DISCLOSURE.md"
        self.assertTrue(disclosure.is_file())
        self.assertIn("no quedó registrado", disclosure.read_text(encoding="utf-8").lower())

    def test_contact_add_edit_delete_flow(self):
        app.init_db(self.conn)
        lead = app.crear_cliente(self.conn, "Cuenta CRUD", "", "", "", "Prospecto")
        original = app.df_editor_contactos(self.conn, lead)
        nuevo = pd.DataFrame([{
            "id": None, "nombre": "Contacto Uno", "puesto": "Compras",
            "email": "uno@example.com", "telefono": "5550101", "principal": True,
        }], columns=original.columns)
        creado = pd.concat([original, nuevo], ignore_index=True)
        self.assertEqual(app.validar_contactos_editados(creado), [])
        app.guardar_contactos_lead(self.conn, lead, original, creado)
        original = app.df_editor_contactos(self.conn, lead)
        editado = original.copy()
        editado.loc[0, "telefono"] = "5550202"
        app.guardar_contactos_lead(self.conn, lead, original, editado)
        self.assertEqual(app.df_editor_contactos(self.conn, lead).iloc[0]["telefono"], "5550202")
        original = app.df_editor_contactos(self.conn, lead)
        app.guardar_contactos_lead(self.conn, lead, original, original.iloc[0:0].copy())
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM contactos WHERE cliente_id=?", (lead,)).fetchone()[0], 0)

    def test_opportunity_add_edit_delete_flow(self):
        app.init_db(self.conn)
        lead = app.crear_cliente(self.conn, "Cuenta pipeline", "", "", "", "Prospecto")
        oid = app.crear_oportunidad(
            self.conn, lead, "Proyecto CRUD", app.CATEGORIAS_TI[0], app.ETAPAS[0],
            2500, 10, app.q_actual(), contacto_id=None,
        )
        app.actualizar_oportunidad(
            self.conn, oid, lead, "Proyecto actualizado", app.CATEGORIAS_TI[1], app.ETAPAS[1],
            3500, 30, app.q_actual(), contacto_id=None,
        )
        self.assertEqual(app.obtener_oportunidad(self.conn, oid)["proyecto"], "Proyecto actualizado")
        app.eliminar_oportunidad(self.conn, oid)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM oportunidades WHERE id=?", (oid,)).fetchone()[0], 0)

    def test_activity_and_task_add_edit_delete_flow(self):
        app.init_db(self.conn)
        lead = app.crear_cliente(self.conn, "Cuenta seguimiento", "", "", "", "Prospecto")
        accion = self.conn.execute("SELECT id FROM catalogo_acciones ORDER BY id LIMIT 1").fetchone()[0]
        actividad = app.crear_actividad(self.conn, date.today(), lead, accion, "Nota inicial")
        app.actualizar_actividad(self.conn, actividad, date.today(), lead, accion, "Nota actualizada")
        self.assertEqual(self.conn.execute("SELECT notas FROM actividades WHERE id=?", (actividad,)).fetchone()[0], "Nota actualizada")
        app.eliminar_actividad(self.conn, actividad)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM actividades WHERE id=?", (actividad,)).fetchone()[0], 0)

        tarea = app.crear_tarea(self.conn, lead, "Llamar al cliente", date.today().isoformat(), "Pendiente", "Media")
        app.actualizar_tarea(self.conn, tarea, lead, "Enviar propuesta", date.today().isoformat(), "Completada", "Alta")
        self.assertEqual(self.conn.execute("SELECT estado FROM tareas WHERE id=?", (tarea,)).fetchone()[0], "Completada")
        app.eliminar_tarea(self.conn, tarea)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM tareas WHERE id=?", (tarea,)).fetchone()[0], 0)

    def test_selected_record_actions_are_explicit_in_ui(self):
        source = (Path(app.__file__).parent / "crm" / "ui" / "views.py").read_text(encoding="utf-8")
        source += (Path(app.__file__).parent / "crm" / "imports.py").read_text(encoding="utf-8")
        for label in ("Agregar contacto", "Agregar oportunidad", "Confirmar eliminación",
                      "Confirmo eliminar este contacto", "Cambiar categoría"):
            self.assertIn(label, source)
        for selector in ("sel_contacto_crud_", "sel_oport_crud_", "sel_accion_pipeline",
                         "sel_tarea_editar", "hist_actividad"):
            self.assertNotIn(selector, source)
        self.assertNotIn("st.data_editor(", source)


if __name__ == "__main__":
    unittest.main()
