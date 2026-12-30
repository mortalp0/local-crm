import html
import base64
import difflib
import io
import os
import re
import sqlite3
import unicodedata
import uuid
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

from . import config as _config
from .config import *

def get_connection() -> sqlite3.Connection:
    """Devuelve una conexión SQLite aislada para la sesión actual."""
    key = "_crm_sqlite_connection"
    conn = st.session_state.get(key)
    if conn is not None:
        try:
            conn.execute("SELECT 1;")
            return conn
        except sqlite3.Error:
            st.session_state.pop(key, None)
    asegurar_base_local()
    conn = sqlite3.connect(str(_config.DB_PATH), check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = DELETE;")
    conn.execute("PRAGMA synchronous = FULL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 30000;")
    conn.commit()
    st.session_state[key] = conn
    return conn

def columnas_de_tabla(conn: sqlite3.Connection, tabla: str) -> list:
    """Devuelve la lista de nombres de columnas de una tabla existente."""
    cur = conn.cursor()
    cur.execute(f"PRAGMA table_info({tabla});")
    return [fila["name"] for fila in cur.fetchall()]


def migrar_origen(conn):
    if "origen_lead" not in columnas_de_tabla(conn, "clientes"):
        opciones = ", ".join("'" + valor.replace("'", "''") + "'" for valor in ORIGENES_LEAD)
        conn.execute(
            "ALTER TABLE clientes ADD COLUMN origen_lead TEXT NOT NULL "
            f"DEFAULT 'Sin especificar' CHECK (origen_lead IN ({opciones}))"
        )


CATEGORIAS_ACTIVIDAD = (
    "Prospección comercial", "Prospección en campo", "Seguimiento comercial",
    "Gestión comercial", "Gestión técnica", "Desarrollo de negocios",
    "Alianzas estratégicas", "Gestión interna", "Sin clasificar",
)


def clasificar_actividad(notas, accion=""):
    """Prioriza el propósito registrado en las notas sobre el canal de contacto."""
    texto = _norm_texto(notas)
    if re.search(r"alianza|socio estrategico|partner", texto):
        return "Alianzas estratégicas"
    if re.search(r"registro de proveedores|ser (su )?proveedor|red de proveedores|parte de los proveedores|licitacion", texto):
        return "Desarrollo de negocios"
    if re.search(r"reunion interna|gestion interna|coordinacion interna|reporte interno|actividad administrativa", texto):
        return "Gestión interna"
    if re.search(r"seguimiento|retomar|reagendar|llamada de revision", texto):
        return "Seguimiento comercial"
    if re.search(r"dimensiona|levantamiento|visita tecnica|preguntas tecnicas|sobre su infraestructura|mantenimiento preventivo|segmentacion de red|asesoria tecnica", texto):
        return "Gestión técnica"
    if re.search(r"primer contacto|cold email|mensaje en frio|publicidad|mensaje.*lead|llamada a lead|mensaje redes sociales|facebook.*responder|mensaje a locales|ofrecer servicios|mensaje en linkedin con los servicios", texto):
        return "Prospección comercial"
    if re.search(r"cotiza|presentacion corporativa|enviar (imagen|informacion)|^informacion ", texto):
        return "Gestión comercial"
    if re.search(r"\bvisita\b", texto) or (_norm_texto(accion) == "visita" and "reunion con" in texto):
        return "Prospección en campo"
    return {
        "seguimiento": "Seguimiento comercial",
        "seguimiento de cotizacion": "Seguimiento comercial",
        "envio de cotizacion": "Gestión comercial",
        "levantamiento tecnico (site survey)": "Gestión técnica",
        "prospeccion / investigacion": "Prospección comercial",
    }.get(_norm_texto(accion), "Sin clasificar")


def migrar_categorias_actividad(conn):
    """Clasifica una sola vez y respeta las categorías guardadas."""
    if "categoria" in columnas_de_tabla(conn, "actividades"):
        return
    opciones = ", ".join("'" + c.replace("'", "''") + "'" for c in CATEGORIAS_ACTIVIDAD)
    conn.execute("SAVEPOINT categorias_actividad")
    try:
        conn.execute("ALTER TABLE actividades ADD COLUMN categoria TEXT NOT NULL "
                     f"DEFAULT 'Sin clasificar' CHECK (categoria IN ({opciones}))")
        filas = conn.execute("""SELECT a.id, a.notas, c.nombre FROM actividades a
                                JOIN catalogo_acciones c ON c.id=a.accion_id""").fetchall()
        conn.executemany("UPDATE actividades SET categoria=? WHERE id=?",
                         [(clasificar_actividad(n, a), i) for i, n, a in filas])
    except Exception:
        conn.execute("ROLLBACK TO categorias_actividad")
        raise
    finally:
        conn.execute("RELEASE categorias_actividad")


def init_db(conn: sqlite3.Connection) -> None:
    """Crea las tablas necesarias si no existen y aplica migraciones ligeras."""
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS clientes (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre_empresa    TEXT    NOT NULL,
            tipo              TEXT    NOT NULL DEFAULT 'Prospecto',
            creado_en         TEXT    NOT NULL
        );
        """
    )

    migrar_origen(conn)

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS oportunidades (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id        INTEGER NOT NULL,
            proyecto          TEXT    NOT NULL,
            categoria_ti      TEXT    NOT NULL DEFAULT 'General',
            etapa             TEXT    NOT NULL DEFAULT 'Prospección',
            monto             REAL    NOT NULL DEFAULT 0,
            probabilidad      INTEGER NOT NULL DEFAULT 0,
            fecha_cierre      TEXT,
            creado_en         TEXT    NOT NULL,
            actualizado_en    TEXT    NOT NULL,
            FOREIGN KEY (cliente_id) REFERENCES clientes (id) ON DELETE CASCADE
        );
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS catalogo_acciones (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre      TEXT    NOT NULL UNIQUE COLLATE NOCASE,
            activa      INTEGER NOT NULL DEFAULT 1,
            orden       INTEGER NOT NULL DEFAULT 0,
            creado_en   TEXT    NOT NULL
        );
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS actividades (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha           TEXT    NOT NULL,
            cliente_id      INTEGER,
            accion_id       INTEGER NOT NULL,
            notas           TEXT    NOT NULL DEFAULT '',
            creado_en       TEXT    NOT NULL,
            actualizado_en  TEXT    NOT NULL,
            FOREIGN KEY (cliente_id) REFERENCES clientes (id) ON DELETE SET NULL,
            FOREIGN KEY (accion_id)  REFERENCES catalogo_acciones (id) ON DELETE RESTRICT
        );
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS tareas (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id        INTEGER NOT NULL,
            tarea             TEXT    NOT NULL,
            fecha_limite      TEXT    NOT NULL,
            estado            TEXT    NOT NULL DEFAULT 'Pendiente',
            prioridad         TEXT    NOT NULL DEFAULT 'Media',
            creado_en         TEXT    NOT NULL,
            actualizado_en    TEXT    NOT NULL,
            FOREIGN KEY (cliente_id) REFERENCES clientes (id) ON DELETE CASCADE
        );
        """
    )

    # Al eliminar una tarea se conserva el historial comercial.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tarea_actividad (
            tarea_id INTEGER PRIMARY KEY REFERENCES tareas(id) ON DELETE CASCADE,
            actividad_id INTEGER NOT NULL UNIQUE REFERENCES actividades(id) ON DELETE CASCADE
        )
    """)

    # --- Migración ligera: agrega categoria_ti a bases de datos previas -----
    if "categoria_ti" not in columnas_de_tabla(conn, "oportunidades"):
        cur.execute(
            "ALTER TABLE oportunidades ADD COLUMN categoria_ti TEXT NOT NULL DEFAULT 'General';"
        )

    # --- Normalización: un lead (cliente) tiene N contactos y N proyectos ----
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS contactos (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id      INTEGER NOT NULL,
            nombre          TEXT    NOT NULL DEFAULT '',
            puesto          TEXT    NOT NULL DEFAULT '',
            email           TEXT    NOT NULL DEFAULT '',
            telefono        TEXT    NOT NULL DEFAULT '',
            principal       INTEGER NOT NULL DEFAULT 0,
            creado_en       TEXT    NOT NULL,
            FOREIGN KEY (cliente_id) REFERENCES clientes (id) ON DELETE CASCADE
        );
        """
    )
    cur.execute("CREATE INDEX IF NOT EXISTS idx_contactos_cliente ON contactos (cliente_id);")
    cur.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_contacto_principal ON contactos (cliente_id) WHERE principal = 1;"
    )
    if "contacto_id" not in columnas_de_tabla(conn, "oportunidades"):
        # Contacto responsable de cada proyecto (opcional). Si se borra el contacto, el proyecto se conserva.
        cur.execute(
            "ALTER TABLE oportunidades ADD COLUMN contacto_id INTEGER REFERENCES contactos (id) ON DELETE SET NULL;"
        )
    for tabla in ("tareas", "actividades"):
        if "contacto_id" not in columnas_de_tabla(conn, tabla):
            cur.execute(f"ALTER TABLE {tabla} ADD COLUMN contacto_id INTEGER REFERENCES contactos(id) ON DELETE SET NULL")
        cur.execute(f"CREATE INDEX IF NOT EXISTS idx_{tabla}_contacto ON {tabla}(contacto_id)")

        if "oportunidad_id" not in columnas_de_tabla(conn, tabla):
            cur.execute(f"ALTER TABLE {tabla} ADD COLUMN oportunidad_id INTEGER REFERENCES oportunidades(id) ON DELETE SET NULL")
        cur.execute(f"CREATE INDEX IF NOT EXISTS idx_{tabla}_oportunidad ON {tabla}(oportunidad_id)")

    # NULL distingue una actividad ordinaria de una consulta de origen desconocido.
    if "origen_consulta" not in columnas_de_tabla(conn, "actividades"):
        cur.execute("ALTER TABLE actividades ADD COLUMN origen_consulta TEXT")
    if "referencia" not in columnas_de_tabla(conn, "actividades"):
        cur.execute("ALTER TABLE actividades ADD COLUMN referencia TEXT NOT NULL DEFAULT ''")

    cur.execute("CREATE INDEX IF NOT EXISTS idx_oport_contacto ON oportunidades (contacto_id);")

    cur.execute("CREATE INDEX IF NOT EXISTS idx_oport_cliente ON oportunidades (cliente_id);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_oport_etapa ON oportunidades (etapa);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_oport_categoria ON oportunidades (categoria_ti);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_act_fecha ON actividades (fecha);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_act_cliente ON actividades (cliente_id);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_act_accion ON actividades (accion_id);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_tareas_cliente ON tareas (cliente_id);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_tareas_estado ON tareas (estado);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_tareas_fecha ON tareas (fecha_limite);")

    # --- Configuración de la aplicación (logotipo, moneda, etc.) ------------
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS configuracion (
            clave          TEXT PRIMARY KEY,
            valor          TEXT,
            binario        BLOB,
            actualizado_en TEXT
        );
        """
    )

    # --- Migración: proyecciones por trimestre (Q) en lugar de fecha exacta --
    if "trimestre_cierre" not in columnas_de_tabla(conn, "oportunidades"):
        cur.execute("ALTER TABLE oportunidades ADD COLUMN trimestre_cierre TEXT;")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_oport_trimestre ON oportunidades (trimestre_cierre);")

    # Respaldo del dato previo: la fecha exacta se traduce a su trimestre calendario.
    pendientes_q = cur.execute(
        "SELECT id, fecha_cierre FROM oportunidades "
        "WHERE trimestre_cierre IS NULL AND fecha_cierre IS NOT NULL;"
    ).fetchall()
    for fila in pendientes_q:
        q = q_de_fecha(fila["fecha_cierre"])
        if q:
            cur.execute("UPDATE oportunidades SET trimestre_cierre = ? WHERE id = ?;", (q, fila["id"]))

    # --- Moneda: una base nueva nace en USD; una previa con datos queda en
    #     "pendiente" hasta que el usuario confirme la conversión desde Configuración.
    existe_flag = cur.execute(
        "SELECT 1 FROM configuracion WHERE clave = 'moneda_datos';"
    ).fetchone()
    if existe_flag is None:
        hay_oportunidades = cur.execute("SELECT COUNT(*) FROM oportunidades;").fetchone()[0] > 0
        if not hay_oportunidades:
            cur.execute(
                "INSERT INTO configuracion (clave, valor, actualizado_en) VALUES ('moneda_datos', 'USD', ?);",
                (ahora(),),
            )

    # --- Catálogo estándar de acciones (solo si está vacío) -------------------
    if cur.execute("SELECT COUNT(*) FROM catalogo_acciones;").fetchone()[0] == 0:
        for i, nombre in enumerate(ACCIONES_BASE, start=1):
            cur.execute(
                "INSERT INTO catalogo_acciones (nombre, activa, orden, creado_en) VALUES (?, 1, ?, ?);",
                (nombre, i * 10, ahora()),
            )

    # --- Migración única: bitácora anterior (`seguimientos`) -> `actividades` ---
    ya_migrado = cur.execute(
        "SELECT 1 FROM configuracion WHERE clave = 'migracion_actividades';"
    ).fetchone()
    existe_legacy = cur.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'seguimientos';"
    ).fetchone()
    if ya_migrado is None:
        migradas = 0
        if existe_legacy is not None:
            for fila in cur.execute("SELECT * FROM seguimientos ORDER BY id;").fetchall():
                nombre = MAPA_TIPOS_LEGACY.get(fila["tipo"], "Otro")
                accion = cur.execute(
                    "SELECT id FROM catalogo_acciones WHERE nombre = ?;", (nombre,)
                ).fetchone()
                if accion is None:  # el catálogo ya no tiene esa acción: se recrea inactiva
                    cur.execute(
                        "INSERT INTO catalogo_acciones (nombre, activa, orden, creado_en) VALUES (?, 0, 999, ?);",
                        (nombre, ahora()),
                    )
                    accion_id = cur.lastrowid
                else:
                    accion_id = accion["id"]
                cur.execute(
                    """
                    INSERT INTO actividades (fecha, cliente_id, accion_id, notas, creado_en, actualizado_en)
                    VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (
                        fila["fecha"],
                        fila["cliente_id"],
                        accion_id,
                        (fila["notas"] or "").strip(),
                        fila["creado_en"],
                        fila["creado_en"],
                    ),
                )
                migradas += 1
        cur.execute(
            "INSERT INTO configuracion (clave, valor, actualizado_en) VALUES ('migracion_actividades', ?, ?);",
            (str(migradas), ahora()),
        )

    # --- Migración única: contacto único de `clientes` -> tabla `contactos` ----
    migrar_categorias_actividad(conn)
    if cur.execute("SELECT 1 FROM configuracion WHERE clave = 'migracion_contactos';").fetchone() is None:
        conn.commit()
        respaldo = _config.DATA_DIR / f"crm_respaldo_antes_de_contactos_{sello_archivo()}_{uuid.uuid4().hex[:8]}.db"
        destino = sqlite3.connect(str(respaldo))
        try:
            conn.backup(destino)
        finally:
            destino.close()
        cur = conn.cursor()
        creados = backfill_contactos(cur)
        # Los proyectos existentes quedan ligados al contacto principal de su lead.
        cur.execute(
            """
            UPDATE oportunidades
               SET contacto_id = (SELECT k.id FROM contactos k
                                   WHERE k.cliente_id = oportunidades.cliente_id AND k.principal = 1)
             WHERE contacto_id IS NULL;
            """
        )
        cur.execute(
            "INSERT INTO configuracion (clave, valor, actualizado_en) VALUES ('migracion_contactos', ?, ?);",
            (f"{creados}|{respaldo.name}", ahora()),
        )
    else:
        # Idempotente: cubre leads creados por otras vías (p. ej. importaciones antiguas).
        backfill_contactos(cur)

    # Normalización: contactos es la única fuente de verdad para personas, correo y teléfono.
    # Primero migramos cualquier dato legado y después retiramos las columnas duplicadas.
    columnas_clientes = set(columnas_de_tabla(conn, "clientes"))
    columnas_duplicadas = [c for c in ("contacto", "email", "telefono") if c in columnas_clientes]
    if columnas_duplicadas:
        # La migración que quita columnas debe conservar una copia previa incluso
        # cuando la migración inicial de contactos ya se ejecutó en una versión anterior.
        conn.commit()
        respaldo = _config.DATA_DIR / f"crm_respaldo_antes_de_normalizar_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{uuid.uuid4().hex[:8]}.db"
        destino = sqlite3.connect(str(respaldo))
        try:
            conn.backup(destino)
        finally:
            destino.close()
        for columna in columnas_duplicadas:
            cur.execute(f"ALTER TABLE clientes DROP COLUMN {columna};")
        cur.execute(
            "INSERT INTO configuracion (clave, valor, actualizado_en) VALUES ('migracion_normalizacion_contactos', ?, ?) "
            "ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor, actualizado_en=excluded.actualizado_en;",
            (respaldo.name, ahora()),
        )

    crear_triggers_integridad(cur)

    conn.commit()


