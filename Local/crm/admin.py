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

from .config import *
from .core import *
from .ui.common import *
from .ui import studio


@st.dialog("Acción de Bitácora")
def _accion_catalogo(conn, aid, nombre, accion):
    try:
        if accion == "editar":
            with st.form(f"renombrar_{aid}"):
                nuevo = st.text_input("Nombre de la acción", value=nombre)
                st.caption("El nombre también cambiará en el historial.")
                if st.form_submit_button("Guardar", type="primary"):
                    renombrar_accion(conn, aid, nuevo)
                    set_flash("success", "Acción actualizada.")
                    st.rerun()
        else:
            st.text(nombre)
            st.warning("Se eliminará esta acción del catálogo.")
            if st.button("Confirmar eliminación", type="primary", key=f"confirmar_accion_{aid}"):
                eliminar_accion(conn, aid)
                set_flash("success", "Acción eliminada.")
                st.rerun()
    except ValueError as error:
        st.error(str(error))


def vista_configuracion(conn) -> None:
    encabezado("Configuración", "Personalización de marca, moneda y referencia de proyecciones")
    mostrar_flash()

    tab_logo, tab_acciones, tab_moneda, tab_q, tab_data = st.tabs(
        ["Logotipo y marca", "Catálogo de acciones", "Moneda (USD)", "Trimestres (Q)","Preferencias y datos"]
    )

    # ------------------------------ LOGOTIPO ---------------------------------
    with tab_data:studio.settings(conn)
    with tab_logo:
        marca = cargar_marca(conn)
        col_actual, col_cargar = st.columns([2, 3])

        with col_actual:
            st.markdown("##### Logotipo actual")
            if marca["tiene_logo"]:
                st.markdown(
                    html_logo(marca["data_uri"], 220, marca["fondo_blanco"]),
                    unsafe_allow_html=True,
                )
                st.caption(f"Origen: {marca['origen']}")
            else:
                st.caption("Aún no hay logotipo cargado: el menú lateral muestra el nombre configurado en texto.")

        with col_cargar:
            st.markdown("##### Cargar o reemplazar")
            archivo = st.file_uploader(
                "Archivo del logotipo",
                type=LOGO_TIPOS,
                key="uploader_logo",
                help="PNG con fondo transparente o SVG dan el mejor resultado. Máximo 2 MB.",
            )
            fondo_blanco = st.checkbox(
                "Mostrar el logotipo sobre un recuadro blanco",
                value=marca["fondo_blanco"],
                help="Recomendado si el logotipo tiene texto oscuro: el menú lateral es azul oscuro.",
            )
            ancho = st.slider("Ancho en el menú lateral (px)", min_value=80, max_value=240, value=int(marca["ancho"]), step=10)
            en_encabezado = st.checkbox(
                "Mostrar también en el encabezado de cada pantalla", value=marca["en_encabezado"]
            )

            datos_nuevos, mime_nuevo = None, None
            if archivo is not None:
                datos_nuevos = archivo.getvalue()
                extension = archivo.name.rsplit(".", 1)[-1].lower()
                mime_nuevo = LOGO_MIME.get(extension)
                st.caption("Vista previa:")
                if mime_nuevo:
                    if mime_nuevo == "image/svg+xml" and not svg_seguro(datos_nuevos):
                        st.error("El SVG contiene elementos activos o referencias externas y no se puede previsualizar.")
                    else:
                        st.markdown(
                            html_logo(uri_de_imagen(datos_nuevos, mime_nuevo), ancho, fondo_blanco),
                            unsafe_allow_html=True,
                        )

            if st.button("Guardar configuración de marca", type="primary"):
                if datos_nuevos is not None:
                    if mime_nuevo is None:
                        st.error("Formato no compatible. Usa PNG, JPG, WEBP o SVG.")
                        st.stop()
                    if len(datos_nuevos) > LOGO_MAX_BYTES:
                        st.error("El archivo supera 2 MB. Reduce su tamaño e inténtalo de nuevo.")
                        st.stop()
                    if mime_nuevo == "image/svg+xml":
                        if not svg_seguro(datos_nuevos):
                            st.error("El SVG no es válido o contiene contenido activo o referencias externas.")
                            st.stop()
                    else:
                        try:
                            from PIL import Image

                            Image.open(io.BytesIO(datos_nuevos)).verify()
                        except Exception:
                            st.error("No se pudo leer la imagen. Verifica que el archivo no esté dañado.")
                            st.stop()
                    set_config_bin(conn, "logo", datos_nuevos)
                    set_config(conn, "logo_mime", mime_nuevo)
                set_config(conn, "logo_fondo_blanco", "1" if fondo_blanco else "0")
                set_config(conn, "logo_ancho", int(ancho))
                st.session_state.full_logo=True
                set_config(conn, "logo_en_encabezado", "1" if en_encabezado else "0")
                _cargar_marca.clear()
                set_flash("success", "Configuración de marca guardada.")
                st.rerun()

            if marca["origen"] == "base de datos":
                if st.button("Quitar logotipo"):
                    borrar_config(conn, "logo", "logo_mime")
                    _cargar_marca.clear()
                    set_flash("success", "Logotipo eliminado.")
                    st.rerun()

        st.caption(
            "Alternativa: coloca un archivo `logo.png` (o .svg, .jpg, .webp) en la carpeta "
            "`Local/crm/assets`; se usa mientras no haya un logotipo cargado desde esta pantalla."
        )

    # --------------------------- CATÁLOGO DE ACCIONES ------------------------
    with tab_acciones:
        st.markdown("##### Catálogo de acciones de la bitácora")
        st.caption(
            "Lista única y estándar de las acciones que puedes registrar cada día. Una acción con registros "
            "no se elimina: se desactiva (deja de ofrecerse al registrar, pero se conserva en el historial)."
        )
        acciones = df_acciones(conn)
        with st.expander("Agregar acción"):
            with st.form("form_nueva_accion", clear_on_submit=True):
                nombre_nuevo = st.text_input("Nombre de la acción *", placeholder="Ej. Demo de producto")
                agregar = st.form_submit_button("Agregar", type="primary")
            if agregar:
                try:
                    crear_accion(conn, nombre_nuevo)
                    set_flash("success", "Acción agregada al catálogo.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))

        for fila in acciones.itertuples():
            aid = int(fila.id)
            extra = ("pause_circle", "Desactivar") if fila.activa else ("play_circle", "Activar")
            cuerpo, accion = studio.fila_acciones(f"catalogo_{aid}", "acción", extra, fila.usos > 0)
            cuerpo.text(fila.nombre)
            cuerpo.caption(f"{'Activa' if fila.activa else 'Inactiva'} · {fila.usos} registros")
            if accion == "extra":
                cambiar_estado_accion(conn, aid, not bool(fila.activa))
                set_flash("success", "Estado de la acción actualizado.")
                st.rerun()
            elif accion:
                _accion_catalogo(conn, aid, fila.nombre, accion)

    # ------------------------------- MONEDA ----------------------------------
    with tab_moneda:
        st.markdown(f"##### Moneda de la aplicación: **{MONEDA}**")
        st.caption(
            "Todos los montos se capturan, muestran y exportan en dólares estadounidenses (USD). "
            "No hay conversión automática: cada monto se guarda tal cual se captura."
        )

        if moneda_pendiente(conn):
            n_oport = int(pd.read_sql_query("SELECT COUNT(*) AS n FROM oportunidades;", conn)["n"].iloc[0])
            st.warning(
                f"Esta base de datos tiene {n_oport} oportunidad(es) capturada(s) antes del cambio a USD. "
                "Sus montos están en pesos (MXN). Elige cómo resolverlo; mientras tanto, la captura y edición "
                "de montos está bloqueada para no mezclar monedas."
            )
            col_conv, col_ya = st.columns(2)

            with col_conv:
                st.markdown("**Opción A · Convertir de MXN a USD**")
                tipo_cambio = st.number_input(
                    "Tipo de cambio (MXN por 1 USD)",
                    min_value=0.0,
                    value=0.0,
                    step=0.01,
                    format="%.4f",
                    help="Cada monto existente se dividirá entre este valor. Usa el tipo de cambio que corresponda.",
                )
                confirmar = st.checkbox("Entiendo que se modificarán los montos (se crea un respaldo antes)")
                if st.button("Convertir montos a USD", type="primary", disabled=not confirmar):
                    if tipo_cambio <= 0:
                        st.error("Captura un tipo de cambio mayor que cero.")
                    else:
                        respaldo = convertir_montos_a_usd(conn, tipo_cambio)
                        set_flash(
                            "success",
                            f"Montos convertidos a USD con tipo de cambio {tipo_cambio:,.4f}. Respaldo: {respaldo}",
                        )
                        st.rerun()

            with col_ya:
                st.markdown("**Opción B · Mis montos ya están en USD**")
                st.caption("Solo marca la base como lista, sin cambiar ningún monto.")
                if st.button("Los montos ya están en USD"):
                    marcar_montos_como_usd(conn)
                    set_flash("success", "Base de datos confirmada en USD.")
                    st.rerun()
        else:
            st.success("Los montos de la base de datos están en USD.")
            tc = get_config(conn, "conversion_tipo_cambio")
            if tc:
                st.caption(
                    f"Conversión aplicada el {get_config(conn, 'conversion_fecha')} con tipo de cambio "
                    f"{float(tc):,.4f} MXN/USD. Respaldo previo: {get_config(conn, 'conversion_respaldo')}"
                )

    # ----------------------------- TRIMESTRES --------------------------------
    with tab_q:
        st.markdown("##### Proyecciones por trimestre (Q)")
        st.caption(
            "Las proyecciones ya no dependen de una fecha de cierre exacta: cada oportunidad lleva un "
            "trimestre calendario estimado. Al marcar una oportunidad como Ganada, su Q pasa al trimestre actual."
        )
        qa = q_actual()
        filas = [{"Trimestre": q_etiqueta(q), "Meses": MESES_Q[int(q[-1])], "Clave": q} for q in (q_siguiente(qa, i) for i in range(-1, 6))]
        st.dataframe(pd.DataFrame(filas), hide_index=True, **ANCHO)
        st.info(f"Trimestre actual: **{q_etiqueta(qa)}** ({MESES_Q[int(qa[-1])]}).")


# =============================================================================
# APLICACIÓN PRINCIPAL
# =============================================================================


def render_sidebar(conn) -> str:
    """Menú compacto agrupado por tarea, con una sola ruta activa."""
    if "seccion_nav" not in st.session_state:
        st.session_state["seccion_nav"] = "Dashboard / KPIs"
    seccion = st.session_state["seccion_nav"]
    tareas_pend = int(conn.execute("SELECT COUNT(*) FROM tareas WHERE estado = 'Pendiente';").fetchone()[0])
    label_tareas = "Tareas"
    grupos = [
        ("Comercial", [("Dashboard / KPIs", "Inicio"), ("Gestión de Clientes", "Clientes"),
                       ("Pipeline de Ventas", "Pipeline")]),
        ("Seguimiento", [("Bitácora diaria", "Bitácora"), ("Tareas y Recordatorios", label_tareas)]),
        ("Datos y ajustes", [("Importación de Datos", "Importar"), ("Exportación de Datos", "Exportar"),
                            ("Configuración", "Configuración")]),
        ("Proyecto", [("Acerca del proyecto", "Acerca del proyecto")]),
    ]
    icons = iter(("dashboard","groups","view_kanban","history","checklist","upload","download","settings","info"))
    with st.sidebar:
        marca = cargar_marca(conn)
        if not st.session_state.get("full_logo"):
            marca=dict(marca,ancho=min(155,marca["ancho"]))
        st.markdown(html_marca_sidebar(marca),unsafe_allow_html=True)
        studio.sidebar(conn)
        for grupo, opciones in grupos:
            st.markdown(f'<div class="crm-nav-group">{grupo}</div>', unsafe_allow_html=True)
            for destino, etiqueta in opciones:
                if st.button(etiqueta, icon=f":material/{next(icons)}:", key=f"nav_{destino}", type="primary" if seccion == destino else "secondary", **ANCHO):
                    st.session_state.pop("_account",None)
                    st.session_state.pop("_open_tab",None)
                    st.session_state["seccion_nav"] = destino
                    st.rerun()
        st.divider()
        st.caption("Sesión local")
    return seccion


def render_footer() -> None:
    """Pie de página discreto con el nombre y la versión."""
    st.caption("Datos locales")


def vista_acerca_proyecto() -> None:
    """Muestra una nota breve de autoría y tecnologías."""
    encabezado("Acerca del proyecto", "Información del proyecto")
    mostrar_flash()
    with st.container(border=True):
        st.subheader(f"{APP_NAME} · {APP_VERSION}")
        st.write("Gestión de cuentas, oportunidades y seguimiento comercial.")
        st.caption("Base del proyecto · Datos/crm.db")
        st.caption(f"Proyecto de {AUTOR_PROYECTO} · {APP_VERSION}.")
        st.caption("Python · Streamlit · pandas · SQLite.")
        st.caption("Desarrollo asistido por Claude y OpenAI Codex.")

__all__ = ['render_footer', 'render_sidebar', 'vista_acerca_proyecto', 'vista_configuracion']
