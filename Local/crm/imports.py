import base64
import difflib
import io
import os
import re
import sqlite3
import unicodedata
import zipfile
import uuid
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

from . import config as _config
from .core import clasificar_actividad
from .config import *
from .core import *
from .ui.common import *

COLUMNAS_IMPORT = {
    "Clientes": ["Empresa *", "Contacto", "Email", "Teléfono", "Tipo", "Origen del lead"],
    "Oportunidades": [
        "Empresa *", "Proyecto *", "Categoría *", "Etapa *",
        "Monto USD *", "Probabilidad %", "Q de cierre",
    ],
    # Mismo orden que el Excel de actividad diaria (fecha, empresa, canal, descripción)
    "Actividades": ["Fecha *", "Empresa", "Acción *", "Notas"],
}

# Encabezados aceptados (ya normalizados) -> campo interno. Permite subir archivos propios.
ALIAS_COLUMNAS = {
    "Clientes": {
        "empresa": "empresa", "nombre_empresa": "empresa", "cliente": "empresa", "razon_social": "empresa",
        "nombre": "empresa", "contacto": "contacto", "nombre_contacto": "contacto",
        "email": "email", "correo": "email", "correo_electronico": "email", "e_mail": "email",
        "telefono": "telefono", "tel": "telefono", "celular": "telefono",
        "tipo": "tipo", "tipo_de_cliente": "tipo",
        "origen_del_lead": "origen_lead", "origen_lead": "origen_lead", "origen": "origen_lead",
    },
    "Oportunidades": {
        "empresa": "empresa", "cliente": "empresa", "nombre_empresa": "empresa",
        "proyecto": "proyecto", "oportunidad": "proyecto", "nombre_proyecto": "proyecto",
        "linea_de_ti": "linea", "linea_ti": "linea", "categoria_ti": "linea", "categoria": "linea", "linea": "linea",
        "etapa": "etapa",
        "monto_usd": "monto", "monto": "monto", "importe": "monto", "valor": "monto",
        "probabilidad": "probabilidad", "prob": "probabilidad",
        "q_de_cierre": "q", "q": "q", "trimestre": "q", "trimestre_de_cierre": "q", "trimestre_cierre": "q",
    },
    "Actividades": {
        "fecha": "fecha",
        "empresa": "empresa", "cliente": "empresa", "empresa_contacto": "empresa", "nombre_empresa": "empresa",
        "accion": "accion", "canal": "accion", "actividad": "accion", "tipo": "accion",
        "notas": "notas", "nota": "notas", "descripcion": "notas", "comentarios": "notas",
    },
}
REQUERIDAS_IMPORT = {
    "Clientes": {"empresa"},
    "Oportunidades": {"empresa", "proyecto", "linea", "etapa", "monto"},
    "Actividades": {"fecha", "accion"},
}
ETIQUETA_CAMPO = {
    "empresa": "Empresa", "contacto": "Contacto", "email": "Email", "telefono": "Teléfono", "tipo": "Tipo",
    "proyecto": "Proyecto", "linea": "Categoría", "etapa": "Etapa", "monto": "Monto USD",
    "probabilidad": "Probabilidad %", "q": "Q de cierre", "fecha": "Fecha", "accion": "Acción", "notas": "Notas",
}

# Sinónimos habituales (normalizados) -> valor oficial del catálogo
ALIAS_ACCIONES = {
    "correo": "Correo electrónico", "email": "Correo electrónico", "e-mail": "Correo electrónico",
    "mail": "Correo electrónico", "llamada telefonica": "Llamada", "telefono": "Llamada", "call": "Llamada",
    "wsp": "WhatsApp", "whats": "WhatsApp", "mensaje de whatsapp": "WhatsApp",
    "linkedin": "LinkedIn / mensaje directo", "mensaje directo": "LinkedIn / mensaje directo",
    "visita a cliente": "Visita", "visita tecnica": "Visita", "visita a sitio": "Visita",
    "visita en sitio": "Visita", "visita tecnica en sitio": "Visita",
    "junta": "Reunión", "reunion presencial": "Reunión", "reunion / videollamada": "Reunión",
    "video llamada": "Videollamada", "videoconferencia": "Videollamada", "meet": "Videollamada",
    "google meet": "Videollamada", "teams": "Videollamada", "zoom": "Videollamada",
    "reunion virtual": "Videollamada",
    "site survey": "Levantamiento técnico (site survey)", "levantamiento": "Levantamiento técnico (site survey)",
    "cotizacion": "Envío de cotización", "enviar cotizacion": "Envío de cotización",
    "envio de cotizacion": "Envío de cotización", "envio cotizacion": "Envío de cotización",
    "seguimiento a cotizacion": "Seguimiento de cotización", "seguimiento cotizacion": "Seguimiento de cotización",
    "seguimiento general": "Seguimiento",
    "soporte": "Soporte post-venta", "postventa": "Soporte post-venta", "post venta": "Soporte post-venta",
    "prospeccion": "Prospección / investigación", "investigacion": "Prospección / investigación",
}
ALIAS_LINEAS = {}


# ------------------------------ utilidades de limpieza -----------------------




def _norm_col(valor) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _norm_texto(valor)).strip("_")






def parse_monto(valor) -> float:
    s = re.sub(r"(?i)usd|dólares|dolares|us\$|\$|\s", "", _t(valor))
    if not s:
        raise ValueError("vacío")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", s) else s.replace(",", ".")
    return float(s)