def backfill_contactos(cur) -> int:
    """Crea el contacto principal de los leads que traen datos de contacto pero aún no tienen ninguno."""
    columnas = {f[1] for f in cur.execute("PRAGMA table_info(clientes);").fetchall()}
    if not {"contacto", "email", "telefono"}.issubset(columnas):
        return 0
    pendientes = cur.execute(
        """
        SELECT id, COALESCE(contacto, '') AS contacto, COALESCE(email, '') AS email,
               COALESCE(telefono, '') AS telefono
          FROM clientes c
         WHERE NOT EXISTS (SELECT 1 FROM contactos k WHERE k.cliente_id = c.id)
           AND (TRIM(COALESCE(contacto, '')) <> '' OR TRIM(COALESCE(email, '')) <> ''
                OR TRIM(COALESCE(telefono, '')) <> '');
        """
    ).fetchall()
    for f in pendientes:
        cur.execute(
            """
            INSERT INTO contactos (cliente_id, nombre, email, telefono, principal, creado_en)
            VALUES (?, ?, ?, ?, 1, ?);
            """,
            (f["id"], f["contacto"].strip(), f["email"].strip(), f["telefono"].strip(), ahora()),
        )
    return len(pendientes)


def crear_triggers_integridad(cur) -> None:
    """Valida en SQLite los invariantes clave, incluso ante escrituras directas."""
    ddl = [
        # SQLite puede desvincular la cuenta antes de eliminar sus proyectos en cascada.
        """CREATE TRIGGER IF NOT EXISTS crm_desvincular_actividades BEFORE DELETE ON clientes
        BEGIN
            UPDATE actividades SET oportunidad_id=NULL, contacto_id=NULL WHERE cliente_id=OLD.id;
        END;""",
        """CREATE TRIGGER IF NOT EXISTS crm_clientes_tipo_insert BEFORE INSERT ON clientes
        WHEN NEW.tipo NOT IN ('Prospecto','Cliente','Aliado')
        BEGIN SELECT RAISE(ABORT,'Tipo de cliente no válido'); END;""",
        """CREATE TRIGGER IF NOT EXISTS crm_clientes_tipo_update BEFORE UPDATE OF tipo ON clientes
        WHEN NEW.tipo NOT IN ('Prospecto','Cliente','Aliado')
        BEGIN SELECT RAISE(ABORT,'Tipo de cliente no válido'); END;""",
        """CREATE TRIGGER IF NOT EXISTS crm_oportunidades_insert BEFORE INSERT ON oportunidades
        WHEN NEW.etapa NOT IN ('Prospección','Diagnóstico','Cotización','Negociación','Ganada','Perdida')
          OR NEW.probabilidad NOT BETWEEN 0 AND 100 OR NEW.monto < 0
          OR (NEW.contacto_id IS NOT NULL AND NOT EXISTS
              (SELECT 1 FROM contactos k WHERE k.id=NEW.contacto_id AND k.cliente_id=NEW.cliente_id))
        BEGIN SELECT RAISE(ABORT,'Datos de oportunidad no válidos'); END;""",
        """CREATE TRIGGER IF NOT EXISTS crm_oportunidades_update BEFORE UPDATE OF cliente_id,contacto_id,etapa,probabilidad,monto ON oportunidades
        WHEN NEW.etapa NOT IN ('Prospección','Diagnóstico','Cotización','Negociación','Ganada','Perdida')
          OR NEW.probabilidad NOT BETWEEN 0 AND 100 OR NEW.monto < 0
          OR (NEW.contacto_id IS NOT NULL AND NOT EXISTS
              (SELECT 1 FROM contactos k WHERE k.id=NEW.contacto_id AND k.cliente_id=NEW.cliente_id))
        BEGIN SELECT RAISE(ABORT,'Datos de oportunidad no válidos'); END;""",
        """CREATE TRIGGER IF NOT EXISTS crm_tareas_insert BEFORE INSERT ON tareas
        WHEN NEW.estado NOT IN ('Pendiente','Completada') OR NEW.prioridad NOT IN ('Alta','Media','Baja')
        BEGIN SELECT RAISE(ABORT,'Estado o prioridad de tarea no válidos'); END;""",
        """CREATE TRIGGER IF NOT EXISTS crm_tareas_update BEFORE UPDATE OF estado,prioridad ON tareas
        WHEN NEW.estado NOT IN ('Pendiente','Completada') OR NEW.prioridad NOT IN ('Alta','Media','Baja')
        BEGIN SELECT RAISE(ABORT,'Estado o prioridad de tarea no válidos'); END;""",
        """CREATE TRIGGER IF NOT EXISTS crm_contactos_principal_insert BEFORE INSERT ON contactos
        WHEN NEW.principal NOT IN (0,1)
        BEGIN SELECT RAISE(ABORT,'Indicador de contacto principal no válido'); END;""",
        """CREATE TRIGGER IF NOT EXISTS crm_contactos_principal_update BEFORE UPDATE OF principal ON contactos
        WHEN NEW.principal NOT IN (0,1)
        BEGIN SELECT RAISE(ABORT,'Indicador de contacto principal no válido'); END;""",
    ]
    for tabla in ("tareas", "actividades"):
        for evento, operacion in (("insert", "INSERT"), ("update", "UPDATE OF cliente_id, contacto_id")):
            ddl.append(f"""CREATE TRIGGER IF NOT EXISTS crm_{tabla}_contacto_{evento}
                BEFORE {operacion} ON {tabla}
                WHEN NEW.contacto_id IS NOT NULL AND NOT EXISTS
                    (SELECT 1 FROM contactos WHERE id=NEW.contacto_id AND cliente_id=NEW.cliente_id)
                BEGIN SELECT RAISE(ABORT,'El contacto no pertenece al cliente'); END;""")
        for evento, operacion in (("insert", "INSERT"), ("update", "UPDATE OF cliente_id, oportunidad_id")):
            ddl.append(f"""CREATE TRIGGER IF NOT EXISTS crm_{tabla}_oportunidad_{evento}
                BEFORE {operacion} ON {tabla}
                WHEN NEW.oportunidad_id IS NOT NULL AND NOT EXISTS
                    (SELECT 1 FROM oportunidades WHERE id=NEW.oportunidad_id AND cliente_id=NEW.cliente_id)
                BEGIN SELECT RAISE(ABORT,'El proyecto no pertenece al cliente'); END;""")
        ddl.append(f"""CREATE TRIGGER IF NOT EXISTS crm_{tabla}_traslado_proyecto
            AFTER UPDATE OF cliente_id ON oportunidades WHEN OLD.cliente_id <> NEW.cliente_id
            BEGIN UPDATE {tabla} SET oportunidad_id=NULL WHERE oportunidad_id=NEW.id; END;""")
    for sql in ddl:
        cur.execute(sql)


