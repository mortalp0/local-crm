"""Streamlit application composition and page dispatch."""
import io
import streamlit as st
from . import core, config, imports, admin
from .ui import common, views


def main() -> None:
    conn = core.get_connection()
    core.init_db(conn)

    marca = core.cargar_marca(conn)
    icono = "📊"
    if marca["tiene_logo"] and marca["mime"] != "image/svg+xml":
        try:
            from PIL import Image
            icono = Image.open(io.BytesIO(marca["bytes"]))
        except Exception:
            icono = "📊"

    st.set_page_config(
        page_title=f"{config.APP_NAME} {config.APP_VERSION}",
        page_icon=icono,
        layout="wide",
        initial_sidebar_state="auto",
    )
    common.inyectar_estilos()

    destino = st.session_state.pop("_nav_seccion", None)
    if destino:
        st.session_state["seccion_nav"] = destino
    seccion = admin.render_sidebar(conn)

    if core.moneda_pendiente(conn) and seccion != "Configuración":
        st.warning(
            "Los montos existentes aún están en pesos (MXN) y la aplicación ya trabaja en USD. "
            "Ve a **Configuración → Moneda (USD)** para convertirlos o confirmarlos."
        )

    paginas = {
        "Dashboard / KPIs": views.vista_dashboard,
        "Gestión de Clientes": views.vista_clientes,
        "Pipeline de Ventas": views.vista_pipeline,
        "Bitácora diaria": views.vista_bitacora,
        "Tareas y Recordatorios": views.vista_tareas,
        "Exportación de Datos": views.vista_exportacion,
        "Importación de Datos": imports.vista_importacion,
        "Configuración": admin.vista_configuracion,
        "Acerca del proyecto": admin.vista_acerca_proyecto,
    }
    pagina = paginas.get(seccion)
    if pagina:
        pagina(conn) if seccion != "Acerca del proyecto" else pagina()
    admin.render_footer()
