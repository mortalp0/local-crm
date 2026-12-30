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

from ..config import *
from ..core import *

def inyectar_estilos() -> None:
    """Estilos ligeros alineados a la paleta institucional de crm."""
    st.markdown(
        f"""
        <style>
            .stApp {{ background-color: #f4f7fa; }}

            section[data-testid="stSidebar"] {{
                background-color: {COLOR_AZUL_OSCURO};
            }}
            section[data-testid="stSidebar"] * {{
                color: {COLOR_BLANCO} !important;
            }}

            .crm-header {{
                background: linear-gradient(90deg, {COLOR_AZUL_OSCURO} 0%, {COLOR_AZUL_MEDIO} 60%, {COLOR_TURQUESA} 100%);
                padding: 1.1rem 1.4rem;
                border-radius: 10px;
                margin-bottom: 1.4rem;
            }}
            .crm-header-flex {{
                display: flex;
                align-items: center;
                justify-content: space-between;
                gap: 1rem;
            }}
            .crm-header-logo {{
                background: {COLOR_BLANCO};
                border-radius: 8px;
                padding: 6px 12px;
                flex-shrink: 0;
            }}
            .crm-header-logo img {{
                height: 42px;
                width: auto;
                max-width: 220px;
                display: block;
            }}
            .crm-header h1 {{
                color: {COLOR_BLANCO};
                font-size: 1.55rem;
                margin: 0;
                letter-spacing: 0.4px;
            }}
            .crm-header p {{
                color: {COLOR_AZUL_CLARO};
                margin: 0.25rem 0 0 0;
                font-size: 0.9rem;
            }}

            div[data-testid="stMetric"] {{
                background-color: {COLOR_BLANCO};
                border: 1px solid #dfe7ee;
                border-left: 5px solid {COLOR_AZUL_MEDIO};
                border-radius: 8px;
                padding: 0.9rem 1rem;
            }}
            div[data-testid="stMetricLabel"] p {{
                color: {COLOR_AZUL_ACERO};
                font-weight: 600;
                font-size: 0.82rem;
            }}
            div[data-testid="stMetricValue"] {{
                color: {COLOR_AZUL_OSCURO};
            }}

            .stButton > button {{
                border-radius: 6px;
                font-weight: 600;
            }}
            section[data-testid="stSidebar"] .stButton > button {{
                text-align: left;
                border: 1px solid rgba(255,255,255,0.14);
                padding: 0.55rem 0.7rem;
            }}
            section[data-testid="stSidebar"] button[data-testid*="primary"] {{
                background: {COLOR_TURQUESA};
                border-color: {COLOR_TURQUESA};
            }}
            section[data-testid="stSidebar"] button[data-testid*="secondary"] {{
                background: transparent;
                color: {COLOR_BLANCO} !important;
            }}
            section[data-testid="stSidebar"] button[data-testid*="secondary"]:hover {{
                background: rgba(255,255,255,0.1);
                border-color: rgba(255,255,255,0.42);
            }}
            .crm-nav-group {{
                color: {COLOR_AZUL_CLARO};
                font-size: 0.68rem;
                font-weight: 700;
                letter-spacing: 0.09em;
                margin: 0.85rem 0 0.35rem;
                text-transform: uppercase;
            }}
            div[data-testid="stMetric"] {{
                box-shadow: 0 1px 3px rgba(19,42,62,0.04);
                min-height: 112px;
            }}
            div[data-testid="stMetricLabel"] p {{
                line-height: 1.3;
            }}
            .crm-page-note {{
                color: #526676;
                font-size: 0.88rem;
                margin-top: -0.45rem;
                margin-bottom: 0.9rem;
            }}
            .stDownloadButton > button {{
                border-radius: 6px;
                font-weight: 600;
            }}
            h2, h3 {{ color: {COLOR_AZUL_OSCURO}; }}

            @media (max-width: 900px) {{
                div[data-testid="stMetric"] {{ padding: 0.65rem 0.75rem; min-height: 96px; }}
                .crm-header {{ padding: 0.85rem 1rem; }}
                .crm-header h1 {{ font-size: 1.3rem; }}
            }}

            /* --------------------------- Kanban ---------------------------- */
            .kanban-col-header {{
                border-radius: 8px 8px 0 0;
                padding: 0.5rem 0.7rem;
                color: {COLOR_BLANCO};
                font-weight: 700;
                font-size: 0.85rem;
                text-align: center;
                line-height: 1.35;
            }}
            .kanban-col-header span {{
                display: block;
                font-weight: 500;
                font-size: 0.74rem;
                opacity: 0.92;
            }}
            .kanban-card-title {{
                font-weight: 700;
                font-size: 0.85rem;
                color: {COLOR_AZUL_OSCURO};
                line-height: 1.3;
                margin-bottom: 0.15rem;
            }}
            .kanban-card-meta {{
                font-size: 0.75rem;
                color: #4a5c6b;
                line-height: 1.5;
            }}
            .kanban-chip {{
                display: inline-block;
                background-color: #e8eff5;
                color: {COLOR_AZUL_MEDIO};
                border-radius: 10px;
                padding: 0.05rem 0.5rem;
                font-size: 0.68rem;
                font-weight: 600;
                margin-top: 0.25rem;
            }}

            /* --------------------------- Alertas --------------------------- */
            .alerta-caja {{
                background-color: {COLOR_BLANCO};
                border: 1px solid #dfe7ee;
                border-radius: 8px;
                padding: 0.65rem 0.85rem;
                margin-bottom: 0.5rem;
            }}
            .alerta-vencida {{ border-left: 5px solid #a4413f; }}
            .alerta-hoy     {{ border-left: 5px solid #c98a12; }}
            .alerta-proxima {{ border-left: 5px solid {COLOR_AZUL_ACERO}; }}
            .alerta-titulo {{
                font-weight: 700;
                font-size: 0.85rem;
                color: {COLOR_AZUL_OSCURO};
            }}
            .alerta-sub {{
                font-size: 0.75rem;
                color: #4a5c6b;
            }}

            .crm-footer {{
                text-align: center;
                color: {COLOR_AZUL_ACERO};
                font-size: 0.78rem;
                padding-bottom: 1.2rem;
                line-height: 1.6;
            }}
            .crm-credito {{
                color: {COLOR_AZUL_ACERO};
                font-size: 0.72rem;
                font-style: italic;
            }}
        {Path(__file__).with_name('theme.css').read_text('utf8')}</style>
        """,
        unsafe_allow_html=True,
    )


    here=Path(__file__).parent
    css=(here/'system.css').read_text('utf8')
    if st.session_state.get('night'):css+=(here/'night.css').read_text('utf8')
    if st.session_state.get('dense'):
        css+="""
        [data-testid=stMain] [data-testid=stVerticalBlock]{gap:.45rem}
        .crm-header{padding:.65rem 1rem}
        div[data-testid=stMetric]{min-height:78px;padding:.58rem .75rem}
        div[data-testid=stMetricValue]{font-size:1.18rem}
        [data-testid=stForm]{padding:.85rem}
        .event,.plot{padding:7px 11px}
        """
    if not st.session_state.get('motion',True):
        css+=".stApp *,.stApp *::before,.stApp *::after{animation:none!important;transition:none!important}"
    st.html("<style>"+css+"</style>")