# --------------------------- CONFIGURACIÓN -----------------------------------


def get_config(conn, clave: str, defecto=None):
    fila = conn.execute("SELECT valor FROM configuracion WHERE clave = ?;", (clave,)).fetchone()
    if fila is None or fila["valor"] is None:
        return defecto
    return fila["valor"]


def set_config(conn, clave: str, valor) -> None:
    conn.execute(
        """
        INSERT INTO configuracion (clave, valor, actualizado_en) VALUES (?, ?, ?)
        ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor, actualizado_en = excluded.actualizado_en;
        """,
        (clave, None if valor is None else str(valor), ahora()),
    )
    conn.commit()


def get_config_bin(conn, clave: str):
    fila = conn.execute("SELECT binario FROM configuracion WHERE clave = ?;", (clave,)).fetchone()
    return None if fila is None else fila["binario"]


def set_config_bin(conn, clave: str, datos: bytes) -> None:
    conn.execute(
        """
        INSERT INTO configuracion (clave, binario, actualizado_en) VALUES (?, ?, ?)
        ON CONFLICT(clave) DO UPDATE SET binario = excluded.binario, actualizado_en = excluded.actualizado_en;
        """,
        (clave, sqlite3.Binary(datos), ahora()),
    )
    conn.commit()


def borrar_config(conn, *claves: str) -> None:
    for clave in claves:
        conn.execute("DELETE FROM configuracion WHERE clave = ?;", (clave,))
    conn.commit()


# --------------------------- TRIMESTRES (Q) ----------------------------------
# Trimestres calendario: Q1 ene–mar · Q2 abr–jun · Q3 jul–sep · Q4 oct–dic.
# Se guardan como "AAAA-Qn" (p. ej. "2026-Q4"), formato que ordena cronológicamente.


def q_valido(valor) -> bool:
    return bool(re.fullmatch(r"\d{4}-Q[1-4]", str(valor or "")))


def q_de_fecha(valor):
    """Convierte una fecha (date o texto ISO) en su trimestre 'AAAA-Qn'; None si no se puede."""
    if valor in (None, "", "None"):
        return None
    try:
        f = valor if isinstance(valor, date) else date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None
    return f"{f.year}-Q{(f.month - 1) // 3 + 1}"


def q_actual() -> str:
    return q_de_fecha(date.today())


def q_siguiente(q: str, n: int = 1) -> str:
    año, trimestre = int(q[:4]), int(q[-1])
    indice = año * 4 + (trimestre - 1) + n
    return f"{indice // 4}-Q{indice % 4 + 1}"


def q_etiqueta(q) -> str:
    """'2026-Q4' -> 'Q4 2026' (texto para la interfaz)."""
    return f"Q{q[-1]} {q[:4]}" if q_valido(q) else SIN_Q


def q_orden(q) -> str:
    """'2026-Q4' -> '2026 · Q4' (etiqueta que ordena bien en las gráficas)."""
    return f"{q[:4]} · Q{q[-1]}" if q_valido(q) else SIN_Q


def q_con_meses(q) -> str:
    return f"{q_etiqueta(q)} ({MESES_Q[int(q[-1])]})" if q_valido(q) else SIN_Q


def opciones_q(incluir=None, hacia_adelante: int = TRIMESTRES_HACIA_ADELANTE) -> list:
    """Q disponibles para capturar: del actual a `hacia_adelante` trimestres más (+ el ya guardado)."""
    inicio = q_actual()
    opciones = [q_siguiente(inicio, i) for i in range(hacia_adelante + 1)]
    if q_valido(incluir) and incluir not in opciones:
        opciones.append(incluir)
    return sorted(opciones)


def tabla_proyeccion_q(datos: pd.DataFrame, trimestres_visibles: int = 4) -> pd.DataFrame:
    """Proyección agrupada por trimestre de cierre estimado.

    Siempre incluye el Q actual y los siguientes (`trimestres_visibles`), además de
    cualquier otro Q que tenga oportunidades. Pronóstico = monto × probabilidad.
    """
    columnas = ["Q", "Trimestre", "Orden", "Oportunidades abiertas", "Pipeline", "Pronóstico ponderado", "Ganado"]
    qa = q_actual()
    qs = {q_siguiente(qa, i) for i in range(trimestres_visibles)}
    tiene_datos = datos is not None and not datos.empty
    if tiene_datos:
        qs |= set(datos.loc[datos["trimestre_cierre"].apply(q_valido), "trimestre_cierre"])

    def resumen(q, sub):
        abiertas = sub[sub["etapa"].isin(ETAPAS_ABIERTAS)]
        ganadas = sub[sub["etapa"] == "Ganada"]
        return {
            "Q": q,
            "Trimestre": q_etiqueta(q),
            "Orden": q_orden(q),
            "Oportunidades abiertas": int(len(abiertas)),
            "Pipeline": float(abiertas["monto"].sum()),
            "Pronóstico ponderado": float(abiertas["valor_ponderado"].sum()),
            "Ganado": float(ganadas["monto"].sum()),
        }

    filas = []
    for q in sorted(qs):
        sub = datos[datos["trimestre_cierre"] == q] if tiene_datos else pd.DataFrame(columns=["etapa", "monto", "valor_ponderado"])
        filas.append(resumen(q, sub))
    if tiene_datos:
        sin_q = datos[~datos["trimestre_cierre"].apply(q_valido)]
        fila_sin_q = resumen("", sin_q)
        if fila_sin_q["Oportunidades abiertas"] or fila_sin_q["Ganado"]:
            fila_sin_q.update({"Q": "", "Trimestre": SIN_Q, "Orden": SIN_Q})
            filas.append(fila_sin_q)
    return pd.DataFrame(filas, columns=columnas)


# --------------------------- MARCA / LOGOTIPO --------------------------------