def parse_probabilidad(valor) -> int:
    s = _t(valor).replace("%", "").strip().replace(",", ".")
    numero = float(s)
    if 0 < numero <= 1:  # celda con formato de porcentaje (0.5 = 50 %)
        numero *= 100
    if not 0 <= numero <= 100:
        raise ValueError("fuera de rango")
    return int(round(numero))






def resolver_catalogo(valor, valores_oficiales, alias=None):
    """Devuelve el valor oficial que corresponde al texto capturado (o None)."""
    mapa = {_norm_texto(v): v for v in valores_oficiales}
    clave = _norm_texto(valor)
    if clave in mapa:
        return mapa[clave]
    if alias and clave in alias and _norm_texto(alias[clave]) in mapa:
        return mapa[_norm_texto(alias[clave])]
    return None


def sugerir_cercano(valor, claves_a_nombres: dict):
    cercanos = difflib.get_close_matches(_norm_texto(valor), list(claves_a_nombres), n=1, cutoff=0.72)
    return claves_a_nombres[cercanos[0]] if cercanos else None


# ------------------------------ lectura de archivos --------------------------


def _leer_csv_bytes(datos: bytes) -> pd.DataFrame:
    texto = None
    for codificacion in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            texto = datos.decode(codificacion)
            break
        except UnicodeDecodeError:
            continue
    primera = (texto or "").splitlines()[0] if texto else ""
    separador = ";" if primera.count(";") > primera.count(",") else ("\t" if primera.count("\t") > primera.count(",") else ",")
    return pd.read_csv(io.StringIO(texto or ""), sep=separador, dtype=str, keep_default_na=False)


def _hoja_de_csv(df: pd.DataFrame) -> str:
    columnas = {_norm_col(c) for c in df.columns}
    if columnas & {"proyecto", "oportunidad", "nombre_proyecto", "monto", "monto_usd"}:
        return "Oportunidades"
    if columnas & {"fecha", "accion", "canal"}:
        return "Actividades"
    return "Clientes"


def _canonizar(df: pd.DataFrame, hoja: str):
    """Renombra encabezados a campos internos y agrega el número de fila de Excel."""
    renombres, ignoradas = {}, []
    for columna in df.columns:
        destino = ALIAS_COLUMNAS[hoja].get(_norm_col(columna))
        if destino and destino not in renombres.values():
            renombres[columna] = destino
        elif not str(columna).startswith("Unnamed"):
            ignoradas.append(str(columna))
    df = df.copy()
    df["_fila"] = df.index + 2  # fila 1 = encabezados
    df = df.rename(columns=renombres)[["_fila", *renombres.values()]]
    datos = [c for c in df.columns if c != "_fila"]
    df = df[~df[datos].map(_vacio).all(axis=1)] if datos else df.iloc[0:0]
    return df, ignoradas


MAX_IMPORT_FILE_BYTES = 20 * 1024 * 1024
MAX_IMPORT_TOTAL_BYTES = 40 * 1024 * 1024
MAX_XLSX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_XLSX_MEMBERS = 1000


def leer_archivos_importacion(archivos: list):
    """Lee archivos de importación con límites de tamaño y expansión."""
    hojas, avisos = {}, []
    total_bytes = 0
    for nombre, datos in archivos:
        total_bytes += len(datos)
        if len(datos) > MAX_IMPORT_FILE_BYTES:
            raise ValueError(f"{nombre}: supera el límite de {MAX_IMPORT_FILE_BYTES // (1024 * 1024)} MB por archivo.")
        if total_bytes > MAX_IMPORT_TOTAL_BYTES:
            raise ValueError(f"La carga supera el límite total de {MAX_IMPORT_TOTAL_BYTES // (1024 * 1024)} MB.")
        if nombre.lower().endswith(".xlsx"):
            try:
                with zipfile.ZipFile(io.BytesIO(datos)) as archive:
                    miembros = archive.infolist()
                    if len(miembros) > MAX_XLSX_MEMBERS:
                        raise ValueError("El archivo Excel contiene demasiados componentes internos.")
                    expansion = sum(item.file_size for item in miembros)
                    if expansion > MAX_XLSX_UNCOMPRESSED_BYTES:
                        raise ValueError("El archivo Excel supera el límite de expansión permitido.")
                libro = pd.read_excel(io.BytesIO(datos), sheet_name=None, dtype=str)
            except ImportError:
                raise RuntimeError("Para leer archivos .xlsx instala openpyxl (pip install openpyxl) o sube los CSV.")
            for nombre_hoja, df in libro.items():
                hoja = next((h for h in COLUMNAS_IMPORT if _norm_texto(h) == _norm_texto(nombre_hoja)), None)
                if hoja is None:
                    continue
                hojas[hoja], ignoradas = _canonizar(df, hoja)
                if ignoradas:
                    avisos.append(f"Hoja {hoja}: columnas ignoradas → {', '.join(ignoradas)}")
        else:
            df = _leer_csv_bytes(datos)
            hoja = _hoja_de_csv(df)
            hojas[hoja], ignoradas = _canonizar(df, hoja)
            if ignoradas:
                avisos.append(f"{nombre}: columnas ignoradas → {', '.join(ignoradas)}")
    return hojas, avisos


# ------------------------------ validación (sin escribir en la BD) -----------


def _problema(hoja, fila, campo, nivel, detalle, valor=""):
    return {"hoja": hoja, "fila": fila, "campo": ETIQUETA_CAMPO.get(campo, campo), "nivel": nivel,
            "detalle": detalle, "valor": valor}