def encabezado(titulo: str, subtitulo: str) -> None:
    marca = cargar_marca(get_connection())
    logo = ""
    if marca["tiene_logo"] and marca["en_encabezado"]:
        logo = f'<div class="crm-header-logo"><img src="{marca["data_uri"]}" alt="Logotipo"></div>'
    st.markdown(
        '<div class="crm-header crm-header-flex">'
        f"<div><div class=\"crm-eyebrow\">{escapar_html(APP_NAME)}</div><h1>{titulo}</h1><p>{subtitulo}</p></div>{logo}"
        "</div>",
        unsafe_allow_html=True,
    )


def set_flash(tipo: str, mensaje: str) -> None:
    st.session_state["flash"] = {"tipo": tipo, "mensaje": mensaje}


def mostrar_flash() -> None:
    flash = st.session_state.pop("flash", None)
    if not flash:
        return
    tipo = flash.get("tipo", "info")
    mensaje = flash.get("mensaje", "")
    if tipo == "success":
        st.success(mensaje)
    elif tipo == "error":
        st.error(mensaje)
    elif tipo == "warning":
        st.warning(mensaje)
    else:
        st.info(mensaje)


def usd(valor) -> str:
    """Formato monetario estándar de la aplicación: $1,234.56 USD."""
    try:
        return f"${float(valor):,.2f} USD"
    except (TypeError, ValueError):
        return "$0.00 USD"


def usd_corto(valor) -> str:
    """Formato compacto para tarjetas del Kanban."""
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return "$0"
    if abs(numero) >= 1_000_000:
        return f"${numero / 1_000_000:,.2f} M"
    if abs(numero) >= 1_000:
        return f"${numero / 1_000:,.1f} k"
    return f"${numero:,.0f}"


def opciones_clientes(df: pd.DataFrame) -> dict:
    """Mapa 'etiqueta legible' -> id de cliente."""
    opciones = {}
    for _, fila in df.iterrows():
        etiqueta = f"[{int(fila['id'])}] {fila['nombre_empresa']}"
        if str(fila.get("contacto") or "").strip():
            etiqueta += f" — {fila['contacto']}"
        opciones[etiqueta] = int(fila["id"])
    return opciones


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


def csv_bytes(df: pd.DataFrame) -> bytes:
    """Exporta CSV sin dejar que celdas de texto se interpreten como fórmulas."""
    buffer = io.StringIO()
    segura = df.copy()
    prefijos_formula = ("=", "+", "-", "@")
    for columna in segura.columns:
        if pd.api.types.is_object_dtype(segura[columna]) or pd.api.types.is_string_dtype(segura[columna]):
            segura[columna] = segura[columna].map(
                lambda valor: "'" + valor
                if isinstance(valor, str) and valor.lstrip(" \t\r\n").startswith(prefijos_formula)
                else valor
            )
    segura.to_csv(buffer, index=False, encoding="utf-8")
    return buffer.getvalue().encode("utf-8-sig")


def sello_archivo() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S_%f")


def indice_seguro(lista: list, valor, defecto: int = 0) -> int:
    """Devuelve el índice de `valor` en `lista`, o `defecto` si no existe."""
    try:
        return lista.index(valor)
    except (ValueError, AttributeError):
        return defecto


def escapar_html(texto) -> str:
    """Escapa caracteres conflictivos antes de inyectar texto en HTML."""
    if texto is None:
        return ""
    return (
        str(texto)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def filtro_categorias(clave: str, etiqueta: str = "Línea de solución TI") -> list:
    """Widget reutilizable de filtro por categoría comercial."""
    return st.multiselect(etiqueta, placeholder="Todas las líneas", options=CATEGORIAS_TI, default=[], key=clave)

__all__ = ['a_fecha', 'csv_bytes', 'encabezado', 'escapar_html', 'filtro_categorias', 'indice_seguro', 'inyectar_estilos', 'mostrar_flash', 'opciones_clientes', 'sello_archivo', 'set_flash', 'usd', 'usd_corto']