def uri_de_imagen(datos: bytes, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(datos).decode("ascii")


def html_logo(data_uri: str, ancho_px: int, fondo_blanco: bool) -> str:
    """HTML compacto (sin saltos de línea) para mostrar el logotipo."""
    estilo_caja = (
        "background:#ffffff;border-radius:8px;padding:8px 10px;display:inline-block;max-width:100%;"
        if fondo_blanco
        else "display:inline-block;max-width:100%;"
    )
    return (
        f'<div style="{estilo_caja}">'
        f'<img src="{data_uri}" alt="Logotipo" style="width:{int(ancho_px)}px;max-width:100%;height:auto;display:block;">'
        "</div>"
    )


def svg_seguro(datos: bytes) -> bool:
    """Rechaza SVG con scripts, eventos, elementos activos o referencias externas."""
    try:
        raiz = ET.fromstring(datos)
    except ET.ParseError:
        return False
    if raiz.tag.rsplit("}", 1)[-1].lower() != "svg":
        return False
    prohibidos = {"script", "foreignobject", "iframe", "object", "embed", "audio", "video"}
    for elemento in raiz.iter():
        if elemento.tag.rsplit("}", 1)[-1].lower() in prohibidos:
            return False
        for clave, valor in elemento.attrib.items():
            nombre = clave.rsplit("}", 1)[-1].lower()
            texto = valor.strip().lower()
            if nombre.startswith("on"):
                return False
            if nombre in {"href", "src"} and texto and not texto.startswith("#"):
                return False
            if "@import" in texto or "expression(" in texto:
                return False
            if re.search(r"url\(\s*(['\"]?)(?!#)", texto):
                return False
    return True


def firma_marca(conn) -> tuple:
    """Huella barata de lo que define la marca; cambia si se modifica la BD o la carpeta assets/."""
    filas = conn.execute(
        "SELECT clave, actualizado_en FROM configuracion WHERE clave LIKE 'logo%' ORDER BY clave;"
    ).fetchall()
    archivos = ()
    if CARPETA_ASSETS.is_dir():
        archivos = tuple(
            (a.name, a.stat().st_mtime_ns) for a in sorted(CARPETA_ASSETS.glob("logo*")) if a.is_file()
        )
    return (tuple(tuple(f) for f in filas), archivos)


def cargar_marca(conn) -> dict:
    """Configuración de marca vigente (se recalcula sola cuando cambia la huella)."""
    return _cargar_marca(conn, firma_marca(conn))


@st.cache_data(show_spinner=False)
def _cargar_marca(_conn, firma) -> dict:  # `firma` (sin guion bajo) sí forma parte de la clave del caché
    """Lee la configuración de marca: primero la BD y, si no hay, la carpeta `assets/`."""
    marca = {
        "tiene_logo": False,
        "origen": None,
        "bytes": None,
        "mime": None,
        "data_uri": None,
        "fondo_blanco": get_config(_conn, "logo_fondo_blanco", "1") == "1",
        "ancho": int(get_config(_conn, "logo_ancho", "170") or 170),
        "en_encabezado": get_config(_conn, "logo_en_encabezado", "1") == "1",
    }
    datos = get_config_bin(_conn, "logo")
    mime = get_config(_conn, "logo_mime")
    origen = "base de datos"
    if not datos and CARPETA_ASSETS.is_dir():
        for ext in LOGO_TIPOS:
            candidatos = sorted(CARPETA_ASSETS.glob(f"logo*.{ext}"))
            if candidatos:
                datos, mime, origen = candidatos[0].read_bytes(), LOGO_MIME[ext], f"carpeta assets/{candidatos[0].name}"
                break
    if datos and mime:
        marca.update(
            tiene_logo=True,
            origen=origen,
            bytes=bytes(datos),
            mime=mime,
            data_uri=uri_de_imagen(bytes(datos), mime),
        )
    return marca


def html_marca_sidebar(marca: dict) -> str:
    if marca["tiene_logo"]:
        return (
            '<div style="padding:0.4rem 0 1rem 0;">'
            + html_logo(marca["data_uri"], marca["ancho"], marca["fondo_blanco"])
            + f'<div style="font-size:0.78rem;color:{COLOR_AZUL_CLARO};margin-top:0.5rem;">'
            + f"{html.escape(APP_SUBTITLE)} · {APP_VERSION}</div></div>"
        )
    return (
        '<div style="padding:0.6rem 0 1rem 0;">'
        f'<div style="font-size:1.5rem;font-weight:700;">{html.escape(APP_NAME)}</div>' 
        f'<div style="font-size:0.78rem;color:{COLOR_AZUL_CLARO};">{html.escape(APP_SUBTITLE)} · {APP_VERSION}</div>'
        "</div>"
    )


# --------------------------- MONEDA ------------------------------------------


def moneda_pendiente(conn) -> bool:
    """True si la base trae montos históricos en MXN sin convertir a USD."""
    return get_config(conn, "moneda_datos") != "USD"


def convertir_montos_a_usd(conn, tipo_cambio: float) -> str:
    """Respalda la BD y divide los montos existentes (MXN) entre el tipo de cambio.

    Devuelve el nombre del archivo de respaldo.
    """
    conn.commit()
    respaldo = _config.DATA_DIR / f"crm_respaldo_MXN_{sello_archivo()}_{uuid.uuid4().hex[:8]}.db"
    destino = sqlite3.connect(str(respaldo))
    try:
        conn.backup(destino)
    finally:
        destino.close()
    conn.execute("UPDATE oportunidades SET monto = ROUND(monto / ?, 2);", (float(tipo_cambio),))
    conn.commit()
    set_config(conn, "moneda_datos", "USD")
    set_config(conn, "conversion_tipo_cambio", f"{float(tipo_cambio):.4f}")
    set_config(conn, "conversion_fecha", ahora())
    set_config(conn, "conversion_respaldo", respaldo.name)
    return respaldo.name


def marcar_montos_como_usd(conn) -> None:
    """El usuario confirma que los montos ya estaban capturados en USD (sin conversión)."""
    set_config(conn, "moneda_datos", "USD")
    set_config(conn, "conversion_tipo_cambio", "")
    set_config(conn, "conversion_fecha", ahora())
    set_config(conn, "conversion_respaldo", "")


def ahora() -> str:
    """Timestamp ISO en texto para columnas de auditoría."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def a_fecha(valor, por_defecto=None) -> date:
    """Convierte texto ISO a date con tolerancia a valores nulos."""
    if por_defecto is None:
        por_defecto = date.today()
    if valor in (None, "", "None"):
        return por_defecto
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(str(valor), fmt).date()
        except ValueError:
            continue
    return por_defecto


def sello_archivo() -> str:
    """Genera un sello temporal de alta precisión para nombres de archivos."""
    return datetime.now().strftime("%Y%m%d_%H%M%S_%f")


def _norm_texto(valor) -> str:
    """Minúsculas, sin acentos y con espacios colapsados (para comparar sin errores de captura)."""
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.casefold().split())


def _vacio(valor) -> bool:
    if valor is None:
        return True
    if isinstance(valor, float) and pd.isna(valor):
        return True
    return str(valor).strip().lower() in ("", "nan", "nat")


def _t(valor) -> str:
    if _vacio(valor):
        return ""
    texto = " ".join(str(valor).split())
    if re.fullmatch(r"\d+\.0", texto):  # teléfonos leídos como número
        texto = texto[:-2]
    return texto


def parse_fecha_import(valor) -> date:
    s = _t(valor)
    if not s:
        raise ValueError("vacío")
    if re.match(r"\d{4}-\d{2}-\d{2}", s):
        resultado = date.fromisoformat(s[:10])
    elif re.fullmatch(r"\d{5}(\.\d+)?", s) and 20000 < float(s) < 80000:  # número de serie de Excel
        resultado = date(1899, 12, 30) + timedelta(days=int(float(s)))
    else:
        resultado = None
        for formato in ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d.%m.%Y", "%d/%m/%Y %H:%M"):
            try:
                resultado = datetime.strptime(s, formato).date()
                break
            except ValueError:
                continue
        if resultado is None:
            raise ValueError("formato no reconocido")
    if not 2000 <= resultado.year <= 2100:
        raise ValueError("año fuera de rango")
    return resultado


def parse_q_import(valor):
    """Acepta 'Q4 2026', '2026-Q4', 'Q4-26', '4T 2026' o una fecha; devuelve 'AAAA-Qn'."""
    s = _t(valor).upper()
    if not s:
        return None
    m = re.fullmatch(r"Q\s*([1-4])\s*[-/ ]?\s*(\d{4})", s)
    if m:
        return f"{m.group(2)}-Q{m.group(1)}"
    m = re.fullmatch(r"(\d{4})\s*[-/ ]?\s*Q\s*([1-4])", s)
    if m:
        return f"{m.group(1)}-Q{m.group(2)}"
    m = re.fullmatch(r"([1-4])\s*T\s*(\d{4})", s)
    if m:
        return f"{m.group(2)}-Q{m.group(1)}"
    m = re.fullmatch(r"Q\s*([1-4])\s*[-/ ]?\s*(\d{2})", s)
    if m:
        return f"20{m.group(2)}-Q{m.group(1)}"
    try:
        return q_de_fecha(parse_fecha_import(valor))
    except ValueError:
        raise ValueError("formato no reconocido")


# ----------------------------- CLIENTES --------------------------------------


def sincronizar_cliente_desde_principal(cur, cliente_id: int) -> None:
    """Refleja el contacto principal en las columnas `contacto/email/telefono` de `clientes`.

    Esas columnas son solo una copia de lectura rápida (directorio, búsquedas, CSV);
    la fuente de verdad son los registros de `contactos`.
    """
    fila = cur.execute(
        "SELECT nombre, email, telefono FROM contactos WHERE cliente_id = ? AND principal = 1;",
        (int(cliente_id),),
    ).fetchone()
    nombre, email, telefono = (fila["nombre"], fila["email"], fila["telefono"]) if fila else ("", "", "")
    # La persona principal se consulta desde contactos y no se replica en clientes.
    return None


def upsert_contacto_principal(cur, cliente_id: int, nombre=None, email=None, telefono=None) -> None:
    """Crea o actualiza el contacto principal. Un argumento None significa «no cambiar»."""
    cid = int(cliente_id)
    actual = cur.execute(
        "SELECT id FROM contactos WHERE cliente_id = ? AND principal = 1;", (cid,)
    ).fetchone()
    datos = {"nombre": nombre, "email": email, "telefono": telefono}
    datos = {k: (v or "").strip() for k, v in datos.items() if v is not None}
    if actual is None:
        if not any(datos.values()):
            sincronizar_cliente_desde_principal(cur, cid)
            return
        otro = cur.execute("SELECT id FROM contactos WHERE cliente_id = ? ORDER BY id LIMIT 1;", (cid,)).fetchone()
        if otro is not None:  # ya hay contactos, ninguno principal: se promueve el primero
            cur.execute("UPDATE contactos SET principal = 1 WHERE id = ?;", (otro["id"],))
            actual = otro
        else:
            cur.execute(
                """
                INSERT INTO contactos (cliente_id, nombre, email, telefono, principal, creado_en)
                VALUES (?, ?, ?, ?, 1, ?);
                """,
                (cid, datos.get("nombre", ""), datos.get("email", ""), datos.get("telefono", ""), ahora()),
            )
            sincronizar_cliente_desde_principal(cur, cid)
            return
    if datos:
        columnas = ", ".join(f"{c} = ?" for c in datos)  # claves fijas del dict: sin riesgo de inyección
        cur.execute(f"UPDATE contactos SET {columnas} WHERE id = ?;", (*datos.values(), actual["id"]))
    sincronizar_cliente_desde_principal(cur, cid)


def crear_cliente(conn, nombre_empresa, contacto, email, telefono, tipo, origen_lead="Sin especificar") -> int:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO clientes (nombre_empresa, tipo, creado_en, origen_lead)
            VALUES (?, ?, ?, ?);
            """,
            (nombre_empresa.strip(), tipo, ahora(), origen_lead),
        )
        nuevo_id = int(cur.lastrowid)
        upsert_contacto_principal(cur, nuevo_id, contacto, email, telefono)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return nuevo_id


