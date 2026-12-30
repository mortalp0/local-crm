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

def _version_streamlit() -> tuple:
    """Devuelve (mayor, menor) de la versión instalada de Streamlit."""
    partes = []
    for fragmento in str(getattr(st, "__version__", "0.0.0")).split(".")[:2]:
        digitos = "".join(c for c in fragmento if c.isdigit())
        partes.append(int(digitos) if digitos else 0)
    while len(partes) < 2:
        partes.append(0)
    return tuple(partes)


# Streamlit >= 1.49 usa **ANCHO; versiones previas usan use_container_width=True.
ANCHO = {"width": "stretch"} if _version_streamlit() >= (1, 49) else {"use_container_width": True}


# =============================================================================
# CONFIGURACIÓN GLOBAL
# =============================================================================

import tomllib

with (Path(__file__).resolve().parents[2] / "marca.toml").open("rb") as archivo:
    marca = tomllib.load(archivo)
APP_NAME = marca["nombre"]
APP_SUBTITLE = marca["subtitulo"]
APP_VERSION = "v3.8.0"

AUTOR_PROYECTO = "Ing. Manuel Eduardo Pabón Rodrigo"
USO_PROYECTO = "CRM personalizable"
HERRAMIENTAS_IA = [
    {
        "herramienta": "Claude (Anthropic)",
        "modelos": "Claude Sonnet",
        "version": "5.5 (dato proporcionado por el autor)",
        "razonamiento": "Medio (dato proporcionado por el autor)",
        "participacion": "Desarrollo asistido mediante metodología vibe coding",
    },
    {
        "herramienta": "OpenAI Codex",
        "modelos": "Basado en GPT-6, según el entorno de desarrollo",
        "version": "Versión/build exacta no expuesta al proyecto",
        "razonamiento": "Parámetro de esfuerzo no registrado en los archivos del CRM",
        "participacion": "Auditoría, normalización, pruebas, interfaz y documentación desde v2.5; metodología vibe coding",
    },
]
CREDITO_DESARROLLO = (
    f"Proyecto de {AUTOR_PROYECTO}"
)

try:
    APP_DIR = Path(__file__).resolve().parent
except NameError:  # pragma: no cover - fallback si se ejecuta en un intérprete interactivo
    APP_DIR = Path(os.getcwd())

DATA_DIR = APP_DIR.parent.parent / "Datos"
DB_PATH = DATA_DIR / "crm.db"