def validar_importacion(conn, hojas: dict, actualizar_clientes: bool = False) -> dict:
    problemas = []
    plan = {
        "clientes": {"nuevos": [], "actualizar": [], "existentes": 0, "filas": 0},
        "oportunidades": {"nuevas": [], "duplicadas": 0, "filas": 0},
        "actividades": {"nuevas": [], "duplicadas": 0, "filas": 0},
        "problemas": problemas,
        "hojas": list(hojas),
    }

    # hojas con encabezados incompletos se descartan por completo
    validas = {}
    for hoja, df in hojas.items():
        faltan = REQUERIDAS_IMPORT[hoja] - set(df.columns)
        if faltan:
            problemas.append(_problema(hoja, 1, "encabezado", "Error",
                "Faltan columnas obligatorias: " + ", ".join(ETIQUETA_CAMPO[f] for f in sorted(faltan))))
        else:
            validas[hoja] = df

    # --- estado actual de la BD ----------------------------------------------
    cli_db = {}
    for f in conn.execute("""
        SELECT c.id, c.nombre_empresa, c.tipo, c.origen_lead,
               COALESCE(k.nombre, '') AS contacto,
               COALESCE(k.email, '') AS email,
               COALESCE(k.telefono, '') AS telefono
          FROM clientes c
          LEFT JOIN contactos k ON k.cliente_id = c.id AND k.principal = 1
         ORDER BY c.id DESC;
    """):
        cli_db[_norm_texto(f["nombre_empresa"])] = dict(f)
    nombres = {k: v["nombre_empresa"] for k, v in cli_db.items()}

    # ============================ CLIENTES ====================================
    nuevos = {}
    if "Clientes" in validas:
        df = validas["Clientes"]
        plan["clientes"]["filas"] = len(df)
        for _, r in df.iterrows():
            fila, empresa = int(r["_fila"]), _t(r.get("empresa"))
            if not empresa:
                problemas.append(_problema("Clientes", fila, "empresa", "Error", "La empresa es obligatoria."))
                continue
            clave = _norm_texto(empresa)
            tipo, tipo_txt = "Prospecto", _t(r.get("tipo"))
            if tipo_txt:
                tipo = resolver_catalogo(tipo_txt, TIPOS_CLIENTE)
                if tipo is None:
                    problemas.append(_problema("Clientes", fila, "tipo", "Error",
                        f"Tipo no válido. Usa: {', '.join(TIPOS_CLIENTE)}.", tipo_txt))
                    continue
            email = _t(r.get("email"))
            if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                problemas.append(_problema("Clientes", fila, "email", "Aviso", "El email no parece válido; se importa tal cual.", email))
            registro = {"nombre_empresa": empresa, "contacto": _t(r.get("contacto")), "email": email,
                        "telefono": _t(r.get("telefono")), "tipo": tipo}
            origen_txt = _t(r.get("origen_lead"))
            origen = resolver_catalogo(origen_txt, ORIGENES_LEAD) if origen_txt else "Sin especificar"
            if not origen:
                problemas.append(_problema("Clientes", fila, "origen_lead", "Error",
                                           f"Origen inválido. Usa: {', '.join(ORIGENES_LEAD)}.", origen_txt))
                continue
            registro["origen_lead"] = origen
            if clave in nuevos:
                problemas.append(_problema("Clientes", fila, "empresa", "Aviso", "Empresa repetida en el archivo; se ignora esta fila.", empresa))
                plan["clientes"]["existentes"] += 1
                continue
            if clave in cli_db:
                plan["clientes"]["existentes"] += 1
                if actualizar_clientes:
                    actual = cli_db[clave]
                    cambios = {c: registro[c] for c in ("contacto", "email", "telefono") if registro[c] and registro[c] != (actual[c] or "")}
                    if origen_txt and origen != actual["origen_lead"]:
                        cambios["origen_lead"] = origen
                    if tipo_txt and tipo != actual["tipo"]:
                        cambios["tipo"] = tipo
                    if cambios:
                        plan["clientes"]["actualizar"].append({"id": actual["id"], "empresa": actual["nombre_empresa"], **cambios})
                continue
            nuevos[clave] = registro
        plan["clientes"]["nuevos"] = list(nuevos.values())
        nombres.update({k: v["nombre_empresa"] for k, v in nuevos.items()})
    claves_clientes = set(cli_db) | set(nuevos)

    def resolver_empresa(hoja, fila, empresa, obligatoria):
        """Devuelve clave normalizada de la empresa o None (registrando el problema)."""
        if not empresa:
            if obligatoria:
                problemas.append(_problema(hoja, fila, "empresa", "Error", "La empresa es obligatoria."))
            return None
        clave = _norm_texto(empresa)
        if clave in claves_clientes:
            return clave
        sugerencia = sugerir_cercano(empresa, nombres)
        detalle = "La empresa no existe en la app ni en la hoja Clientes."
        detalle += f" ¿Quisiste decir «{sugerencia}»?" if sugerencia else " Agrégala en la hoja Clientes."
        problemas.append(_problema(hoja, fila, "empresa", "Error", detalle, empresa))
        return None

    # ============================ OPORTUNIDADES ===============================
    if "Oportunidades" in validas:
        df = validas["Oportunidades"]
        plan["oportunidades"]["filas"] = len(df)
        if moneda_pendiente(conn):
            problemas.append(_problema("Oportunidades", "—", "monto", "Error",
                "La base aún tiene montos en MXN sin convertir. Resuélvelo en Configuración → Moneda (USD) "
                "y vuelve a subir el archivo; las oportunidades no se importarán."))
        else:
            vistas = {
                (_norm_texto(f["nombre_empresa"]), _norm_texto(f["proyecto"]))
                for f in conn.execute(
                    "SELECT c.nombre_empresa, o.proyecto FROM oportunidades o JOIN clientes c ON c.id = o.cliente_id;"
                )
            }
            for _, r in df.iterrows():
                fila = int(r["_fila"])
                empresa, proyecto = _t(r.get("empresa")), _t(r.get("proyecto"))
                clave = resolver_empresa("Oportunidades", fila, empresa, True)
                ok = clave is not None
                if not proyecto:
                    problemas.append(_problema("Oportunidades", fila, "proyecto", "Error", "El proyecto es obligatorio."))
                    ok = False
                linea_txt = _t(r.get("linea"))
                linea = resolver_catalogo(linea_txt, CATEGORIAS_TI, ALIAS_LINEAS) if linea_txt else None
                if linea is None:
                    problemas.append(_problema("Oportunidades", fila, "linea", "Error",
                        "Categoría obligatoria y de la lista: " + "; ".join(CATEGORIAS_TI), linea_txt))
                    ok = False
                etapa_txt = _t(r.get("etapa"))
                etapa = resolver_catalogo(etapa_txt, ETAPAS) if etapa_txt else None
                if etapa is None:
                    problemas.append(_problema("Oportunidades", fila, "etapa", "Error",
                        "Etapa obligatoria y de la lista: " + ", ".join(ETAPAS), etapa_txt))
                    ok = False
                try:
                    monto = parse_monto(r.get("monto"))
                    if monto <= 0:
                        raise ValueError
                except ValueError:
                    problemas.append(_problema("Oportunidades", fila, "monto", "Error",
                        "Monto en USD obligatorio: número mayor que 0 (ej. 8618.99).", _t(r.get("monto"))))
                    ok = False
                prob = PROBABILIDAD_SUGERIDA.get(etapa, 0) if etapa else 0
                if not _vacio(r.get("probabilidad")):
                    try:
                        prob = parse_probabilidad(r.get("probabilidad"))
                    except ValueError:
                        problemas.append(_problema("Oportunidades", fila, "probabilidad", "Error",
                            "Probabilidad debe ser un número de 0 a 100.", _t(r.get("probabilidad"))))
                        ok = False
                q = None
                if not _vacio(r.get("q")):
                    try:
                        q = parse_q_import(r.get("q"))
                    except ValueError:
                        problemas.append(_problema("Oportunidades", fila, "q", "Error",
                            "Q no válido. Usa por ejemplo «Q4 2026».", _t(r.get("q"))))
                        ok = False
                elif etapa in ETAPAS_ABIERTAS:
                    problemas.append(_problema("Oportunidades", fila, "q", "Aviso",
                        "Sin Q de cierre: no entrará en la proyección por trimestre hasta asignarlo."))
                if not ok:
                    continue
                llave = (clave, _norm_texto(proyecto))
                if llave in vistas:
                    plan["oportunidades"]["duplicadas"] += 1
                    problemas.append(_problema("Oportunidades", fila, "proyecto", "Aviso",
                        "Ya existe una oportunidad con esa empresa y proyecto; se omite.", proyecto))
                    continue
                vistas.add(llave)
                plan["oportunidades"]["nuevas"].append({
                    "clave": clave, "empresa": nombres[clave], "proyecto": proyecto, "linea": linea,
                    "etapa": etapa, "monto": monto, "probabilidad": prob, "q": q,
                })

    # ============================ ACTIVIDADES =================================
    if "Actividades" in validas:
        df = validas["Actividades"]
        plan["actividades"]["filas"] = len(df)
        todas = [f["nombre"] for f in df_acciones(conn).to_dict("records")]
        activas = [f["nombre"] for f in df_acciones(conn, solo_activas=True).to_dict("records")]
        vistas = {
            (f["fecha"], _norm_texto(f["empresa"]), _norm_texto(f["accion"]), _norm_texto(f["notas"]))
            for f in conn.execute(
                """
                SELECT a.fecha, COALESCE(c.nombre_empresa, '') AS empresa, ca.nombre AS accion, a.notas
                  FROM actividades a
                  JOIN catalogo_acciones ca ON ca.id = a.accion_id
                  LEFT JOIN clientes c ON c.id = a.cliente_id;
                """
            )
        }
        for _, r in df.iterrows():
            fila, ok = int(r["_fila"]), True
            try:
                fecha = parse_fecha_import(r.get("fecha"))
            except ValueError:
                problemas.append(_problema("Actividades", fila, "fecha", "Error",
                    "Fecha obligatoria (aaaa-mm-dd o dd/mm/aaaa).", _t(r.get("fecha"))))
                fecha, ok = None, False
            accion_txt = _t(r.get("accion"))
            accion = resolver_catalogo(accion_txt, activas, ALIAS_ACCIONES) if accion_txt else None
            if accion is None:
                inactiva = resolver_catalogo(accion_txt, todas, ALIAS_ACCIONES) if accion_txt else None
                detalle = (f"La acción «{inactiva}» está inactiva en el catálogo." if inactiva
                           else "Acción obligatoria y de la lista del catálogo (Configuración → Catálogo de acciones).")
                problemas.append(_problema("Actividades", fila, "accion", "Error", detalle, accion_txt))
                ok = False
            empresa = _t(r.get("empresa"))
            clave = ""
            if empresa:
                clave = resolver_empresa("Actividades", fila, empresa, False)
                if clave is None:
                    ok = False
            if not ok:
                continue
            notas = _t(r.get("notas"))
            llave = (fecha.isoformat(), clave, _norm_texto(accion), _norm_texto(notas))
            if llave in vistas:
                plan["actividades"]["duplicadas"] += 1
                continue
            vistas.add(llave)
            plan["actividades"]["nuevas"].append({
                "fecha": fecha.isoformat(), "clave": clave or None, "empresa": nombres.get(clave, "") if clave else "",
                "accion": accion, "notas": notas,
            })
    return plan