def actualizar_cliente(conn, cliente_id, nombre_empresa, contacto, email, telefono, tipo) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE clientes SET nombre_empresa = ?, tipo = ? WHERE id = ?;",
            (nombre_empresa.strip(), tipo, int(cliente_id)),
        )
        upsert_contacto_principal(cur, cliente_id, contacto, email, telefono)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def buscar_lead_por_nombre(conn, nombre: str, excluir_id=None):
    """Devuelve el lead cuyo nombre coincide (sin importar mayúsculas ni acentos), o None."""
    clave = _norm_texto(nombre)
    if not clave:
        return None
    for f in conn.execute("SELECT id, nombre_empresa FROM clientes;"):
        if _norm_texto(f["nombre_empresa"]) == clave and (excluir_id is None or int(f["id"]) != int(excluir_id)):
            return f
    return None


def eliminar_cliente(conn, cliente_id: int) -> None:
    cur = conn.cursor()
    cur.execute("DELETE FROM clientes WHERE id = ?;", (int(cliente_id),))
    conn.commit()


def df_clientes(conn) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT c.id,
               c.nombre_empresa,
               COALESCE((SELECT k.nombre FROM contactos k WHERE k.cliente_id = c.id AND k.principal = 1), '') AS contacto,
               COALESCE((SELECT k.email FROM contactos k WHERE k.cliente_id = c.id AND k.principal = 1), '') AS email,
               COALESCE((SELECT k.telefono FROM contactos k WHERE k.cliente_id = c.id AND k.principal = 1), '') AS telefono,
               c.tipo, c.origen_lead,
               c.creado_en,
               (SELECT COUNT(*) FROM oportunidades o WHERE o.cliente_id = c.id) AS oportunidades,
               (SELECT COUNT(*) FROM actividades s WHERE s.cliente_id = c.id)   AS interacciones,
               (SELECT COUNT(*) FROM tareas t
                 WHERE t.cliente_id = c.id AND t.estado = 'Pendiente')          AS tareas_pendientes
          FROM clientes c
         ORDER BY c.nombre_empresa COLLATE NOCASE ASC;
        """,
        conn,
    )


def df_contactos(conn, cliente_id=None) -> pd.DataFrame:
    filtro, params = ("WHERE k.cliente_id = ?", (int(cliente_id),)) if cliente_id is not None else ("", ())
    return pd.read_sql_query(
        f"""
        SELECT k.id, k.cliente_id, c.nombre_empresa AS cliente, k.nombre, k.puesto, k.email, k.telefono,
               k.principal, k.creado_en
          FROM contactos k
          JOIN clientes c ON c.id = k.cliente_id
          {filtro}
         ORDER BY k.principal DESC, k.nombre COLLATE NOCASE ASC, k.id ASC;
        """,
        conn,
        params=params,
    )


def obtener_cliente(conn, cliente_id: int):
    cur = conn.cursor()
    cur.execute("SELECT * FROM clientes WHERE id = ?;", (int(cliente_id),))
    return cur.fetchone()


# --------------------------- OPORTUNIDADES -----------------------------------


def id_contacto_principal(cur, cliente_id):
    fila = cur.execute(
        "SELECT id FROM contactos WHERE cliente_id = ? AND principal = 1;", (int(cliente_id),)
    ).fetchone()
    return None if fila is None else int(fila["id"])


_SIN_CAMBIO = object()


def crear_oportunidad(
    conn, cliente_id, proyecto, categoria_ti, etapa, monto, probabilidad, trimestre_cierre, contacto_id=_SIN_CAMBIO
) -> int:
    cur = conn.cursor()
    ts = ahora()
    if contacto_id is _SIN_CAMBIO:  # por omisión el proyecto queda con el contacto principal del lead
        contacto_id = id_contacto_principal(cur, cliente_id)
    cur.execute(
        """
        INSERT INTO oportunidades
              (cliente_id, proyecto, categoria_ti, etapa, monto, probabilidad,
               trimestre_cierre, contacto_id, creado_en, actualizado_en)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            int(cliente_id),
            proyecto.strip(),
            categoria_ti,
            etapa,
            float(monto),
            int(probabilidad),
            trimestre_cierre if q_valido(trimestre_cierre) else None,
            None if contacto_id is None else int(contacto_id),
            ts,
            ts,
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


def actualizar_oportunidad(
    conn, oportunidad_id, cliente_id, proyecto, categoria_ti, etapa, monto, probabilidad, trimestre_cierre,
    contacto_id=_SIN_CAMBIO,
) -> None:
    cur = conn.cursor()
    anterior = cur.execute("SELECT cliente_id, contacto_id FROM oportunidades WHERE id = ?;", (int(oportunidad_id),)).fetchone()
    if contacto_id is _SIN_CAMBIO:
        # Si el proyecto cambia de lead, su contacto anterior ya no aplica.
        contacto_id = anterior["contacto_id"] if anterior and int(anterior["cliente_id"]) == int(cliente_id) else None
    cur.execute(
        """
        UPDATE oportunidades
           SET cliente_id = ?, proyecto = ?, categoria_ti = ?, etapa = ?, monto = ?,
               probabilidad = ?, trimestre_cierre = ?, contacto_id = ?, actualizado_en = ?
         WHERE id = ?;
        """,
        (
            int(cliente_id),
            proyecto.strip(),
            categoria_ti,
            etapa,
            float(monto),
            int(probabilidad),
            trimestre_cierre if q_valido(trimestre_cierre) else None,
            None if contacto_id is None else int(contacto_id),
            ahora(),
            int(oportunidad_id),
        ),
    )
    conn.commit()


def mover_etapa(conn, oportunidad_id: int, etapa_destino: str, aplicar_probabilidad: bool = True) -> None:
    """Mueve una oportunidad de etapa aplicando (o no) la probabilidad sugerida.

    Al marcarla como Ganada, su trimestre de cierre pasa a ser el Q actual
    (el Q en que realmente se cerró), para que la proyección por Q sea fiel.
    """
    cur = conn.cursor()
    if aplicar_probabilidad:
        cur.execute(
            """
            UPDATE oportunidades
               SET etapa = ?, probabilidad = ?, actualizado_en = ?
             WHERE id = ?;
            """,
            (etapa_destino, PROBABILIDAD_SUGERIDA[etapa_destino], ahora(), int(oportunidad_id)),
        )
    else:
        cur.execute(
            "UPDATE oportunidades SET etapa = ?, actualizado_en = ? WHERE id = ?;",
            (etapa_destino, ahora(), int(oportunidad_id)),
        )
    if etapa_destino == "Ganada":
        cur.execute(
            "UPDATE oportunidades SET trimestre_cierre = ? WHERE id = ?;",
            (q_actual(), int(oportunidad_id)),
        )
    conn.commit()


def eliminar_oportunidad(conn, oportunidad_id: int) -> None:
    cur = conn.cursor()
    cur.execute("DELETE FROM oportunidades WHERE id = ?;", (int(oportunidad_id),))
    conn.commit()


def df_oportunidades(conn) -> pd.DataFrame:
    df = pd.read_sql_query(
        """
        SELECT o.id,
               o.cliente_id,
               c.nombre_empresa AS cliente,
               COALESCE(NULLIF(k.nombre, ''),
                        (SELECT NULLIF(kp.nombre, '') FROM contactos kp
                          WHERE kp.cliente_id = o.cliente_id AND kp.principal = 1), '') AS contacto,
               o.contacto_id,
               c.tipo           AS tipo_cliente, c.origen_lead,
               o.proyecto,
               o.categoria_ti,
               o.etapa,
               o.monto,
               o.probabilidad,
               o.trimestre_cierre,
               o.creado_en,
               o.actualizado_en
          FROM oportunidades o
          JOIN clientes c ON c.id = o.cliente_id
          LEFT JOIN contactos k ON k.id = o.contacto_id
         ORDER BY o.trimestre_cierre IS NULL, o.trimestre_cierre ASC, o.monto DESC;
        """,
        conn,
    )
    if not df.empty:
        df["monto"] = pd.to_numeric(df["monto"], errors="coerce").fillna(0.0)
        df["probabilidad"] = pd.to_numeric(df["probabilidad"], errors="coerce").fillna(0).astype(int)
        df["valor_ponderado"] = (df["monto"] * df["probabilidad"] / 100.0).round(2)
        df["categoria_ti"] = df["categoria_ti"].fillna("General")
    else:
        df["valor_ponderado"] = pd.Series(dtype="float64")
    df["trimestre"] = df["trimestre_cierre"].apply(q_etiqueta)
    return df


def obtener_oportunidad(conn, oportunidad_id: int):
    cur = conn.cursor()
    cur.execute("SELECT * FROM oportunidades WHERE id = ?;", (int(oportunidad_id),))
    return cur.fetchone()


# --------------------------- CATÁLOGO DE ACCIONES ----------------------------


def df_acciones(conn, solo_activas: bool = False) -> pd.DataFrame:
    return pd.read_sql_query(
        f"""
        SELECT a.id,
               a.nombre,
               a.activa,
               a.orden,
               (SELECT COUNT(*) FROM actividades x WHERE x.accion_id = a.id) AS usos
          FROM catalogo_acciones a
         {"WHERE a.activa = 1" if solo_activas else ""}
         ORDER BY a.orden ASC, a.nombre COLLATE NOCASE ASC;
        """,
        conn,
    )


def _nombre_accion_limpio(nombre: str) -> str:
    limpio = " ".join(str(nombre or "").split())
    if not limpio:
        raise ValueError("El nombre de la acción no puede estar vacío.")
    return limpio


def crear_accion(conn, nombre: str) -> int:
    nombre = _nombre_accion_limpio(nombre)
    cur = conn.cursor()
    ultimo = cur.execute("SELECT COALESCE(MAX(orden), 0) FROM catalogo_acciones;").fetchone()[0]
    try:
        cur.execute(
            "INSERT INTO catalogo_acciones (nombre, activa, orden, creado_en) VALUES (?, 1, ?, ?);",
            (nombre, int(ultimo) + 10, ahora()),
        )
    except sqlite3.IntegrityError:
        conn.rollback()
        raise ValueError("Ya existe una acción con ese nombre.")
    conn.commit()
    return int(cur.lastrowid)


def renombrar_accion(conn, accion_id: int, nombre: str) -> None:
    nombre = _nombre_accion_limpio(nombre)
    try:
        conn.execute("UPDATE catalogo_acciones SET nombre = ? WHERE id = ?;", (nombre, int(accion_id)))
    except sqlite3.IntegrityError:
        conn.rollback()
        raise ValueError("Ya existe una acción con ese nombre.")
    conn.commit()


