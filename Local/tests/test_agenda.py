import sqlite3
import unittest
from datetime import date
from crm import core
from crm.ui import studio


class AgendaTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        core.init_db(self.db)
        self.db.execute("INSERT INTO clientes(nombre_empresa,creado_en) VALUES ('Demo',CURRENT_TIMESTAMP)")
        self.t = core.crear_tarea(self.db, 1, "Visitar", "2020-01-01", "Pendiente", "Media")
        self.a = self.db.execute("SELECT id FROM catalogo_acciones WHERE activa=1").fetchone()[0]

    def test_contacto_en_agenda(self):
        db = self.db
        self.assertEqual(studio.con_contacto(core.df_tareas(db)).cliente.tolist(), ["Demo"])
        db.executemany(
            "INSERT INTO contactos(cliente_id,nombre,principal,creado_en) VALUES (1,?,?,CURRENT_TIMESTAMP)",
            [("Luis", 0), ("Ana Ruiz", 1)],
        )
        tareas = core.df_tareas(db)
        self.assertEqual(studio.con_contacto(tareas).cliente.tolist(), ["Demo — Ana Ruiz"])
        self.assertEqual(tareas.cliente.tolist(), ["Demo"])
        db.execute("UPDATE clientes SET nombre_empresa='N/A' WHERE id=1")
        core.completar_tarea(db, self.t, self.a, "Resultado")
        for df in (core.df_tareas(db), core.df_actividades(db)):
            self.assertEqual(studio.con_contacto(df).cliente.tolist(), ["Ana Ruiz"])
        self.assertEqual(studio.etiqueta_lead("Ana Ruiz", "ana ruiz"), "Ana Ruiz")

    def test_destinatario_de_tarea(self):
        db = self.db
        db.executemany(
            "INSERT INTO contactos(cliente_id,nombre,principal,creado_en) VALUES (1,?,?,CURRENT_TIMESTAMP)",
            [("Ana", 1), ("Luis", 0)],
        )
        tid = core.crear_tarea(db, 1, "Visita", date.today(), "Pendiente", "Media", contacto_id=2)
        core.actualizar_tarea(db, tid, 1, "Visita", date.today(), "Pendiente", "Alta")
        core.init_db(db)
        tareas = core.df_tareas(db).set_index("id")
        self.assertEqual(tareas.loc[tid, "contacto"], "Luis")
        self.assertEqual(tareas.loc[self.t, "contacto"], "Ana")
        core.completar_tarea(db, tid, self.a, "Hecho")
        core.eliminar_tarea(db, tid)
        self.assertEqual(core.df_actividades(db).contacto.tolist(), ["Luis"])
        core.completar_tarea(db, self.t, self.a, "Hecho", (1, "Visitar", date.today(), "Alta", 2))
        self.assertEqual(core.df_tareas(db).contacto.tolist(), ["Luis"])
        db.execute("DELETE FROM contactos WHERE id=2")
        self.assertEqual(core.df_tareas(db).contacto.tolist(), ["Ana"])
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_contacto_de_otra_cuenta(self):
        db = self.db
        db.execute("INSERT INTO clientes(nombre_empresa,creado_en) VALUES ('Otra',CURRENT_TIMESTAMP)")
        db.execute("INSERT INTO contactos(cliente_id,nombre,creado_en) VALUES (2,'Ana',CURRENT_TIMESTAMP)")
        db.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            core.crear_tarea(db, 1, "Visita", date.today(), "Pendiente", "Media", contacto_id=1)
        with self.assertRaises(sqlite3.IntegrityError):
            core.actualizar_tarea(db, self.t, 1, "Visita", date.today(), "Pendiente", "Media", contacto_id=1)

    def test_contacto_en_actividad_manual(self):
        db = self.db
        db.executemany(
            "INSERT INTO contactos(cliente_id,nombre,principal,creado_en) VALUES (1,?,?,CURRENT_TIMESTAMP)",
            [("Ana", 1), ("Luis", 0)],
        )
        hoy = date.today()
        aid = core.crear_actividad(db, hoy, 1, self.a, "Llamada", contacto_id=2)
        core.actualizar_actividad(db, aid, hoy, 1, self.a, "Llamada con Luis")
        self.assertEqual(core.df_actividades(db).contacto.tolist(), ["Luis"])
        core.actualizar_actividad(db, aid, hoy, 1, self.a, contacto_id=1)
        self.assertEqual(core.df_actividades(db).contacto.tolist(), ["Ana"])
        core.actualizar_actividad(db, aid, hoy, None, self.a)
        self.assertIsNone(core.df_actividades(db).iloc[0].contacto_id)
        db.execute("INSERT INTO clientes(nombre_empresa,creado_en) VALUES ('Otra',CURRENT_TIMESTAMP)")
        core.crear_actividad(db, hoy, 2, self.a)
        self.assertEqual(core.df_actividades(db).contacto.tolist(), ["", ""])
        with self.assertRaises(sqlite3.IntegrityError):
            core.crear_actividad(db, hoy, 2, self.a, contacto_id=2)

    def crear_proyecto(self):
        return core.crear_oportunidad(self.db, 1, "Red", core.CATEGORIAS_TI[0],
                                      core.ETAPAS[0], 100, 50, core.q_actual())

    def test_proyecto_en_seguimiento(self):
        db = self.db
        oid = self.crear_proyecto()
        core.actualizar_tarea(db, self.t, 1, "Visita", date.today(), "Pendiente", "Alta", oportunidad_id=oid)
        core.actualizar_tarea(db, self.t, 1, "Visita", date.today(), "Pendiente", "Media")
        aid, _ = core.completar_tarea(db, self.t, self.a, "Resultado")
        core.actualizar_actividad(db, aid, date.today(), 1, self.a, "Nota")
        core.init_db(db)
        for df in (core.df_tareas(db), core.df_actividades(db)):
            self.assertEqual(df.proyecto.tolist(), ["Red"])
            self.assertEqual(df.oportunidad_id.tolist(), [oid])
        core.eliminar_oportunidad(db, oid)
        for df in (core.df_tareas(db), core.df_actividades(db)):
            self.assertEqual(df.proyecto.tolist(), [""])
            self.assertIsNone(df.iloc[0].oportunidad_id)

    def test_proyecto_de_otra_cuenta(self):
        db = self.db
        oid = self.crear_proyecto()
        db.execute("INSERT INTO clientes(nombre_empresa,creado_en) VALUES ('Otra',CURRENT_TIMESTAMP)")
        db.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            core.crear_actividad(db, date.today(), 2, self.a, oportunidad_id=oid)
        with self.assertRaises(sqlite3.IntegrityError):
            core.crear_tarea(db, 2, "Visita", date.today(), "Pendiente", "Alta", oportunidad_id=oid)
        datos = (1, "Nueva", date.today(), "Media", None, oid)
        core.completar_tarea(db, None, self.a, "Nota", datos)
        self.assertEqual(core.df_actividades(db).proyecto.tolist(), ["Red"])
        db.execute("UPDATE oportunidades SET cliente_id=2 WHERE id=?", (oid,))
        self.assertTrue(core.df_tareas(db).oportunidad_id.isna().all())
        self.assertTrue(core.df_actividades(db).oportunidad_id.isna().all())

    def test_eliminar_cuenta_con_proyecto(self):
        db = self.db
        oid = self.crear_proyecto()
        core.crear_actividad(db, date.today(), 1, self.a, oportunidad_id=oid)
        core.eliminar_cliente(db, 1)
        self.assertEqual(core.df_actividades(db).proyecto.tolist(), [""])
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_consultas_sin_identificar(self):
        db = self.db
        hoy = date.today()
        interna = core.crear_actividad(db, hoy, None, self.a)
        desconocida = core.crear_actividad(db, hoy, None, self.a, origen_consulta="Sin especificar")
        redes = core.crear_actividad(db, hoy, None, self.a, origen_consulta="Redes sociales",
                                     referencia=" @consulta ")
        core.init_db(db)
        datos = core.df_actividades(db).set_index("id")
        self.assertTrue(datos.cliente_id.isna().all())
        self.assertEqual(datos.loc[interna, "cliente"], "Sin cliente")
        self.assertEqual(datos.loc[desconocida, "cliente"], "Lead sin identificar")
        self.assertEqual(datos.loc[redes, "referencia"], "@consulta")
        self.assertEqual(len(core.df_clientes(db)), 1)
        core.actualizar_actividad(db, redes, hoy, 1, self.a, "Identificado")
        fila = core.df_actividades(db).set_index("id").loc[redes]
        self.assertEqual((fila.cliente, fila.origen_lead, fila.referencia), ("Demo", "Redes sociales", "@consulta"))
        core.actualizar_actividad(db, redes, hoy, None, self.a, origen_consulta=None)
        fila = core.df_actividades(db).set_index("id").loc[redes]
        self.assertEqual((fila.cliente, fila.referencia), ("Sin cliente", ""))

    def test_categorias_actividad(self):
        for nota, categoria in [
            ("Mensaje a locales en construcción", "Prospección comercial"),
            ("Visita a construcción", "Prospección en campo"),
            ("Seguimiento cotización", "Seguimiento comercial"),
            ("Enviar imagen de gasolinera", "Gestión comercial"),
            ("Visita técnica a sitio", "Gestión técnica"),
            ("Entrar a red de proveedores", "Desarrollo de negocios"),
            ("Llamada para hacer alianza comercial", "Alianzas estratégicas"),
            ("Coordinación interna", "Gestión interna"),
            ("", "Sin clasificar"),
        ]:
            self.assertEqual(core.clasificar_actividad(nota, "WhatsApp"), categoria)

    def test_categoria_manual_persistente(self):
        db = self.db
        aid = core.crear_actividad(db, date.today(), 1, self.a, "Seguimiento")
        core.cambiar_categoria_actividad(db, aid, "Seguimiento comercial", "Gestión técnica")
        core.actualizar_actividad(db, aid, date.today(), 1, self.a, "Enviar cotización")
        core.init_db(db)
        self.assertEqual(core.df_actividades(db).categoria.tolist(), ["Gestión técnica"])
        with self.assertRaises(ValueError):
            core.cambiar_categoria_actividad(db, aid, "Seguimiento comercial", "Gestión interna")
        core.completar_tarea(db, self.t, self.a, "Seguimiento", categoria="Prospección en campo")
        self.assertEqual(core.df_actividades(db).categoria.tolist()[0], "Prospección en campo")

    def test_migracion_categorias(self):
        db = self.db
        aid = core.crear_actividad(db, date.today(), 1, self.a, "Seguimiento")
        db.execute("ALTER TABLE actividades DROP COLUMN categoria")
        core.init_db(db)
        core.cambiar_categoria_actividad(db, aid, "Seguimiento comercial", "Sin clasificar")
        core.init_db(db)
        self.assertEqual(core.df_actividades(db).categoria.tolist(), ["Sin clasificar"])

    def test_reapertura(self):
        db = self.db
        aid, nueva = core.completar_tarea(db, self.t, self.a, "Resultado")
        self.assertTrue(nueva)
        core.cambiar_estado_tarea(db, self.t, "Pendiente")
        core.init_db(db)
        self.assertEqual(core.completar_tarea(db, self.t, None, ""), (aid, False))
        self.assertEqual(core.completar_tarea(db, self.t, self.a, "Otra"), (aid, False))
        self.assertEqual(core.df_tareas(db).estado.tolist(), ["Completada"])
        self.assertEqual(core.df_actividades(db, date.today(), date.today()).notas.tolist(), ["Resultado"])
        core.eliminar_tarea(db, self.t)
        self.assertEqual(len(core.df_actividades(db)), 1)

    def test_rollback(self):
        with self.assertRaises(ValueError):
            core.completar_tarea(self.db, self.t, -1, "", (1, "Otra", date.today(), "Alta"))
        fila = self.db.execute("SELECT estado,tarea FROM tareas").fetchone()
        self.assertEqual(tuple(fila), ("Pendiente", "Visitar"))
        self.assertTrue(core.df_actividades(self.db).empty)

    def test_alta_y_edicion(self):
        datos = (1, "Visitar", date.today(), "Alta")
        for tid in (None, self.t):
            core.completar_tarea(self.db, tid, self.a, "Visitar", datos)
        self.assertEqual(len(core.df_actividades(self.db)), 2)
        self.assertEqual(core.df_tareas(self.db).estado.tolist(), ["Completada"] * 2)