# ------------------------------ ejecución ------------------------------------


def ejecutar_importacion(conn, plan: dict) -> dict:
    """Respalda la BD y guarda todo el plan en UNA transacción (o nada, si algo falla)."""
    conn.commit()
    respaldo = _config.DATA_DIR / f"crm_respaldo_antes_de_importar_{sello_archivo()}_{uuid.uuid4().hex[:8]}.db"
    destino = sqlite3.connect(str(respaldo))
    try:
        conn.backup(destino)
    finally:
        destino.close()

    cur, ts = conn.cursor(), ahora()
    try:
        for r in plan["clientes"]["nuevos"]:
            cur.execute(
                "INSERT INTO clientes (nombre_empresa, tipo, creado_en, origen_lead) VALUES (?, ?, ?, ?);",
                (r["nombre_empresa"], r["tipo"], ts, r.get("origen_lead", "Sin especificar")), 
            )
            upsert_contacto_principal(cur, int(cur.lastrowid), r["contacto"], r["email"], r["telefono"])
        for cambio in plan["clientes"]["actualizar"]:
            if "origen_lead" in cambio:
                cur.execute("UPDATE clientes SET origen_lead = ? WHERE id = ?", (cambio["origen_lead"], cambio["id"]))
            if "tipo" in cambio:
                cur.execute("UPDATE clientes SET tipo = ? WHERE id = ?;", (cambio["tipo"], cambio["id"]))
            if any(c in cambio for c in ("contacto", "email", "telefono")):
                upsert_contacto_principal(
                    cur, cambio["id"], cambio.get("contacto"), cambio.get("email"), cambio.get("telefono")
                )

        ids = {}
        for f in cur.execute("SELECT id, nombre_empresa FROM clientes ORDER BY id DESC;").fetchall():
            ids[_norm_texto(f["nombre_empresa"])] = f["id"]
        acciones = {_norm_texto(f["nombre"]): f["id"] for f in cur.execute("SELECT id, nombre FROM catalogo_acciones;").fetchall()}

        for o in plan["oportunidades"]["nuevas"]:
            cur.execute(
                """
                INSERT INTO oportunidades (cliente_id, proyecto, categoria_ti, etapa, monto, probabilidad,
                                           trimestre_cierre, contacto_id, creado_en, actualizado_en)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (ids[o["clave"]], o["proyecto"], o["linea"], o["etapa"], o["monto"], o["probabilidad"], o["q"],
                 id_contacto_principal(cur, ids[o["clave"]]), ts, ts),
            )
        for a in plan["actividades"]["nuevas"]:
            cur.execute(
                """
                INSERT INTO actividades (fecha, cliente_id, accion_id, notas, creado_en, actualizado_en, categoria)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (a["fecha"], ids[a["clave"]] if a["clave"] else None, acciones[_norm_texto(a["accion"])],
                 a["notas"], ts, ts, clasificar_actividad(a["notas"], a["accion"])),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {
        "clientes": len(plan["clientes"]["nuevos"]),
        "clientes_actualizados": len(plan["clientes"]["actualizar"]),
        "oportunidades": len(plan["oportunidades"]["nuevas"]),
        "actividades": len(plan["actividades"]["nuevas"]),
        "respaldo": respaldo.name,
    }


# ------------------------------ plantillas -----------------------------------


def plantillas_csv_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for hoja, columnas in COLUMNAS_IMPORT.items():
            z.writestr(f"{hoja.lower()}.csv", csv_bytes(pd.DataFrame(columns=columnas)))
    return buffer.getvalue()


def plantilla_xlsx(conn) -> bytes:
    """Libro de Excel con instrucciones, 3 hojas de captura y listas desplegables vigentes."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    sin_almohadilla = lambda c: c.lstrip("#")
    relleno_enc = PatternFill("solid", fgColor=sin_almohadilla(COLOR_AZUL_MEDIO))
    relleno_ayuda = PatternFill("solid", fgColor="EAF1F7")
    fuente_enc = Font(bold=True, color="FFFFFF")

    acciones = df_acciones(conn, solo_activas=True)["nombre"].tolist()
    empresas = [r[0] for r in conn.execute("SELECT nombre_empresa FROM clientes ORDER BY nombre_empresa COLLATE NOCASE;")]
    listas = {
        "Tipo de cliente": TIPOS_CLIENTE,
        "Origen del lead": ORIGENES_LEAD,
        "Categoría": CATEGORIAS_TI,
        "Etapa": ETAPAS,
        "Acción": acciones,
        "Q de cierre": [q_etiqueta(q) for q in opciones_q()],
        "Empresas ya registradas": empresas,
    }

    wb = Workbook()
    ws_i = wb.active
    ws_i.title = "Instrucciones"
    ws_l = wb.create_sheet("Listas")
    hojas = {nombre: wb.create_sheet(nombre) for nombre in COLUMNAS_IMPORT}
    wb.move_sheet("Listas", offset=len(wb.sheetnames))

    # ---- Listas (fuente de los desplegables) ---------------------------------
    rangos = {}
    for j, (titulo, valores) in enumerate(listas.items(), start=1):
        letra = get_column_letter(j)
        ws_l.cell(row=1, column=j, value=titulo).font = fuente_enc
        ws_l.cell(row=1, column=j).fill = relleno_enc
        for i, v in enumerate(valores, start=2):
            ws_l.cell(row=i, column=j, value=v)
        ws_l.column_dimensions[letra].width = max(18, len(titulo) + 4, *(len(str(v)) + 2 for v in valores or [""]))
        rangos[titulo] = f"=Listas!${letra}$2:${letra}${max(len(valores), 1) + 1}" if valores else None

    def lista_dv(titulo, estilo="stop", mensaje="Elige un valor de la lista."):
        if rangos.get(titulo) is None:
            return None
        dv = DataValidation(type="list", formula1=rangos[titulo], allow_blank=True, showErrorMessage=True,
                            errorStyle=estilo, errorTitle="Valor fuera de la lista", error=mensaje)
        return dv

    # ---- Hojas de captura -----------------------------------------------------
    anchos = {
        "Clientes": [34, 26, 30, 18, 14, 24],
        "Oportunidades": [34, 38, 30, 16, 16, 16, 14],
        "Actividades": [14, 34, 30, 60],
    }
    for nombre, ws in hojas.items():
        for j, enc in enumerate(COLUMNAS_IMPORT[nombre], start=1):
            c = ws.cell(row=1, column=j, value=enc)
            c.font, c.fill = fuente_enc, relleno_enc
            c.alignment = Alignment(vertical="center", wrap_text=True)
            ws.column_dimensions[get_column_letter(j)].width = anchos[nombre][j - 1]
        ws.row_dimensions[1].height = 24
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNAS_IMPORT[nombre]))}1"

    def aplicar(ws, dv, rango):
        if dv is not None:
            ws.add_data_validation(dv)
            dv.add(rango)

    aplicar(hojas["Clientes"], lista_dv("Origen del lead"), "F2:F1000")
    aplicar(hojas["Clientes"], lista_dv("Tipo de cliente", mensaje="Usa Prospecto, Cliente o Aliado."), "E2:E1000")

    ws = hojas["Oportunidades"]
    aplicar(ws, lista_dv("Empresas ya registradas", "warning", "Esa empresa no está registrada en la app; asegúrate de agregarla en la hoja Clientes."), "A2:A1000")
    aplicar(ws, lista_dv("Categoría"), "C2:C1000")
    aplicar(ws, lista_dv("Etapa"), "D2:D1000")
    dv_monto = DataValidation(type="decimal", operator="greaterThan", formula1="0", allow_blank=True,
                              showErrorMessage=True, errorTitle="Monto inválido", error="Escribe un número mayor que 0, sin símbolos (ej. 8618.99).")
    aplicar(ws, dv_monto, "E2:E1000")
    dv_prob = DataValidation(type="whole", operator="between", formula1="0", formula2="100", allow_blank=True,
                             showErrorMessage=True, errorTitle="Probabilidad inválida", error="Escribe un entero de 0 a 100 (ej. 50).")
    aplicar(ws, dv_prob, "F2:F1000")
    aplicar(ws, lista_dv("Q de cierre", "warning", "Usa el formato «Q4 2026»."), "G2:G1000")
    for fila in range(2, 1001):
        ws.cell(row=fila, column=5).number_format = "#,##0.00"

    ws = hojas["Actividades"]
    aplicar(ws, lista_dv("Empresas ya registradas", "warning", "Esa empresa no está registrada en la app; agrégala en la hoja Clientes o déjala vacía."), "B2:B1000")
    aplicar(ws, lista_dv("Acción", mensaje="Elige una acción del catálogo."), "C2:C1000")
    for fila in range(2, 1001):
        ws.cell(row=fila, column=1).number_format = "yyyy-mm-dd"

    # ---- Instrucciones ---------------------------------------------------------
    texto = [
        ("Plantilla de carga masiva — CRM local", "titulo"),
        ("", None),
        ("CÓMO USARLA", "sec"),
        ("1. Llena las hojas que necesites: Clientes, Oportunidades y/o Actividades (puedes dejar alguna vacía).", None),
        ("2. Guarda el archivo como .xlsx y súbelo en la app: menú «Importación de Datos».", None),
        ("3. La app VALIDA primero y te muestra qué se creará, qué ya existe y qué filas tienen error. No guarda nada hasta que confirmes.", None),
        ("4. Corrige en Excel las filas con error y vuelve a subir el mismo archivo: lo que ya se importó se omite, no se duplica.", None),
        ("", None),
        ("REGLAS GENERALES", "sec"),
        ("• Las columnas con * son obligatorias. No cambies ni borres los encabezados (fila 1) y no borres la hoja «Listas».", None),
        ("• Una fila = un registro. Las filas completamente vacías se ignoran.", None),
        ("• Empresa en Oportunidades y Actividades debe coincidir con una empresa de la hoja Clientes o ya registrada en la app (sin importar mayúsculas ni acentos).", None),
        ("• Los desplegables usan el catálogo vigente de la app. Si pegas texto, la app reconoce sinónimos comunes (p. ej. «email», «wsp», «cotización»).", None),
        ("", None),
        ("QUÉ ESCRIBIR EN CADA COLUMNA", "sec"),
        ("Clientes → Empresa* · Contacto · Email · Teléfono · Tipo (Prospecto / Cliente / Aliado; vacío = Prospecto).", None),
        ("Oportunidades → Empresa* · Proyecto* · Categoría* · Etapa* · Monto USD* (número sin símbolos) · Probabilidad % (0–100; vacío = la sugerida por etapa) · Q de cierre (ej. Q4 2026; no fecha exacta).", None),
        ("Actividades → Fecha* (aaaa-mm-dd o dd/mm/aaaa) · Empresa (opcional) · Acción* (del catálogo) · Notas (opcional).", None),
        ("   Tip: el orden Fecha, Empresa, Acción, Notas coincide con tu Excel de actividad diaria (fecha, empresa, canal, descripción), así que puedes copiar y pegar las columnas.", None),
        ("", None),
        ("EJEMPLOS (no se importan; solo ilustran)", "sec"),
        ("Clientes:        Empresa Demo | Ana Pérez | ana@example.com | 5550100 | Prospecto", None),
        (f"Oportunidades:   Empresa Demo | Servicio anual | {CATEGORIAS_TI[0]} | Cotización | 8618.99 | 50 | Q1 2027", None),
        ("Actividades:     2026-11-25 | Empresa Demo | Seguimiento de cotización | Se confirmó recepción de la propuesta", None),
    ]
    ws_i.column_dimensions["A"].width = 150
    for i, (linea, estilo) in enumerate(texto, start=1):
        c = ws_i.cell(row=i, column=1, value=linea)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        if estilo == "titulo":
            c.font = Font(bold=True, size=16, color=sin_almohadilla(COLOR_AZUL_MEDIO))
        elif estilo == "sec":
            c.font, c.fill = fuente_enc, relleno_enc
        elif linea.startswith(("Clientes:", "Oportunidades:", "Actividades:")):
            c.font, c.fill = Font(name="Consolas", size=10), relleno_ayuda

    wb.active = 0
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# ------------------------------ vista ----------------------------------------


def vista_importacion(conn) -> None:
    encabezado("Importación de datos", "Carga masiva de clientes, oportunidades y actividades")
    mostrar_flash()

    resumen = st.session_state.pop("import_resumen", None)
    if resumen:
        st.success(
            f"Importación completada: {resumen['clientes']} cliente(s) nuevo(s), "
            f"{resumen['clientes_actualizados']} actualizado(s), {resumen['oportunidades']} oportunidad(es) y "
            f"{resumen['actividades']} actividad(es). Respaldo previo: {resumen['respaldo']}"
        )

    st.markdown("##### 1 · Descarga la plantilla y trabájala fuera de la app")
    col_x, col_c = st.columns(2)
    with col_x:
        try:
            st.download_button(
                "Descargar plantilla Excel (.xlsx)",
                data=plantilla_xlsx(conn),
                file_name="plantilla_carga_crm.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
            )
            st.caption("Incluye instrucciones y listas desplegables con tu catálogo actual.")
        except ImportError:
            st.info("Para la plantilla Excel instala `openpyxl` (pip install openpyxl). Mientras tanto usa los CSV.")
    with col_c:
        st.download_button(
            "Descargar plantillas CSV (.zip)",
            data=plantillas_csv_zip(),
            file_name="plantillas_carga_crm_csv.zip",
            mime="application/zip",
        )
        st.caption("Una por tabla: clientes.csv, oportunidades.csv y actividades.csv.")

    st.divider()
    st.markdown("##### 2 · Sube el archivo")
    st.session_state.setdefault("import_n", 0)
    archivos = st.file_uploader(
        "Archivo .xlsx (una sola vez) o los CSV que necesites",
        type=["xlsx", "csv"],
        accept_multiple_files=True,
        key=f"import_archivos_{st.session_state['import_n']}",
    )
    actualizar = st.checkbox(
        "Actualizar los datos de contacto de clientes que ya existen (solo con los campos que traiga el archivo)",
        value=False,
    )
    progress=st.progress(25 if not archivos else 50,text="Plantilla   →   Carga   →   Validación   →   Confirmación")
    if not archivos:
        st.caption("Aún no se ha subido ningún archivo.")
        return

    if any(a.size > MAX_IMPORT_FILE_BYTES for a in archivos):
        st.error(f"Cada archivo debe pesar como máximo {MAX_IMPORT_FILE_BYTES // (1024 * 1024)} MB.")
        return
    if sum(a.size for a in archivos) > MAX_IMPORT_TOTAL_BYTES:
        st.error(f"La carga total debe pesar como máximo {MAX_IMPORT_TOTAL_BYTES // (1024 * 1024)} MB.")
        return
    try:
        hojas, avisos = leer_archivos_importacion([(a.name, a.getvalue()) for a in archivos])
    except Exception as error:
        st.error(f"No se pudo leer el archivo: {error}")
        return
    if not hojas:
        st.error("No se encontraron hojas «Clientes», «Oportunidades» o «Actividades» en el archivo.")
        return
    for aviso in avisos:
        st.caption(aviso)

    with st.spinner("Validando filas, contactos y duplicados…"):
        plan = validar_importacion(conn, hojas, actualizar)
    progress.progress(75,text="Validación completada · revisa los resultados antes de guardar")
    problemas = pd.DataFrame(plan["problemas"], columns=["hoja", "fila", "campo", "nivel", "detalle", "valor"])

    st.divider()
    st.markdown("##### 3 · Revisa el resultado de la validación")

    def con_error(hoja):
        p = problemas[(problemas["hoja"] == hoja) & (problemas["nivel"] == "Error")]
        return int(p["fila"].nunique())

    filas_resumen = []
    if "Clientes" in plan["hojas"]:
        c = plan["clientes"]
        filas_resumen.append({"Hoja": "Clientes", "Filas leídas": c["filas"], "Se crearán": len(c["nuevos"]),
                              "Se actualizarán": len(c["actualizar"]), "Ya existían / repetidas": c["existentes"],
                              "Con error": con_error("Clientes")})
    if "Oportunidades" in plan["hojas"]:
        o = plan["oportunidades"]
        filas_resumen.append({"Hoja": "Oportunidades", "Filas leídas": o["filas"], "Se crearán": len(o["nuevas"]),
                              "Se actualizarán": 0, "Ya existían / repetidas": o["duplicadas"],
                              "Con error": con_error("Oportunidades")})
    if "Actividades" in plan["hojas"]:
        a = plan["actividades"]
        filas_resumen.append({"Hoja": "Actividades", "Filas leídas": a["filas"], "Se crearán": len(a["nuevas"]),
                              "Se actualizarán": 0, "Ya existían / repetidas": a["duplicadas"],
                              "Con error": con_error("Actividades")})
    st.dataframe(pd.DataFrame(filas_resumen), hide_index=True, **ANCHO)

    if not problemas.empty:
        errores = problemas[problemas["nivel"] == "Error"]
        avisos_df = problemas[problemas["nivel"] == "Aviso"]
        if not errores.empty:
            st.error(f"{errores['fila'].nunique()} fila(s) con error no se importarán. Corrígelas y vuelve a subir el archivo.")
            sin_reconocer = (
                errores[errores["valor"] != ""].groupby(["hoja", "campo", "valor"]).size().reset_index(name="filas")
                .sort_values("filas", ascending=False)
            )
            if not sin_reconocer.empty:
                with st.expander("Valores no reconocidos (agrupados; útiles para «Buscar y reemplazar» en Excel)"):
                    st.dataframe(sin_reconocer, hide_index=True, **ANCHO)
        if not avisos_df.empty:
            st.warning(f"{len(avisos_df)} aviso(s): se importan, pero conviene revisarlos.")
        with st.expander("Detalle de errores y avisos", expanded=not errores.empty):
            st.dataframe(
                problemas, hide_index=True, **ANCHO,
                column_config={
                    "hoja": st.column_config.TextColumn("Hoja", width="small"),
                    "fila": st.column_config.TextColumn("Fila en Excel", width="small"),
                    "campo": st.column_config.TextColumn("Campo", width="small"),
                    "nivel": st.column_config.TextColumn("Nivel", width="small"),
                    "detalle": st.column_config.TextColumn("Problema", width="large"),
                    "valor": st.column_config.TextColumn("Valor capturado"),
                },
            )
        st.download_button(
            "Descargar reporte de errores y avisos (CSV)",
            data=csv_bytes(problemas),
            file_name=f"crm_reporte_importacion_{sello_archivo()}.csv",
            mime="text/csv",
        )
    else:
        st.success("Validación sin errores ni avisos.")

    with st.expander("Vista previa de lo que se creará"):
        if plan["clientes"]["nuevos"]:
            st.caption("Clientes nuevos")
            st.dataframe(pd.DataFrame(plan["clientes"]["nuevos"]), hide_index=True, **ANCHO)
        if plan["clientes"]["actualizar"]:
            st.caption("Clientes que se actualizarán")
            st.dataframe(pd.DataFrame(plan["clientes"]["actualizar"]), hide_index=True, **ANCHO)
        if plan["oportunidades"]["nuevas"]:
            st.caption("Oportunidades nuevas")
            vista_o = pd.DataFrame(plan["oportunidades"]["nuevas"]).drop(columns=["clave"])
            vista_o["q"] = vista_o["q"].apply(q_etiqueta)
            st.dataframe(vista_o, hide_index=True, **ANCHO)
        if plan["actividades"]["nuevas"]:
            st.caption("Actividades nuevas")
            st.dataframe(pd.DataFrame(plan["actividades"]["nuevas"]).drop(columns=["clave"]), hide_index=True, **ANCHO)

    total = (len(plan["clientes"]["nuevos"]) + len(plan["clientes"]["actualizar"])
             + len(plan["oportunidades"]["nuevas"]) + len(plan["actividades"]["nuevas"]))
    st.divider()
    st.markdown("##### 4 · Confirma la importación")
    st.caption("Antes de guardar se crea un respaldo de la base de datos y todo se guarda en una sola operación: o se importa completo o no se cambia nada.")
    if st.button(f"Importar {total} registro(s) válido(s)", type="primary", disabled=total == 0):
        try:
            with st.spinner("Respaldando y guardando cambios…"):
                resultado = ejecutar_importacion(conn, plan)
        except Exception as error:
            st.error(f"La importación falló y no se modificó nada: {error}")
            return
        st.session_state["import_resumen"] = resultado
        st.session_state["import_n"] += 1
        st.rerun()

__all__ = ['ALIAS_ACCIONES', 'ALIAS_COLUMNAS', 'ALIAS_LINEAS', 'COLUMNAS_IMPORT', 'ETIQUETA_CAMPO', 'MAX_IMPORT_FILE_BYTES', 'MAX_IMPORT_TOTAL_BYTES', 'MAX_XLSX_MEMBERS', 'MAX_XLSX_UNCOMPRESSED_BYTES', 'REQUERIDAS_IMPORT', '_canonizar', '_hoja_de_csv', '_leer_csv_bytes', '_norm_col', '_norm_texto', '_problema', '_t', '_vacio', 'ejecutar_importacion', 'leer_archivos_importacion', 'parse_fecha_import', 'parse_monto', 'parse_probabilidad', 'parse_q_import', 'plantilla_xlsx', 'plantillas_csv_zip', 'resolver_catalogo', 'sugerir_cercano', 'validar_importacion', 'vista_importacion']