def cambiar_estado_accion(conn, accion_id: int, activa: bool) -> None:
    conn.execute("UPDATE catalogo_acciones SET activa = ? WHERE id = ?;", (1 if activa else 0, int(accion_id)))
    conn.commit()


def eliminar_accion(conn, accion_id: int) -> None:
    """Solo se pueden eliminar acciones sin registros; las demás se desactivan."""
    usos = conn.execute("SELECT COUNT(*) FROM actividades WHERE accion_id = ?;", (int(accion_id),)).fetchone()[0]
    if usos:
        raise ValueError("La acción tiene actividades registradas: desactívala en lugar de eliminarla.")
    conn.execute("DELETE FROM catalogo_acciones WHERE id = ?;", (int(accion_id),))
    conn.commit()


# ------------------------------ ACTIVIDADES ----------------------------------


def crear_actividad(conn, fecha, cliente_id, accion_id, notas: str = "", contacto_id=None, oportunidad_id=None,
                    *, origen_consulta=None, referencia="", categoria=None) -> int:
    with conn:
        return _crear_actividad(conn, fecha, cliente_id, accion_id, notas, contacto_id, oportunidad_id,
                                origen_consulta, referencia, categoria)


def _crear_actividad(conn, fecha, cliente_id, accion_id, notas: str = "", contacto_id=None, oportunidad_id=None,
                     origen_consulta=None, referencia="", categoria=None) -> int:
    cur = conn.cursor()
    if categoria is None:
        accion = cur.execute("SELECT nombre FROM catalogo_acciones WHERE id=?", (int(accion_id),)).fetchone()
        categoria = clasificar_actividad(notas, accion[0] if accion else "")
    ts = ahora()
    cur.execute(
        """
        INSERT INTO actividades (fecha, cliente_id, accion_id, notas, creado_en, actualizado_en,
                                 contacto_id, oportunidad_id, origen_consulta, referencia, categoria)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            fecha.isoformat() if isinstance(fecha, date) else fecha,
            None if cliente_id is None else int(cliente_id),
            int(accion_id),
            (notas or "").strip(),
            ts,
            ts,
            contacto_id,
            oportunidad_id,
            origen_consulta,
            referencia.strip() if origen_consulta else "",
            categoria,
        ),
    )
    return int(cur.lastrowid)


def actualizar_actividad(conn, actividad_id, fecha, cliente_id, accion_id, notas: str = "",
                         contacto_id=_SIN_CAMBIO, oportunidad_id=_SIN_CAMBIO, *,
                         origen_consulta=_SIN_CAMBIO, referencia="", categoria=None) -> None:
    conn.execute(
        """
        UPDATE actividades
           SET contacto_id = CASE WHEN ? THEN ?
                                  WHEN cliente_id = ? THEN contacto_id END,
               oportunidad_id = CASE WHEN ? THEN ?
                                     WHEN cliente_id = ? THEN oportunidad_id END,
               origen_consulta = CASE WHEN ? THEN origen_consulta ELSE ? END,
               referencia = CASE WHEN ? THEN referencia ELSE ? END,
               categoria = COALESCE(?, categoria),
               fecha = ?, cliente_id = ?, accion_id = ?, notas = ?, actualizado_en = ?
         WHERE id = ?;
        """,
        (
            contacto_id is not _SIN_CAMBIO,
            None if contacto_id is _SIN_CAMBIO else contacto_id,
            cliente_id,
            oportunidad_id is not _SIN_CAMBIO,
            None if oportunidad_id is _SIN_CAMBIO else oportunidad_id,
            cliente_id,
            origen_consulta is _SIN_CAMBIO,
            None if origen_consulta is _SIN_CAMBIO else origen_consulta,
            origen_consulta is _SIN_CAMBIO,
            referencia.strip() if origen_consulta else "",
            categoria,
            fecha.isoformat() if isinstance(fecha, date) else fecha,
            None if cliente_id is None else int(cliente_id),
            int(accion_id),
            (notas or "").strip(),
            ahora(),
            int(actividad_id),
        ),
    )
    conn.commit()


def cambiar_categoria_actividad(conn, actividad_id, anterior, categoria):
    with conn:
        resultado = conn.execute("""UPDATE actividades SET categoria=?, actualizado_en=?
                                    WHERE id=? AND categoria=?""",
                                 (categoria, ahora(), int(actividad_id), anterior))
        if not resultado.rowcount:
            raise ValueError("La actividad cambió o se eliminó. Actualiza la vista antes de guardar.")


def eliminar_actividad(conn, actividad_id: int) -> None:
    conn.execute("DELETE FROM actividades WHERE id = ?;", (int(actividad_id),))
    conn.commit()


def df_actividades(conn, desde=None, hasta=None) -> pd.DataFrame:
    """Actividades con acción y cliente ya resueltos (cliente opcional)."""
    filtros, params = [], []
    if desde is not None:
        filtros.append("a.fecha >= ?")
        params.append(desde.isoformat() if isinstance(desde, date) else desde)
    if hasta is not None:
        filtros.append("a.fecha <= ?")
        params.append(hasta.isoformat() if isinstance(hasta, date) else hasta)
    donde = ("WHERE " + " AND ".join(filtros)) if filtros else ""
    return pd.read_sql_query(
        f"""
        SELECT a.id,
               a.fecha,
               a.cliente_id,
               a.contacto_id,
               a.oportunidad_id,
               COALESCE(o.proyecto, '') AS proyecto,
               COALESCE(c.nombre_empresa, CASE WHEN a.origen_consulta IS NOT NULL
                        THEN 'Lead sin identificar' ELSE '{SIN_CLIENTE}' END) AS cliente,
               COALESCE(a.origen_consulta, '') AS origen_consulta, a.referencia,
               COALESCE(a.origen_consulta, c.origen_lead, '') AS origen_lead,
               COALESCE(NULLIF(k.nombre,''), NULLIF(k.email,''), NULLIF(k.telefono,''), '') AS contacto,
               a.accion_id,
               ca.nombre AS accion,
               a.categoria,
               a.notas,
               a.creado_en
          FROM actividades a
          JOIN catalogo_acciones ca ON ca.id = a.accion_id
          LEFT JOIN clientes c ON c.id = a.cliente_id
          LEFT JOIN oportunidades o ON o.id = a.oportunidad_id AND o.cliente_id = c.id
          LEFT JOIN contactos k ON k.cliente_id = c.id AND
               (k.id = a.contacto_id OR (a.contacto_id IS NULL AND k.principal = 1))
          {donde}
         ORDER BY a.fecha DESC, a.id DESC;
        """,
        conn,
        params=params,
    )


# ------------------------------ TAREAS ---------------------------------------


def crear_tarea(conn, cliente_id, tarea, fecha_limite, estado, prioridad, contacto_id=None, oportunidad_id=None) -> int:
    with conn:
        return _crear_tarea(conn, cliente_id, tarea, fecha_limite, estado, prioridad, contacto_id, oportunidad_id)


def _crear_tarea(conn, cliente_id, tarea, fecha_limite, estado, prioridad, contacto_id=None, oportunidad_id=None) -> int:
    cur = conn.cursor()
    ts = ahora()
    cur.execute(
        """
        INSERT INTO tareas (cliente_id, contacto_id, oportunidad_id, tarea, fecha_limite, estado, prioridad, creado_en, actualizado_en)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            int(cliente_id),
            None if contacto_id is None else int(contacto_id),
            None if oportunidad_id is None else int(oportunidad_id),
            tarea.strip(),
            fecha_limite.isoformat() if isinstance(fecha_limite, date) else fecha_limite,
            estado,
            prioridad,
            ts,
            ts,
        ),
    )
    return int(cur.lastrowid)


def actualizar_tarea(conn, tarea_id, cliente_id, tarea, fecha_limite, estado, prioridad, contacto_id=_SIN_CAMBIO, oportunidad_id=_SIN_CAMBIO) -> None:
    with conn:
        return _actualizar_tarea(conn, tarea_id, cliente_id, tarea, fecha_limite, estado, prioridad, contacto_id, oportunidad_id)


def _actualizar_tarea(conn, tarea_id, cliente_id, tarea, fecha_limite, estado, prioridad, contacto_id=_SIN_CAMBIO, oportunidad_id=_SIN_CAMBIO) -> None:
    cur = conn.cursor()
    if contacto_id is _SIN_CAMBIO or oportunidad_id is _SIN_CAMBIO:
        anterior = cur.execute("SELECT contacto_id, oportunidad_id FROM tareas WHERE id=? AND cliente_id=?",
                               (int(tarea_id), int(cliente_id))).fetchone()
        if contacto_id is _SIN_CAMBIO:
            contacto_id = anterior[0] if anterior else None
        if oportunidad_id is _SIN_CAMBIO:
            oportunidad_id = anterior[1] if anterior else None
    cur.execute(
        """
        UPDATE tareas
           SET cliente_id = ?, contacto_id = ?, oportunidad_id = ?, tarea = ?, fecha_limite = ?, estado = ?, prioridad = ?, actualizado_en = ?
         WHERE id = ?;
        """,
        (
            int(cliente_id),
            None if contacto_id is None else int(contacto_id),
            None if oportunidad_id is None else int(oportunidad_id),
            tarea.strip(),
            fecha_limite.isoformat() if isinstance(fecha_limite, date) else fecha_limite,
            estado,
            prioridad,
            ahora(),
            int(tarea_id),
        ),
    )


def actividad_de_tarea(conn, tarea_id):
    fila = conn.execute("SELECT actividad_id FROM tarea_actividad WHERE tarea_id = ?",
                        (tarea_id,)).fetchone()
    return fila[0] if fila else None