def asegurar_base_local() -> None:
    """Prepara el directorio privado antes de abrir SQLite."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)


# Paleta institucional crm
COLOR_AZUL_OSCURO = "#132a3e"
COLOR_AZUL_MEDIO = "#00588b"
COLOR_AZUL_CLARO = "#8bb4d2"
COLOR_AZUL_ACERO = "#2f7798"
COLOR_TURQUESA = "#0098ad"
COLOR_BLANCO = "#ffffff"

ORIGENES_LEAD = ["Sin especificar", "Redes sociales", "Formulario web", "Visita presencial", "Referido", "Otro"]
TIPOS_CLIENTE = ["Prospecto", "Cliente", "Aliado"]

ETAPAS = [
    "Prospección",
    "Diagnóstico",
    "Cotización",
    "Negociación",
    "Ganada",
    "Perdida",
]

ETAPAS_ABIERTAS = ["Prospección", "Diagnóstico", "Cotización", "Negociación"]
ETAPAS_CERRADAS = ["Ganada", "Perdida"]

# Color de acento por etapa, usado en las tarjetas del tablero Kanban
COLOR_ETAPA = {
    "Prospección": COLOR_AZUL_CLARO,
    "Diagnóstico": COLOR_AZUL_ACERO,
    "Cotización": COLOR_TURQUESA,
    "Negociación": COLOR_AZUL_MEDIO,
    "Ganada": "#1e8e5a",
    "Perdida": "#a4413f",
}

# Probabilidad sugerida por etapa (el usuario puede sobrescribirla)
PROBABILIDAD_SUGERIDA = {
    "Prospección": 10,
    "Diagnóstico": 30,
    "Cotización": 50,
    "Negociación": 75,
    "Ganada": 100,
    "Perdida": 0,
}

CATEGORIAS_TI = marca["categorias"]
if not CATEGORIAS_TI or not all(isinstance(x, str) and x.strip() for x in CATEGORIAS_TI):
    raise ValueError("Define al menos una categoría válida en marca.toml")


# Catálogo estándar de acciones de la bitácora diaria (se siembra una sola vez;
# después se administra desde Configuración → Catálogo de acciones).
ACCIONES_BASE = [
    "Llamada",
    "Correo electrónico",
    "WhatsApp",
    "LinkedIn / mensaje directo",
    "Visita",
    "Reunión",
    "Videollamada",
    "Levantamiento técnico (site survey)",
    "Envío de cotización",
    "Seguimiento",
    "Seguimiento de cotización",
    "Soporte post-venta",
    "Prospección / investigación",
    "Otro",
]

# Equivalencia de los "tipos" de la bitácora anterior (texto libre) con el nuevo catálogo
MAPA_TIPOS_LEGACY = {
    "Llamada telefónica": "Llamada",
    "Correo electrónico": "Correo electrónico",
    "Visita técnica en sitio": "Visita",
    "Levantamiento / Site survey": "Levantamiento técnico (site survey)",
    "Envío de cotización": "Envío de cotización",
    "Reunión / Videollamada": "Reunión",
    "Soporte post-venta": "Soporte post-venta",
    "Otro": "Otro",
}

SIN_CLIENTE = "Sin cliente"
OPCION_SIN_CLIENTE = "— Sin cliente —"

ESTADOS_TAREA = ["Pendiente", "Completada"]
PRIORIDADES_TAREA = ["Alta", "Media", "Baja"]

COLOR_PRIORIDAD = {
    "Alta": "#a4413f",
    "Media": "#c98a12",
    "Baja": COLOR_AZUL_ACERO,
}


# --- Moneda, trimestres y marca ------------------------------------------------
MONEDA = "USD"
SIN_Q = "Sin Q asignado"
TRIMESTRES_HACIA_ADELANTE = 8  # cuántos Q a futuro se ofrecen al capturar una oportunidad

LOGO_TIPOS = ["png", "jpg", "jpeg", "webp", "svg"]
LOGO_MIME = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "svg": "image/svg+xml",
}
LOGO_MAX_BYTES = 2 * 1024 * 1024
CARPETA_ASSETS = APP_DIR / "assets"  # alternativa: colocar aquí logo.png / logo.svg, etc.

MESES_Q = {1: "ene–mar", 2: "abr–jun", 3: "jul–sep", 4: "oct–dic"}

__all__ = ["ORIGENES_LEAD", 'ACCIONES_BASE', 'ANCHO', 'APP_NAME', 'APP_SUBTITLE', 'APP_VERSION', 'AUTOR_PROYECTO', 'CARPETA_ASSETS', 'CATEGORIAS_TI', 'COLOR_AZUL_ACERO', 'COLOR_AZUL_CLARO', 'COLOR_AZUL_MEDIO', 'COLOR_AZUL_OSCURO', 'COLOR_BLANCO', 'COLOR_ETAPA', 'COLOR_PRIORIDAD', 'COLOR_TURQUESA', 'CREDITO_DESARROLLO', 'DATA_DIR', 'DB_PATH', 'ESTADOS_TAREA', 'ETAPAS', 'ETAPAS_ABIERTAS', 'ETAPAS_CERRADAS', 'HERRAMIENTAS_IA', 'LOGO_MAX_BYTES', 'LOGO_MIME', 'LOGO_TIPOS', 'MAPA_TIPOS_LEGACY', 'MESES_Q', 'MONEDA', 'OPCION_SIN_CLIENTE', 'PRIORIDADES_TAREA', 'PROBABILIDAD_SUGERIDA', 'SIN_CLIENTE', 'SIN_Q', 'TIPOS_CLIENTE', 'TRIMESTRES_HACIA_ADELANTE', 'USO_PROYECTO', '_version_streamlit', 'asegurar_base_local']