def completar_tarea(conn, tarea_id, accion_id, notas, datos=None, *, categoria=None):
    """Guarda la tarea y su primer registro diario en una sola transacción."""
    with conn:
        if tarea_id is None:
            cliente, texto, limite, prioridad, *vinculos = datos
            tarea_id = _crear_tarea(conn, cliente, texto, limite, "Completada", prioridad, *vinculos)
        elif datos is not None:
            cliente, texto, limite, prioridad, *vinculos = datos
            _actualizar_tarea(conn, tarea_id, cliente, texto, limite, "Completada", prioridad, *vinculos)
        else:
            conn.execute("UPDATE tareas SET estado='Completada', actualizado_en=? WHERE id=? AND estado='Pendiente'",
                         (ahora(), tarea_id))

        # La escritura anterior serializa confirmaciones simultáneas en SQLite.
        fila = conn.execute("SELECT cliente_id, contacto_id, oportunidad_id FROM tareas WHERE id=?", (tarea_id,)).fetchone()
        if not fila:
            raise ValueError("La tarea ya no existe.")
        previa = actividad_de_tarea(conn, tarea_id)
        if previa:
            return previa, False
        if not conn.execute("SELECT 1 FROM catalogo_acciones WHERE id=? AND activa=1",
                            (accion_id,)).fetchone():
            raise ValueError("Selecciona una acción activa para registrar la tarea.")
        actividad = _crear_actividad(conn, date.today(), fila[0], accion_id, notas, fila[1], fila[2], categoria=categoria)
        conn.execute("INSERT INTO tarea_actividad(tarea_id, actividad_id) VALUES (?, ?)",
                     (tarea_id, actividad))
        return actividad, True


def cambiar_estado_tarea(conn, tarea_id: int, estado: str) -> None:
    cur = conn.cursor()
    cur.execute(
        "UPDATE tareas SET estado = ?, actualizado_en = ? WHERE id = ?;",
        (estado, ahora(), int(tarea_id)),
    )
    conn.commit()


def eliminar_tarea(conn, tarea_id: int) -> None:
    cur = conn.cursor()
    cur.execute("DELETE FROM tareas WHERE id = ?;", (int(tarea_id),))
    conn.commit()


def df_tareas(conn) -> pd.DataFrame:
    df = pd.read_sql_query(
        """
        SELECT t.id,
               t.cliente_id,
               c.nombre_empresa AS cliente,
               t.contacto_id,
               t.oportunidad_id,
               COALESCE(o.proyecto, '') AS proyecto,
               COALESCE(NULLIF(k.nombre,''), NULLIF(k.email,''), NULLIF(k.telefono,''), '') AS contacto,
               t.tarea,
               t.fecha_limite,
               t.estado,
               t.prioridad,
               t.creado_en,
               t.actualizado_en
          FROM tareas t
          JOIN clientes c ON c.id = t.cliente_id
          LEFT JOIN oportunidades o ON o.id = t.oportunidad_id AND o.cliente_id = c.id
          LEFT JOIN contactos k ON k.cliente_id = c.id AND
               (k.id = t.contacto_id OR (t.contacto_id IS NULL AND k.principal = 1))
         ORDER BY t.estado ASC, t.fecha_limite ASC, t.id DESC;
        """,
        conn,
    )
    if not df.empty:
        hoy = date.today()
        df["_fecha"] = df["fecha_limite"].apply(lambda v: a_fecha(v, date(2100, 1, 1)))
        df["dias_restantes"] = df["_fecha"].apply(lambda f: (f - hoy).days)
        df["situacion"] = df.apply(
            lambda fila: clasificar_tarea(fila["estado"], fila["_fecha"], hoy), axis=1
        )
    else:
        df["_fecha"] = pd.Series(dtype="object")
        df["dias_restantes"] = pd.Series(dtype="int64")
        df["situacion"] = pd.Series(dtype="object")
    return df


def clasificar_tarea(estado: str, fecha_limite: date, hoy: date) -> str:
    """Clasifica la tarea en Completada / Vencida / Para hoy / Próxima."""
    if estado == "Completada":
        return "Completada"
    if fecha_limite < hoy:
        return "Vencida"
    if fecha_limite == hoy:
        return "Para hoy"
    return "Próxima"


# =============================================================================
# UTILIDADES PARA CAMBIOS TRANSACCIONALES EN CONTACTOS Y OPORTUNIDADES
# =============================================================================
# Contactos se guardan como una diferencia validada respecto al registro seleccionado;
# el guardado se aplica en una sola transacción y conserva el principal único por cuenta.

ETIQUETA_SIN_CONTACTO = "— Sin contacto —"
CAMPOS_PROYECTO = ["proyecto", "categoria_ti", "etapa", "monto", "probabilidad", "q", "contacto"]
CAMPOS_CONTACTO = ["nombre", "puesto", "email", "telefono", "principal"]


def _igual(a, b) -> bool:
    if _vacio(a) and _vacio(b):
        return True
    if _vacio(a) or _vacio(b):
        return False
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return _t(a) == _t(b)


def calcular_cambios(original: pd.DataFrame, editado: pd.DataFrame, campos: list, clave_vacio: list) -> dict:
    """Compara la tabla original con la editada. `clave_vacio`: campos que, todos vacíos, descartan una fila nueva."""
    base = {int(r["id"]): r for r in original.to_dict("records")}
    nuevos, modificados, vistos = [], [], set()
    for fila in editado.to_dict("records"):
        if _vacio(fila.get("id")):
            if all(_vacio(fila.get(c)) or fila.get(c) in (0, 0.0, False) for c in clave_vacio):
                continue  # fila nueva en blanco: se ignora
            nuevos.append(fila)
            continue
        rid = int(fila["id"])
        vistos.add(rid)
        previa = base.get(rid)
        if previa is None:
            continue
        cambiados = [c for c in campos if not _igual(fila.get(c), previa.get(c))]
        if cambiados:
            modificados.append({"id": rid, "campos": cambiados, "fila": fila})
    eliminados = [i for i in base if i not in vistos]
    return {"nuevos": nuevos, "modificados": modificados, "eliminados": eliminados}


def actualizar_datos_lead(conn, cliente_id: int, nombre_empresa: str, tipo: str, origen_lead=None) -> None:
    conn.execute(
        "UPDATE clientes SET nombre_empresa = ?, tipo = ?, origen_lead = COALESCE(?, origen_lead) WHERE id = ?;",
        (nombre_empresa.strip(), tipo, origen_lead, int(cliente_id)),
    )
    conn.commit()


def hay_cambios(c: dict) -> bool:
    return bool(c["nuevos"] or c["modificados"] or c["eliminados"])


def resumen_cambios(c: dict) -> str:
    partes = []
    if c["nuevos"]:
        partes.append(f"{len(c['nuevos'])} nuevo(s)")
    if c["modificados"]:
        partes.append(f"{len(c['modificados'])} modificado(s)")
    if c["eliminados"]:
        partes.append(f"{len(c['eliminados'])} a eliminar")
    return ", ".join(partes)


def q_desde_etiqueta(valor):
    """'Q4 2026' -> '2026-Q4'; 'Sin Q asignado' o vacío -> None."""
    if _vacio(valor) or str(valor).strip() == SIN_Q:
        return None
    return parse_q_import(valor)


def opciones_q_etiquetas(extra=()) -> list:
    claves = set(opciones_q())
    claves |= {q for q in extra if q_valido(q)}
    return [SIN_Q] + [q_etiqueta(q) for q in sorted(claves)]


def mapa_contactos_lead(conn, cliente_id: int) -> tuple:
    """Devuelve ({etiqueta: id}, {id: etiqueta}) de los contactos de un lead (etiquetas únicas)."""
    por_etiqueta, por_id, usadas = {}, {}, set()
    for f in df_contactos(conn, cliente_id).to_dict("records"):
        base = (f["nombre"] or f["email"] or f["telefono"] or f"Contacto {int(f['id'])}").strip()
        etiqueta = base if base not in usadas else f"{base} (#{int(f['id'])})"
        usadas.add(etiqueta)
        por_etiqueta[etiqueta] = int(f["id"])
        por_id[int(f["id"])] = etiqueta
    return por_etiqueta, por_id


def df_editor_proyectos(conn, cliente_id: int, por_id: dict) -> pd.DataFrame:
    df = df_oportunidades(conn)
    df = df[df["cliente_id"] == int(cliente_id)] if not df.empty else df
    filas = []
    for f in df.to_dict("records"):
        cid = None if _vacio(f.get("contacto_id")) else int(f["contacto_id"])
        filas.append(
            {
                "id": int(f["id"]),
                "proyecto": f["proyecto"],
                "categoria_ti": f["categoria_ti"],
                "etapa": f["etapa"],
                "monto": float(f["monto"]),
                "probabilidad": int(f["probabilidad"]),
                "q": q_etiqueta(f["trimestre_cierre"]),
                "contacto": por_id.get(cid, ETIQUETA_SIN_CONTACTO),
            }
        )
    return pd.DataFrame(filas, columns=["id", *CAMPOS_PROYECTO])


def _fila_proyecto_a_db(fila: dict, mapa_contacto: dict) -> tuple:
    """Valida y traduce una fila del editor a columnas de la BD. Devuelve (dict, [errores])."""
    errores, d = [], {}
    d["proyecto"] = _t(fila.get("proyecto"))
    if not d["proyecto"]:
        errores.append("el proyecto no puede estar vacío")
    d["categoria_ti"] = _t(fila.get("categoria_ti"))
    if d["categoria_ti"] not in CATEGORIAS_TI:
        errores.append("elige una categoría de la lista")
    d["etapa"] = _t(fila.get("etapa"))
    if d["etapa"] not in ETAPAS:
        errores.append("elige una etapa de la lista")
    try:
        d["monto"] = float(fila.get("monto"))
        if d["monto"] <= 0:
            raise ValueError
    except (TypeError, ValueError):
        errores.append("el monto debe ser mayor que cero")
    try:
        d["probabilidad"] = int(round(float(fila.get("probabilidad"))))
        if not 0 <= d["probabilidad"] <= 100:
            raise ValueError
    except (TypeError, ValueError):
        errores.append("la probabilidad debe estar entre 0 y 100")
    try:
        d["trimestre_cierre"] = q_desde_etiqueta(fila.get("q"))
    except ValueError:
        errores.append("el Q de cierre no es válido")
    etiqueta = _t(fila.get("contacto"))
    d["contacto_id"] = mapa_contacto.get(etiqueta) if etiqueta and etiqueta != ETIQUETA_SIN_CONTACTO else None
    return d, errores


_CAMPO_A_COLUMNA = {"q": "trimestre_cierre", "contacto": "contacto_id"}


def validar_cambios_proyectos(cambios: dict, mapa_contacto: dict) -> list:
    problemas = []
    for i, fila in enumerate(cambios["nuevos"], start=1):
        _, errores = _fila_proyecto_a_db(fila, mapa_contacto)
        problemas += [f"Proyecto nuevo #{i}: {e}." for e in errores]
    for m in cambios["modificados"]:
        _, errores = _fila_proyecto_a_db(m["fila"], mapa_contacto)
        problemas += [f"Proyecto ID {m['id']}: {e}." for e in errores]
    return problemas


def guardar_cambios_proyectos(conn, cliente_id, cambios: dict, mapa_contacto: dict) -> str:
    """Aplica altas, ediciones y bajas de proyectos de un lead en una sola transacción."""
    cur, ts = conn.cursor(), ahora()
    try:
        for fila in cambios["nuevos"]:
            d, _ = _fila_proyecto_a_db(fila, mapa_contacto)
            if d["etapa"] == "Ganada" and not d["trimestre_cierre"]:
                d["trimestre_cierre"] = q_actual()
            cur.execute(
                """
                INSERT INTO oportunidades (cliente_id, proyecto, categoria_ti, etapa, monto, probabilidad,
                                           trimestre_cierre, contacto_id, creado_en, actualizado_en)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (int(cliente_id), d["proyecto"], d["categoria_ti"], d["etapa"], d["monto"], d["probabilidad"],
                 d["trimestre_cierre"], d["contacto_id"], ts, ts),
            )
        for m in cambios["modificados"]:
            d, _ = _fila_proyecto_a_db(m["fila"], mapa_contacto)
            cols = {_CAMPO_A_COLUMNA.get(c, c): d[_CAMPO_A_COLUMNA.get(c, c)] for c in m["campos"]}
            # Igual que el Kanban: al cambiar de etapa sin tocar la probabilidad se aplica la sugerida,
            # y al pasar a Ganada el Q de cierre es el trimestre actual.
            if "etapa" in cols and "probabilidad" not in cols:
                cols["probabilidad"] = PROBABILIDAD_SUGERIDA[cols["etapa"]]
            if cols.get("etapa") == "Ganada" and "trimestre_cierre" not in cols:
                cols["trimestre_cierre"] = q_actual()
            columnas = ", ".join(f"{c} = ?" for c in cols)  # nombres de columna fijos (lista blanca interna)
            filtro, extra = ("AND cliente_id = ?", (int(cliente_id),)) if cliente_id is not None else ("", ())
            cur.execute(
                f"UPDATE oportunidades SET {columnas}, actualizado_en = ? WHERE id = ? {filtro};",
                (*cols.values(), ts, m["id"], *extra),
            )
        for oid in cambios["eliminados"]:
            cur.execute("DELETE FROM oportunidades WHERE id = ? AND cliente_id = ?;", (int(oid), int(cliente_id)))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return resumen_cambios(cambios)


# ------------------------------- contactos ----------------------------------


def df_editor_contactos(conn, cliente_id: int) -> pd.DataFrame:
    df = df_contactos(conn, cliente_id)
    return pd.DataFrame(
        [
            {"id": int(f["id"]), "nombre": f["nombre"], "puesto": f["puesto"], "email": f["email"],
             "telefono": f["telefono"], "principal": bool(f["principal"])}
            for f in df.to_dict("records")
        ],
        columns=["id", *CAMPOS_CONTACTO],
    )


def validar_contactos_editados(editado: pd.DataFrame) -> list:
    problemas, principales, filas = [], 0, 0
    for i, f in enumerate(editado.to_dict("records"), start=1):
        if all(_vacio(f.get(c)) or f.get(c) in (False,) for c in CAMPOS_CONTACTO):
            continue
        filas += 1
        if not _t(f.get("nombre")):
            problemas.append(f"Contacto #{i}: el nombre es obligatorio.")
        correo = _t(f.get("email"))
        if correo and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", correo):
            problemas.append(f"Contacto #{i}: el correo «{correo}» no tiene un formato válido.")
        principales += 1 if bool(f.get("principal")) else 0
    if principales > 1:
        problemas.append("Solo un contacto puede ser el principal.")
    return problemas


def guardar_contactos_lead(conn, cliente_id: int, original: pd.DataFrame, editado: pd.DataFrame) -> str:
    cambios = calcular_cambios(original, editado, CAMPOS_CONTACTO, ["nombre", "puesto", "email", "telefono"])
    cur, cid, ts = conn.cursor(), int(cliente_id), ahora()
    # Principal final: el marcado; si ninguno, el primero que quede.
    marcados = [f for f in editado.to_dict("records") if bool(f.get("principal")) and not _vacio(f.get("id"))]
    principal_id = int(marcados[0]["id"]) if marcados else None
    nuevo_principal = any(bool(f.get("principal")) for f in cambios["nuevos"])
    try:
        cur.execute("UPDATE contactos SET principal = 0 WHERE cliente_id = ?;", (cid,))
        for k in cambios["eliminados"]:
            cur.execute("DELETE FROM contactos WHERE id = ? AND cliente_id = ?;", (int(k), cid))
        for m in cambios["modificados"]:
            f = m["fila"]
            cur.execute(
                "UPDATE contactos SET nombre = ?, puesto = ?, email = ?, telefono = ? WHERE id = ? AND cliente_id = ?;",
                (_t(f.get("nombre")), _t(f.get("puesto")), _t(f.get("email")), _t(f.get("telefono")), m["id"], cid),
            )
        for f in cambios["nuevos"]:
            cur.execute(
                """
                INSERT INTO contactos (cliente_id, nombre, puesto, email, telefono, principal, creado_en)
                VALUES (?, ?, ?, ?, ?, 0, ?);
                """,
                (cid, _t(f.get("nombre")), _t(f.get("puesto")), _t(f.get("email")), _t(f.get("telefono")), ts),
            )
            if bool(f.get("principal")) and principal_id is None:
                principal_id = int(cur.lastrowid)
        if principal_id is not None and cur.execute("SELECT 1 FROM contactos WHERE id = ?;", (principal_id,)).fetchone():
            cur.execute("UPDATE contactos SET principal = 1 WHERE id = ?;", (principal_id,))
        elif not nuevo_principal:
            primero = cur.execute("SELECT id FROM contactos WHERE cliente_id = ? ORDER BY id LIMIT 1;", (cid,)).fetchone()
            if primero:
                cur.execute("UPDATE contactos SET principal = 1 WHERE id = ?;", (primero["id"],))
        sincronizar_cliente_desde_principal(cur, cid)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return resumen_cambios(cambios)


# ------------------------------- directorio ---------------------------------

CAMPOS_DIRECTORIO = ["nombre_empresa", "contacto", "email", "telefono", "tipo"]


def validar_cambios_directorio(conn, cambios: dict) -> list:
    problemas = []
    for m in cambios["modificados"]:
        f = m["fila"]
        nombre = _t(f.get("nombre_empresa"))
        if not nombre:
            problemas.append(f"Lead ID {m['id']}: el nombre de la empresa es obligatorio.")
        elif buscar_lead_por_nombre(conn, nombre, excluir_id=m["id"]):
            problemas.append(f"Lead ID {m['id']}: ya existe otro lead llamado «{nombre}».")
        if _t(f.get("tipo")) not in TIPOS_CLIENTE:
            problemas.append(f"Lead ID {m['id']}: tipo no válido.")
        correo = _t(f.get("email"))
        if correo and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", correo):
            problemas.append(f"Lead ID {m['id']}: el correo «{correo}» no tiene un formato válido.")
    return problemas


def guardar_cambios_directorio(conn, cambios: dict) -> int:
    cur = conn.cursor()
    try:
        for m in cambios["modificados"]:
            f = m["fila"]
            if "nombre_empresa" in m["campos"] or "tipo" in m["campos"]:
                cur.execute(
                    "UPDATE clientes SET nombre_empresa = ?, tipo = ? WHERE id = ?;",
                    (_t(f.get("nombre_empresa")), _t(f.get("tipo")), m["id"]),
                )
            datos_contacto = {
                "nombre": _t(f.get("contacto")) if "contacto" in m["campos"] else None,
                "email": _t(f.get("email")) if "email" in m["campos"] else None,
                "telefono": _t(f.get("telefono")) if "telefono" in m["campos"] else None,
            }
            if any(v is not None for v in datos_contacto.values()):
                upsert_contacto_principal(cur, m["id"], **datos_contacto)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return len(cambios["modificados"])

__all__ = ['CAMPOS_CONTACTO', 'CAMPOS_DIRECTORIO', 'CAMPOS_PROYECTO', 'ETIQUETA_SIN_CONTACTO', '_CAMPO_A_COLUMNA', '_SIN_CAMBIO', '_cargar_marca', '_fila_proyecto_a_db', '_igual', '_nombre_accion_limpio', '_norm_texto', '_t', '_vacio', 'a_fecha', 'actualizar_actividad', 'actualizar_cliente', 'actualizar_datos_lead', 'actualizar_oportunidad', 'actualizar_tarea', 'ahora', 'backfill_contactos', 'borrar_config', 'buscar_lead_por_nombre', 'calcular_cambios', 'cambiar_estado_accion', 'cambiar_estado_tarea', 'cargar_marca', 'clasificar_tarea', 'columnas_de_tabla', 'convertir_montos_a_usd', 'crear_accion', 'crear_actividad', 'crear_cliente', 'crear_oportunidad', 'crear_tarea', 'crear_triggers_integridad', 'df_acciones', 'df_actividades', 'df_clientes', 'df_contactos', 'df_editor_contactos', 'df_editor_proyectos', 'df_oportunidades', 'df_tareas', 'eliminar_accion', 'eliminar_actividad', 'eliminar_cliente', 'eliminar_oportunidad', 'eliminar_tarea', 'firma_marca', 'get_config', 'get_config_bin', 'get_connection', 'guardar_cambios_directorio', 'guardar_cambios_proyectos', 'guardar_contactos_lead', 'hay_cambios', 'html_logo', 'html_marca_sidebar', 'id_contacto_principal', 'init_db', 'mapa_contactos_lead', 'marcar_montos_como_usd', 'moneda_pendiente', 'mover_etapa', 'obtener_cliente', 'obtener_oportunidad', 'opciones_q', 'opciones_q_etiquetas', 'parse_fecha_import', 'parse_q_import', 'q_actual', 'q_con_meses', 'q_de_fecha', 'q_desde_etiqueta', 'q_etiqueta', 'q_orden', 'q_siguiente', 'q_valido', 'renombrar_accion', 'resumen_cambios', 'sello_archivo', 'set_config', 'set_config_bin', 'sincronizar_cliente_desde_principal', 'svg_seguro', 'tabla_proyeccion_q', 'upsert_contacto_principal', 'uri_de_imagen', 'validar_cambios_directorio', 'validar_cambios_proyectos', 'validar_contactos_editados']
