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
from ..core import actividad_de_tarea, completar_tarea
from ..core import CATEGORIAS_ACTIVIDAD, cambiar_categoria_actividad
from .common import *
from . import studio

def vista_dashboard(conn) -> None:
    encabezado("Inicio", f"Resumen comercial · {date.today():%d/%m/%Y}")
    studio.quick()
    mostrar_flash()

    clientes = df_clientes(conn)
    oportunidades = df_oportunidades(conn)
    seguimientos = studio.con_contacto(df_actividades(conn))
    tareas = studio.con_contacto(df_tareas(conn))

    if clientes.empty and oportunidades.empty and seguimientos.empty:
        st.info(
            "Aún no hay información cargada. Comienza en **Gestión de Clientes** para registrar "
            "tu primera cuenta y después crea oportunidades en el **Pipeline de Ventas**."
        )
        return

    # ------------------------- Filtros globales ------------------------------
    with st.expander("Filtros del tablero", expanded=False):
        col_f1, col_f2 = st.columns(2)
        with col_f1:
            categorias_sel = filtro_categorias("filtro_categoria_dashboard")
        with col_f2:
            tipos_sel = st.multiselect(
                "Tipo de cuenta", placeholder="Sin filtro", options=TIPOS_CLIENTE, default=[], key="filtro_tipo_dashboard"
            )

        origenes = st.multiselect("Origen del lead", ORIGENES_LEAD, placeholder="Sin filtro", key="origen_tablero")

    if origenes:
        clientes = clientes[clientes["origen_lead"].isin(origenes)]
        ids = clientes["id"]
        tareas = tareas[tareas["cliente_id"].isin(ids)]
        seguimientos = seguimientos[seguimientos["origen_lead"].isin(origenes)]
    datos = oportunidades.copy()
    if origenes:
        datos = datos[datos["origen_lead"].isin(origenes)]
    if not datos.empty:
        if categorias_sel:
            datos = datos[datos["categoria_ti"].isin(categorias_sel)]
        if tipos_sel:
            datos = datos[datos["tipo_cliente"].isin(tipos_sel)]

    if categorias_sel or tipos_sel or origenes:
        st.caption(
            f"Mostrando {len(datos)} de {len(oportunidades)} oportunidades según los filtros activos."
        )

    abiertas = datos[datos["etapa"].isin(ETAPAS_ABIERTAS)] if not datos.empty else datos
    ganadas = datos[datos["etapa"] == "Ganada"] if not datos.empty else datos
    perdidas = datos[datos["etapa"] == "Perdida"] if not datos.empty else datos

    valor_pipeline = float(abiertas["monto"].sum()) if not abiertas.empty else 0.0
    valor_ponderado = float(abiertas["valor_ponderado"].sum()) if not abiertas.empty else 0.0
    valor_ganado = float(ganadas["monto"].sum()) if not ganadas.empty else 0.0

    prospectos_activos = int((clientes["tipo"] == "Prospecto").sum()) if not clientes.empty else 0
    cuentas_cliente = int((clientes["tipo"] == "Cliente").sum()) if not clientes.empty else 0
    aliados = int((clientes["tipo"] == "Aliado").sum()) if not clientes.empty else 0

    cerradas = len(ganadas) + len(perdidas)
    conversion = (len(ganadas) / cerradas * 100.0) if cerradas > 0 else 0.0
    ticket_promedio = (valor_ganado / len(ganadas)) if len(ganadas) > 0 else 0.0

    pendientes = tareas[tareas["estado"] == "Pendiente"] if not tareas.empty else tareas
    vencidas = pendientes[pendientes["situacion"] == "Vencida"] if not pendientes.empty else pendientes
    para_hoy = pendientes[pendientes["situacion"] == "Para hoy"] if not pendientes.empty else pendientes
    completadas = tareas[tareas["estado"] == "Completada"] if not tareas.empty else tareas

    # -------------------------- Resumen principal ---------------------------
    st.subheader("Resumen comercial")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Pipeline abierto", usd(valor_pipeline), help="Suma de oportunidades en etapas abiertas.")
    c2.metric("Pronóstico ponderado", usd(valor_ponderado), help="Monto × probabilidad de cierre.")
    c3.metric("Monto ganado", usd(valor_ganado))
    c4.metric("Conversión de cierres", f"{conversion:.1f}%", help="Ganadas / (Ganadas + Perdidas).")
    with st.expander("Más indicadores comerciales", expanded=False):
        x1, x2, x3, x4 = st.columns(4)
        x1.metric("Prospectos activos", f"{prospectos_activos}")
        x2.metric("Negocios ganados", f"{len(ganadas)}")
        x3.metric("Ticket promedio ganado", usd(ticket_promedio))
        x4.metric("Cartera total", f"{len(clientes)}", help=f"{cuentas_cliente} clientes · {aliados} aliados")
    urgent = pendientes[pendientes['dias_restantes']<=7]
    if urgent.empty:
        following=pendientes.sort_values('_fecha')
        note='Sin vencimientos en los próximos siete días.'
        if len(following):
            next_one=following.iloc[0]
            note+=f" Próximo compromiso · {next_one['fecha_limite']} · {studio.con_proyecto(next_one)}"
        st.info(note,icon=':material/event_available:')
    else:
        with st.expander(f"Seguimiento · {len(vencidas)} vencidas · {len(para_hoy)} para hoy · {len(urgent)-len(vencidas)-len(para_hoy)} próximas", expanded=True):
            st.subheader("Agenda de seguimiento")
            st.caption(f"{len(vencidas)} vencida(s) · {len(para_hoy)} para hoy · {len(pendientes)} pendiente(s) en total")
            if pendientes.empty:
                st.success("No hay tareas pendientes registradas. Agenda tus siguientes acciones en **Tareas y Recordatorios**.")
            else:
                col_v, col_h, col_p = st.columns(3)

                with col_v:
                    st.markdown(f"**Vencidas ({len(vencidas)})**")
                    if vencidas.empty:
                        st.caption("Sin tareas vencidas. Buen control de agenda.")
                    else:
                        for _, fila in vencidas.sort_values("_fecha").head(6).iterrows():
                            dias = abs(int(fila["dias_restantes"]))
                            st.markdown(
                                f"""
                                <div class="alerta-caja alerta-vencida">
                                    <div class="alerta-titulo">{escapar_html(fila['tarea'])}</div>
                                    <div class="alerta-sub">{escapar_html(studio.con_proyecto(fila))} · Prioridad {escapar_html(fila['prioridad'])}
                                    · venció hace {dias} día(s) ({escapar_html(fila['fecha_limite'])})</div>
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )

                with col_h:
                    st.markdown(f"**Para hoy ({len(para_hoy)})**")
                    if para_hoy.empty:
                        st.caption("Sin vencimientos para el día de hoy.")
                    else:
                        for _, fila in para_hoy.head(6).iterrows():
                            st.markdown(
                                f"""
                                <div class="alerta-caja alerta-hoy">
                                    <div class="alerta-titulo">{escapar_html(fila['tarea'])}</div>
                                    <div class="alerta-sub">{escapar_html(studio.con_proyecto(fila))} · Prioridad {escapar_html(fila['prioridad'])}
                                    · vence hoy</div>
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )

                with col_p:
                    proximas = pendientes[
                        (pendientes["situacion"] == "Próxima") & (pendientes["dias_restantes"] <= 7)
                    ]
                    st.markdown(f"**Próximos 7 días ({len(proximas)})**")
                    if proximas.empty:
                        st.caption("Sin vencimientos en la próxima semana.")
                    else:
                        for _, fila in proximas.sort_values("_fecha").head(6).iterrows():
                            st.markdown(
                                f"""
                                <div class="alerta-caja alerta-proxima">
                                    <div class="alerta-titulo">{escapar_html(fila['tarea'])}</div>
                                    <div class="alerta-sub">{escapar_html(studio.con_proyecto(fila))} · Prioridad {escapar_html(fila['prioridad'])}
                                    · en {int(fila['dias_restantes'])} día(s) ({escapar_html(fila['fecha_limite'])})</div>
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )
    with st.expander("Ritmo de actividad · últimos 30 días"):
        cut=date.today()
        current=seguimientos[seguimientos.fecha.between((cut-timedelta(days=29)).isoformat(),cut.isoformat())]
        prior=seguimientos[seguimientos.fecha.between((cut-timedelta(days=59)).isoformat(),(cut-timedelta(days=30)).isoformat())]
        a,b=st.columns([1,2])
        a.metric("Interacciones",len(current),delta=f"{len(current)-len(prior):+} frente a 30 días previos")
        hist=current.groupby("fecha").size().reindex(pd.date_range(cut-timedelta(days=29),cut).strftime("%Y-%m-%d"),fill_value=0)
        with b:studio.bars(hist.to_frame("Actividades").iloc[::-1],height=175)
    with st.expander("Actividad reciente · últimas seis interacciones"):
        if seguimientos.empty: st.caption("Aún no hay actividad.")
        else: studio.timeline(seguimientos)

    # ------------------------- Gráficos del embudo ---------------------------
    col_izq, col_der = st.columns(2)

    with col_izq:
        st.subheader("Monto por etapa del embudo")
        if datos.empty:
            st.caption("Sin oportunidades que coincidan con los filtros.")
        else:
            resumen = datos.groupby("etapa")["monto"].sum().reindex(ETAPAS).fillna(0.0)
            resumen_df = pd.DataFrame({"Monto (USD)": resumen.values}, index=resumen.index)
            resumen_df.index.name = "Etapa"
            studio.bars(resumen_df, height=320, color=COLOR_AZUL_MEDIO)

    with col_der:
        st.subheader("Número de oportunidades por etapa")
        if datos.empty:
            st.caption("Sin oportunidades que coincidan con los filtros.")
        else:
            conteo = datos.groupby("etapa")["id"].count().reindex(ETAPAS).fillna(0).astype(int)
            conteo_df = pd.DataFrame({"Oportunidades": conteo.values}, index=conteo.index)
            conteo_df.index.name = "Etapa"
            studio.bars(conteo_df, height=320, color=COLOR_TURQUESA)

    st.divider()

    # --------------------- Proyección por trimestre (Q) ----------------------
    st.subheader("Proyección por trimestre (Q)")
    st.caption(
        "Las proyecciones se agrupan por trimestre calendario de cierre estimado (no por fecha exacta). "
        "Pronóstico ponderado = monto × probabilidad de las oportunidades abiertas."
    )
    proy = tabla_proyeccion_q(datos)
    qa = q_actual()
    fila_qa = proy[proy["Q"] == qa].iloc[0]
    proximos_q = {q_siguiente(qa, i) for i in range(4)}
    ponderado_4q = float(proy[proy["Q"].isin(proximos_q)]["Pronóstico ponderado"].sum())

    mq1, mq2, mq3, mq4 = st.columns(4)
    mq1.metric(f"Pipeline {q_etiqueta(qa)}", usd(fila_qa["Pipeline"]), help="Oportunidades abiertas con cierre estimado en el Q actual.")
    mq2.metric(f"Pronóstico {q_etiqueta(qa)}", usd(fila_qa["Pronóstico ponderado"]), help="Monto × probabilidad, Q actual.")
    mq3.metric(f"Ganado en {q_etiqueta(qa)}", usd(fila_qa["Ganado"]))
    mq4.metric("Pronóstico próximos 4 Q", usd(ponderado_4q), help=f"Del {q_etiqueta(qa)} al {q_etiqueta(q_siguiente(qa, 3))}.")

    graf_q = proy.set_index("Orden")[["Pipeline", "Pronóstico ponderado", "Ganado"]].rename(
        columns={
            "Pipeline": "Pipeline (USD)",
            "Pronóstico ponderado": "Pronóstico ponderado (USD)",
            "Ganado": "Ganado (USD)",
        }
    )
    graf_q.index.name = "Trimestre"
    studio.bars(graf_q.rename(index=dict(zip(proy["Orden"],proy["Trimestre"]))),height=345,color=[COLOR_AZUL_CLARO,COLOR_AZUL_MEDIO,"#1e8e5a"])

    st.dataframe(
        proy[["Trimestre", "Oportunidades abiertas", "Pipeline", "Pronóstico ponderado", "Ganado"]],
        hide_index=True,
        **ANCHO,
        column_config={
            "Trimestre": st.column_config.TextColumn("Trimestre"),
            "Oportunidades abiertas": st.column_config.NumberColumn("Oport. abiertas"),
            "Pipeline": st.column_config.NumberColumn("Pipeline (USD)", format="$%.2f"),
            "Pronóstico ponderado": st.column_config.NumberColumn("Pronóstico ponderado (USD)", format="$%.2f"),
            "Ganado": st.column_config.NumberColumn("Ganado (USD)", format="$%.2f"),
        },
    )

    st.divider()

    # ------------------ Distribución por línea de solución TI ----------------
    st.subheader("Distribución de ingresos por línea de solución TI")
    if datos.empty:
        st.caption("Sin oportunidades que coincidan con los filtros.")
    else:
        col_g1, col_g2 = st.columns([3, 2])

        with col_g1:
            por_categoria = (
                datos.groupby("categoria_ti")["monto"].sum().reindex(CATEGORIAS_TI).fillna(0.0)
            )
            categoria_df = pd.DataFrame({"Monto (USD)": por_categoria.values}, index=por_categoria.index)
            categoria_df.index.name = "Categoría"
            studio.bars(categoria_df, height=330, color=COLOR_AZUL_ACERO)

        with col_g2:
            tabla_categoria = (
                datos.groupby("categoria_ti")
                .agg(
                    Oportunidades=("id", "count"),
                    Monto=("monto", "sum"),
                    Ponderado=("valor_ponderado", "sum"),
                )
                .reindex(CATEGORIAS_TI)
                .fillna(0)
                .reset_index()
                .rename(columns={"categoria_ti": "Categoría"})
            )
            total_monto = float(tabla_categoria["Monto"].sum())
            tabla_categoria["% del total"] = (
                tabla_categoria["Monto"] / total_monto * 100.0 if total_monto > 0 else 0.0
            ).round(1)
            st.dataframe(
                tabla_categoria,
                hide_index=True,
                **ANCHO,
                column_config={
                    "Categoría": st.column_config.TextColumn("Categoría", width="medium"),
                    "Oportunidades": st.column_config.NumberColumn("Oport.", width="small"),
                    "Monto": st.column_config.NumberColumn("Monto (USD)", format="$%.2f"),
                    "Ponderado": st.column_config.NumberColumn("Ponderado", format="$%.2f"),
                    "% del total": st.column_config.NumberColumn("% total", format="%.1f%%"),
                },
            )

        st.markdown("###### Monto ganado por categoría")
        if ganadas.empty:
            st.caption("Todavía no hay oportunidades ganadas dentro del filtro actual.")
        else:
            ganado_categoria = (
                ganadas.groupby("categoria_ti")["monto"].sum().reindex(CATEGORIAS_TI).fillna(0.0)
            )
            ganado_df = pd.DataFrame({"Monto ganado (USD)": ganado_categoria.values}, index=ganado_categoria.index)
            ganado_df.index.name = "Categoría"
            studio.bars(ganado_df, height=300, color="#1e8e5a")

    st.divider()

    col_a, col_b = st.columns(2)

    with col_a:
        st.subheader("Top 10 oportunidades abiertas")
        if abiertas.empty:
            st.caption("No hay oportunidades en etapas abiertas.")
        else:
            top = abiertas.sort_values("monto", ascending=False).head(10)[
                ["cliente", "proyecto", "categoria_ti", "etapa", "monto", "probabilidad", "trimestre"]
            ]
            st.dataframe(
                top,
                hide_index=True,
                **ANCHO,
                column_config={
                    "cliente": st.column_config.TextColumn("Cliente"),
                    "proyecto": st.column_config.TextColumn("Proyecto"),
                    "categoria_ti": st.column_config.TextColumn("Categoría"),
                    "etapa": st.column_config.TextColumn("Etapa"),
                    "monto": st.column_config.NumberColumn("Monto", format="$%.2f"),
                    "probabilidad": st.column_config.NumberColumn("Prob. %", format="%d%%"),
                    "trimestre": st.column_config.TextColumn("Q de cierre"),
                },
            )

    with col_b:
        qa = q_actual()
        st.subheader(f"Cierres proyectados — {q_etiqueta(qa)}")
        if abiertas.empty:
            st.caption("No hay oportunidades en etapas abiertas.")
        else:
            del_q = abiertas[abiertas["trimestre_cierre"] == qa].sort_values("monto", ascending=False)
            if del_q.empty:
                st.caption(f"Sin oportunidades abiertas con cierre estimado en {q_etiqueta(qa)}.")
            else:
                st.dataframe(
                    del_q[["cliente", "proyecto", "etapa", "monto", "probabilidad", "valor_ponderado"]],
                    hide_index=True,
                    **ANCHO,
                    column_config={
                        "cliente": st.column_config.TextColumn("Cliente"),
                        "proyecto": st.column_config.TextColumn("Proyecto"),
                        "etapa": st.column_config.TextColumn("Etapa"),
                        "monto": st.column_config.NumberColumn("Monto (USD)", format="$%.2f"),
                        "probabilidad": st.column_config.NumberColumn("Prob. %", format="%d%%"),
                        "valor_ponderado": st.column_config.NumberColumn("Ponderado (USD)", format="$%.2f"),
                    },
                )
            atrasadas = abiertas[
                abiertas["trimestre_cierre"].apply(lambda v: q_valido(v) and v < qa)
            ]
            if not atrasadas.empty:
                st.warning(
                    f"{len(atrasadas)} oportunidad(es) abierta(s) tienen un Q de cierre anterior a "
                    f"{q_etiqueta(qa)}. Reprograma su trimestre en Pipeline → Lista y acciones."
                )

    st.divider()
    st.subheader("Últimas actividades registradas")
    if seguimientos.empty:
        st.caption("Aún no hay registros en la bitácora.")
    else:
        st.dataframe(
            seguimientos.head(8)[["fecha", "cliente", "accion", "notas"]],
            hide_index=True,
            **ANCHO,
            column_config={
                "fecha": st.column_config.TextColumn("Fecha"),
                "cliente": st.column_config.TextColumn("Cliente"),
                "accion": st.column_config.TextColumn("Acción"),
                "notas": st.column_config.TextColumn("Nota", width="large"),
            },
        )


# =============================================================================
# MÓDULO 2 — GESTIÓN DE CLIENTES
# =============================================================================


VISTAS_CLIENTES = ["Directorio", "Ficha del lead", "Nuevo lead"]


def navegar_a_ficha(cliente_id) -> None:
    """Pide abrir la ficha de un lead (se aplica al inicio del siguiente ciclo, antes de crear los widgets)."""
    st.session_state["_nav_clientes"] = ("Ficha del lead", None if cliente_id is None else int(cliente_id))
    st.session_state["_nav_seccion"] = "Gestión de Clientes"


def aviso_cambios(cambios: dict) -> None:
    if hay_cambios(cambios):
        st.caption(f"Cambios sin guardar: {resumen_cambios(cambios)}.")
    else:
        st.caption("Doble clic en una celda para editarla. Los cambios se guardan con el botón de abajo.")


def confirmar_eliminaciones(cambios: dict, etiqueta: str, clave: str) -> bool:
    """Si la edición quita filas, exige confirmación explícita antes de poder guardar."""
    if not cambios["eliminados"]:
        return True
    st.warning(
        f"Quitaste {len(cambios['eliminados'])} {etiqueta}. Se eliminarán de forma definitiva al guardar "
        "(si no era tu intención, recarga la página para deshacer)."
    )
    return st.checkbox("Confirmo la eliminación", key=clave)


def _clientes_directorio(conn, clientes: pd.DataFrame) -> None:
    with st.container(border=True):
        col_busqueda, col_tipo, col_origen = st.columns([3, 2, 2])
        texto = col_busqueda.text_input(
            "Búsqueda por texto", placeholder="Empresa, contacto, correo o teléfono…", key="busqueda_clientes"
        )
        filtro_tipo = col_tipo.multiselect("Tipo", placeholder="Sin filtro", options=TIPOS_CLIENTE, key="filtro_tipo_clientes")

        filtro_origen = col_origen.multiselect("Origen del lead", ORIGENES_LEAD, placeholder="Sin filtro", key="origen_directorio")

    vista = clientes.copy()
    if filtro_origen:
        vista = vista[vista["origen_lead"].isin(filtro_origen)]
    if not vista.empty:
        if filtro_tipo:
            vista = vista[vista["tipo"].isin(filtro_tipo)]
        if texto.strip():
            patron = texto.strip()
            mascara = pd.Series(False, index=vista.index)
            for columna in ("nombre_empresa", "contacto", "email", "telefono"):
                mascara |= vista[columna].fillna("").str.contains(patron, case=False, na=False, regex=False)
            vista = vista[mascara]

    st.caption(f"{len(vista)} de {len(clientes)} leads · Pulsa un nombre para abrir su ficha.")
    if vista.empty:
        st.info("No hay leads que coincidan con el filtro actual.")
        return

    for r in vista.itertuples():
        cid = int(r.id)
        cuerpo, accion = studio.fila_acciones(f"directorio_{cid}", "lead")
        nombre = studio.etiqueta_lead(r.nombre_empresa, r.contacto) or f"Lead #{cid}"
        cuerpo.button(nombre, key=f"abrir_cuenta_{cid}", width="stretch", type="tertiary",
                      help="Abrir ficha", on_click=navegar_a_ficha, args=(cid,))
        cuerpo.caption(f"{r.tipo} · {r.origen_lead} · {r.oportunidades} proyectos · "
                       f"{r.interacciones} actividades · {r.tareas_pendientes} pendientes")
        if r.email or r.telefono:
            cuerpo.caption(" · ".join(filter(None, (r.email, r.telefono))))
        _accion_lead(conn, cid, accion)


def _accion_lead(conn, cid, accion):
    if accion == "editar":
        _editar_lead(conn, cid)
    elif accion == "eliminar":
        _eliminar_lead(conn, cid)


@st.dialog("Editar lead", width="large")
def _editar_lead(conn, cid):
    lead = obtener_cliente(conn, cid)
    with st.form(f"form_lead_{cid}"):
        c1, c2, origen_col, c3 = st.columns([3, 2, 2, 2], vertical_alignment="bottom")
        e_nombre = c1.text_input("Nombre de la empresa *", value=lead["nombre_empresa"] or "")
        e_tipo = c2.selectbox("Tipo de cuenta", options=TIPOS_CLIENTE, index=indice_seguro(TIPOS_CLIENTE, lead["tipo"]))
        e_origen = origen_col.selectbox("Origen del lead", ORIGENES_LEAD, index=ORIGENES_LEAD.index(lead["origen_lead"]))
        guardar_lead = c3.form_submit_button("Guardar datos", type="primary", **ANCHO)
    if guardar_lead:
        if not e_nombre.strip():
            st.error("El nombre de la empresa es obligatorio.")
        elif buscar_lead_por_nombre(conn, e_nombre, excluir_id=cid):
            st.error("Ya existe otro lead con ese nombre.")
        else:
            actualizar_datos_lead(conn, cid, e_nombre, e_tipo, e_origen)
            set_flash("success", "Datos del lead actualizados.")
            st.rerun()


@st.dialog("Eliminar lead")
def _eliminar_lead(conn, cid):
    lead = obtener_cliente(conn, cid)
    st.text(lead["nombre_empresa"])
    st.warning(
        "Se borrarán también sus contactos, proyectos y tareas; sus actividades de la bitácora se conservan "
        "como «Sin cliente». Esta acción no se puede deshacer."
    )
    confirmar = st.checkbox("Entiendo y quiero eliminar este lead", key=f"conf_baja_lead_{cid}")
    if st.button("Eliminar lead definitivamente", key=f"btn_baja_lead_{cid}", disabled=not confirmar):
        eliminar_cliente(conn, cid)
    
        set_flash("success", f"Lead «{lead['nombre_empresa']}» eliminado.")
        st.rerun()


def _gestionar_contactos_lead(conn, cliente_id: int) -> None:
    cid = int(cliente_id)
    original = df_editor_contactos(conn, cid)
    modo_key = f"modo_contactos_{cid}"
    modo = st.session_state.get(modo_key, "ver")
    if st.button("Agregar contacto", icon=":material/add:", key=f"btn_contacto_add_{cid}"):
        st.session_state[modo_key] = "agregar"
        st.rerun()
    if original.empty:
        st.caption("Sin contactos para esta cuenta.")
    for r in original.itertuples():
        cuerpo, accion = studio.fila_acciones(f"contacto_{int(r.id)}", "contacto")
        cuerpo.text((r.nombre or "Sin nombre") + (" · Principal" if r.principal else ""))
        cuerpo.caption(" · ".join(filter(None, [r.puesto, r.email, r.telefono])))
        if accion:
            _dialogo_contacto(conn, cid, original, accion, int(r.id))
    if modo == "agregar":
        _form_contacto(conn, cid, original, modo)


@st.dialog("Contacto")
def _dialogo_contacto(conn, cid, original, modo, seleccion):
    fila = original[original.id == seleccion].iloc[0]
    st.text(f"#{seleccion} · {fila.nombre or fila.email or fila.telefono}")
    _form_contacto(conn, cid, original, modo, seleccion)


def _form_contacto(conn, cid, original, modo, seleccion=None):
    modo_key = f"modo_contactos_{cid}"
    if modo == "agregar":
        with st.form(f"form_contacto_add_{cid}"):
            nombre = st.text_input("Nombre *", key=f"new_cont_nombre_{cid}")
            puesto = st.text_input("Puesto", key=f"new_cont_puesto_{cid}")
            email = st.text_input("Correo", key=f"new_cont_email_{cid}")
            telefono = st.text_input("Teléfono", key=f"new_cont_tel_{cid}")
            principal = st.checkbox("Marcar como contacto principal", value=original.empty, key=f"new_cont_principal_{cid}")
            guardar = st.form_submit_button("Guardar nuevo contacto", type="primary")
            cancelar = st.form_submit_button("Cancelar")
        if cancelar:
            st.session_state[modo_key] = "ver"
            st.rerun()
        if guardar:
            editado = original.copy()
            if principal and not editado.empty:
                editado["principal"] = False
            nuevo = pd.DataFrame([{
                "id": None, "nombre": nombre, "puesto": puesto, "email": email,
                "telefono": telefono, "principal": principal,
            }], columns=editado.columns)
            editado = pd.concat([editado, nuevo], ignore_index=True)
            errores = validar_contactos_editados(editado)
            if errores:
                for error in errores:
                    st.error(error)
            else:
                guardar_contactos_lead(conn, cid, original, editado)
                st.session_state[modo_key] = "ver"
                set_flash("success", "Contacto agregado.")
                st.rerun()

    elif modo == "editar" and seleccion is not None:
        fila = original[original["id"] == seleccion].iloc[0]
        with st.form(f"form_contacto_edit_{cid}_{seleccion}"):
            nombre = st.text_input("Nombre *", value=fila["nombre"] or "")
            puesto = st.text_input("Puesto", value=fila["puesto"] or "")
            email = st.text_input("Correo", value=fila["email"] or "")
            telefono = st.text_input("Teléfono", value=fila["telefono"] or "")
            principal = st.checkbox("Contacto principal", value=bool(fila["principal"]), key=f"edit_cont_principal_{cid}_{seleccion}")
            guardar = st.form_submit_button("Guardar cambios", type="primary")
            cancelar = st.form_submit_button("Cancelar")
        if cancelar:
            st.session_state[modo_key] = "ver"
            st.rerun()
        if guardar:
            editado = original.copy()
            idx = editado.index[editado["id"] == seleccion][0]
            editado.loc[idx, ["nombre", "puesto", "email", "telefono"]] = [nombre, puesto, email, telefono]
            if principal:
                editado["principal"] = False
            editado.loc[idx, "principal"] = principal
            errores = validar_contactos_editados(editado)
            if errores:
                for error in errores:
                    st.error(error)
            else:
                guardar_contactos_lead(conn, cid, original, editado)
                st.session_state[modo_key] = "ver"
                set_flash("success", f"Contacto ID {seleccion} actualizado.")
                st.rerun()

    elif modo == "eliminar" and seleccion is not None:
        st.warning("Se eliminará el contacto. Las oportunidades, tareas y actividades se conservarán y mostrarán el contacto principal si lo hay.")
        confirmar = st.checkbox("Confirmo eliminar este contacto", key=f"confirm_del_contacto_{cid}_{seleccion}")
        bdel, bcancel = st.columns(2)
        if bdel.button("Eliminar contacto", type="primary", disabled=not confirmar, key=f"confirm_btn_del_contacto_{cid}_{seleccion}"):
            editado = original[original["id"] != seleccion].copy()
            guardar_contactos_lead(conn, cid, original, editado)
            st.session_state[modo_key] = "ver"
            set_flash("success", f"Contacto ID {seleccion} eliminado.")
            st.rerun()
        if bcancel.button("Cancelar", key=f"cancel_del_contacto_{cid}_{seleccion}"):
            st.session_state[modo_key] = "ver"
            st.rerun()


def _gestionar_oportunidades_cliente(conn, cliente_id: int, oportunidades: pd.DataFrame) -> None:
    """CRUD de oportunidades dentro de la ficha de la cuenta seleccionada."""
    cid = int(cliente_id)
    modo_key = f"modo_oportunidades_{cid}"
    modo = st.session_state.get(modo_key, "ver")
    mapa_contactos, id_por_contacto = mapa_contactos_lead(conn, cid)
    lista_contactos = [ETIQUETA_SIN_CONTACTO, *mapa_contactos]
    ids_contacto = {etiqueta: mapa_contactos.get(etiqueta) for etiqueta in lista_contactos}
    trimestres_actuales = oportunidades["trimestre_cierre"].dropna().tolist() if not oportunidades.empty else []
    opciones_q = opciones_q_etiquetas(trimestres_actuales)

    if st.button("Agregar oportunidad", icon=":material/add:", key=f"btn_oport_add_{cid}"):
        st.session_state[modo_key] = "agregar"
        st.rerun()
    if oportunidades.empty:
        st.caption("Sin oportunidades para esta cuenta.")
    else:
        _filas_proyectos(conn, oportunidades, "ficha_proyecto")

    if modo == "agregar":
        with st.form(f"form_oport_add_{cid}"):
            proyecto = st.text_input("Nombre del proyecto *", key=f"new_oport_proyecto_{cid}")
            c1, c2 = st.columns(2)
            categoria = c1.selectbox("Línea de solución TI", CATEGORIAS_TI, index=1, key=f"new_oport_cat_{cid}")
            etapa = c2.selectbox("Etapa", ETAPAS, index=0, key=f"new_oport_etapa_{cid}")
            c3, c4, c5 = st.columns(3)
            monto = c3.number_input("Monto USD *", min_value=0.0, step=100.0, value=0.0, format="%.2f", key=f"new_oport_monto_{cid}")
            probabilidad = c4.slider("Probabilidad (%)", min_value=0, max_value=100, value=PROBABILIDAD_SUGERIDA[ETAPAS[0]], step=5, key=f"new_oport_prob_{cid}")
            q = c5.selectbox("Trimestre de cierre", opciones_q, index=indice_seguro(opciones_q, q_etiqueta(q_actual())), key=f"new_oport_q_{cid}")
            contacto = st.selectbox("Contacto relacionado (opcional)", lista_contactos, index=indice_seguro(lista_contactos, id_por_contacto.get(id_contacto_principal(conn.cursor(), cid), ETIQUETA_SIN_CONTACTO)), key=f"new_oport_contacto_{cid}")
            guardar = st.form_submit_button("Guardar nueva oportunidad", type="primary")
            cancelar = st.form_submit_button("Cancelar")
        if cancelar:
            st.session_state[modo_key] = "ver"
            st.rerun()
        if guardar:
            if moneda_pendiente(conn):
                st.error("Confirma la moneda USD en Configuración antes de registrar montos.")
            elif not proyecto.strip():
                st.error("El nombre del proyecto es obligatorio.")
            elif monto <= 0:
                st.error("El monto debe ser mayor que cero.")
            else:
                q_final = q_actual() if etapa == "Ganada" else q_desde_etiqueta(q)
                crear_oportunidad(conn, cid, proyecto, categoria, etapa, monto, probabilidad, q_final,
                                  contacto_id=ids_contacto[contacto])
                st.session_state[modo_key] = "ver"
                set_flash("success", f"Oportunidad agregada a la cuenta {cid}.")
                st.rerun()

@st.dialog("Eliminar oportunidad")
def _baja_proyecto(conn, oid, nombre):
    st.text(f"#{oid} · {nombre}")
    st.warning("Se eliminará la oportunidad. Se conservarán sus tareas y actividades sin este vínculo.")
    if st.button("Confirmar eliminación", type="primary", key=f"baja_proyecto_{oid}"):
        eliminar_oportunidad(conn, oid)
        set_flash("success", "Oportunidad eliminada.")
        st.rerun()


def _filas_proyectos(conn, datos, vista):
    for r in studio.pagina(datos, "pag_" + vista).itertuples():
        oid = int(r.id)
        cuerpo, accion = studio.fila_acciones(f"{vista}_{oid}", "oportunidad")
        cuerpo.text(f"{r.proyecto} · {usd(float(r.monto))}")
        cuenta = studio.etiqueta_lead(r.cliente, r.contacto)
        cuerpo.caption(f"{cuenta} · {r.etapa} · {r.probabilidad}% · {r.trimestre} · {r.categoria_ti}")
        if accion == "editar":
            abrir_editor_oportunidad(conn, oid)
        elif accion == "eliminar":
            _baja_proyecto(conn, oid, f"{r.proyecto} · {cuenta}")


def _clientes_ficha(conn, clientes: pd.DataFrame) -> None:
    if clientes.empty:
        st.info("No hay leads registrados todavía. Crea el primero en «Nuevo lead».")
        return
    etiquetas = {int(r["id"]): studio.etiqueta_lead(r["nombre_empresa"], r["contacto"])
                 for r in clientes.to_dict("records")}
    if st.session_state.get("ficha_lead_id") not in etiquetas:
        st.session_state.pop("ficha_lead_id", None)
    cid = st.selectbox(
        "Lead", options=list(etiquetas), format_func=lambda i: etiquetas[i], key="ficha_lead_id",
        help="Escribe para buscar por nombre de empresa o contacto.",
    )
    lead = obtener_cliente(conn, cid)
    fila_cliente = clientes[clientes["id"] == cid].iloc[0]
    oportunidades = df_oportunidades(conn)
    mias = oportunidades[oportunidades["cliente_id"] == cid] if not oportunidades.empty else oportunidades
    abiertas = mias[mias["etapa"].isin(ETAPAS_ABIERTAS)] if not mias.empty else mias
    ganadas = mias[mias["etapa"] == "Ganada"] if not mias.empty else mias

    titulo, accion = studio.fila_acciones(f"lead_{cid}", "lead")
    titulo.subheader(str(fila_cliente["nombre_empresa"]))
    _accion_lead(conn, cid, accion)
    studio.contact(fila_cliente)
    studio.quick(cid)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Proyectos", f"{len(mias)}", help=f"{len(abiertas)} abierto(s)")
    m2.metric("Pipeline abierto", usd(float(abiertas["monto"].sum()) if not abiertas.empty else 0.0))
    m3.metric("Ponderado", usd(float(abiertas["valor_ponderado"].sum()) if not abiertas.empty else 0.0))
    m4.metric("Ganado", usd(float(ganadas["monto"].sum()) if not ganadas.empty else 0.0))

    if _t(fila_cliente["contacto"]):
        st.caption(f"Contacto principal: {fila_cliente['contacto']}")
    else:
        st.caption("Sin contacto registrado. Puedes agregarlo si obtienes esos datos.")

    tab_resumen, tab_contactos, tab_proyectos, tab_actividad, tab_agenda = st.tabs(
        ["Resumen", "Contactos", "Proyectos", "Actividad", "Tareas"])
    with tab_agenda:
        tasks=df_tareas(conn)
        account_tasks=tasks[tasks.cliente_id==cid].sort_values("_fecha")
        if account_tasks.empty:st.caption("Sin tareas para esta cuenta.")
        else:
            _filas_tareas(conn, studio.con_contacto(account_tasks), _cuentas_con_principal(clientes), "ficha_tareas")
    with tab_resumen:
        st.caption(f"{lead['tipo']} · {lead['origen_lead']} · Alta {str(fila_cliente['creado_en'])[:10]}")
        if not abiertas.empty:
            st.caption("Oportunidades abiertas")
            _filas_proyectos(conn, abiertas, "abiertas")
    with tab_contactos:
        st.markdown("##### Contactos de esta cuenta")
        _gestionar_contactos_lead(conn, cid)

    with tab_proyectos:
        st.markdown("##### Oportunidades de esta cuenta")
        _gestionar_oportunidades_cliente(conn, cid, mias)

    with tab_actividad:
        actividades = studio.con_contacto(df_actividades(conn))
        propias = actividades[actividades.cliente_id == cid]
        if propias.empty:
            st.caption("Sin actividades registradas.")
        else:
            cuentas = {OPCION_SIN_CLIENTE: None, _LEAD_ANONIMO: None, **_cuentas_con_principal(clientes)}
            _filas_actividad(conn, propias, cuentas, "ficha_act")


def _clientes_nuevo(conn) -> None:
    with st.form("form_nuevo_cliente", clear_on_submit=True):
        st.markdown("##### Datos del lead y su contacto principal")
        col1, col2 = st.columns(2)
        nombre_empresa = col1.text_input("Nombre de la empresa *", placeholder="Grupo Hotelero del Sureste S.A. de C.V.")
        contacto = col2.text_input("Nombre del contacto", placeholder="Ing. Ricardo Montoya")
        col3, col4, col5 = st.columns(3)
        email = col3.text_input("Correo electrónico", placeholder="contacto@example.com")
        telefono = col4.text_input("Teléfono", placeholder="961 000 0000")
        tipo = col5.selectbox("Tipo de cuenta", options=TIPOS_CLIENTE, index=0)
        origen = st.selectbox("Origen del lead", ORIGENES_LEAD, help="¿Cómo llegó por primera vez? Usa Redes sociales para campañas publicitarias.")
        enviado = st.form_submit_button("Guardar lead", type="primary")
    st.caption("Después de guardar se abre su ficha para que agregues más contactos y sus proyectos.")

    if enviado:
        existente = buscar_lead_por_nombre(conn, nombre_empresa)
        if not nombre_empresa.strip():
            st.error("El nombre de la empresa es obligatorio.")
        elif email.strip() and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip()):
            st.error("El correo electrónico no tiene un formato válido.")
        elif existente is not None:
            st.error(f"Ya existe el lead «{existente['nombre_empresa']}». Ábrelo y agrega el nuevo proyecto en su ficha.")
            st.session_state["_lead_duplicado"] = int(existente["id"])
        else:
            nuevo_id = crear_cliente(conn, nombre_empresa, contacto, email, telefono, tipo, origen)
            set_flash("success", f"Lead «{nombre_empresa.strip()}» registrado con ID {nuevo_id}.")
            navegar_a_ficha(nuevo_id)
            st.rerun()
    duplicado = st.session_state.get("_lead_duplicado")
    if duplicado is not None and st.button("Abrir la ficha del lead existente"):
        st.session_state.pop("_lead_duplicado", None)
        navegar_a_ficha(duplicado)
        st.rerun()


def vista_clientes(conn) -> None:
    encabezado("Clientes", "Directorio de cuentas y fichas de seguimiento comercial")
    mostrar_flash()

    # Conservar los filtros del directorio mientras se consulta una ficha.
    for clave in ("busqueda_clientes", "filtro_tipo_clientes", "origen_directorio"):
        if clave in st.session_state:
            st.session_state[clave] = st.session_state[clave]
    destino = st.session_state.pop("_nav_clientes", None)
    if destino:
        st.session_state["clientes_vista"] = destino[0]
        if destino[1] is not None:
            st.session_state["ficha_lead_id"] = destino[1]

    clientes = df_clientes(conn)
    st.session_state.setdefault("clientes_vista", "Directorio")
    vista = st.segmented_control("Vista", VISTAS_CLIENTES, key="clientes_vista", label_visibility="collapsed") or "Directorio"
    if vista == "Directorio":
        _clientes_directorio(conn, clientes)
    elif vista == "Ficha del lead":
        _clientes_ficha(conn, clientes)
    else:
        _clientes_nuevo(conn)


# =============================================================================
# MÓDULO 3 — PIPELINE DE VENTAS (KANBAN)
# =============================================================================


def _al_cambiar_etapa_dialogo(prefijo: str) -> None:
    """Al elegir otra etapa en la ventana de edición se propone la probabilidad sugerida."""
    etapa = st.session_state.get(prefijo + "etapa")
    if etapa in PROBABILIDAD_SUGERIDA:
        st.session_state[prefijo + "prob"] = PROBABILIDAD_SUGERIDA[etapa]


def limpiar_estado_dialogo() -> None:
    for clave in [k for k in st.session_state if str(k).startswith("dlg_")]:
        del st.session_state[clave]


def contenido_editar_oportunidad(conn, oportunidad_id: int) -> None:
    """Formulario completo de una oportunidad (se muestra en ventana emergente)."""
    registro = obtener_oportunidad(conn, oportunidad_id)
    if registro is None:
        st.warning("Esta oportunidad ya no existe.")
        return
    oid, pref = int(oportunidad_id), f"dlg_{int(oportunidad_id)}_"
    clientes = df_clientes(conn)
    mapa = opciones_clientes(clientes)  # etiqueta -> id
    ids = list(mapa.values())
    etiqueta_de = {v: k for k, v in mapa.items()}

    cid = st.selectbox(
        "Lead / cliente", options=ids, index=indice_seguro(ids, int(registro["cliente_id"])),
        format_func=lambda i: etiqueta_de[i], key=pref + "lead",
    )
    proyecto = st.text_input("Nombre del proyecto *", value=registro["proyecto"] or "", key=pref + "proy")
    c1, c2 = st.columns([3, 2])
    categoria = c1.selectbox(
        "Línea de solución TI", options=CATEGORIAS_TI, key=pref + "cat",
        index=indice_seguro(CATEGORIAS_TI, registro["categoria_ti"], 1),
    )
    etapa = c2.selectbox(
        "Etapa", options=ETAPAS, key=pref + "etapa", index=indice_seguro(ETAPAS, registro["etapa"]),
        on_change=_al_cambiar_etapa_dialogo, args=(pref,),
    )
    c3, c4, c5 = st.columns(3)
    monto = c3.number_input(
        "Monto (USD)", min_value=0.0, step=100.0, value=float(registro["monto"] or 0.0), format="%.2f", key=pref + "monto"
    )
    st.session_state.setdefault(pref + "prob", int(registro["probabilidad"] or 0))  # sin value=: lo modifica el callback
    probabilidad = c4.slider("Probabilidad (%)", min_value=0, max_value=100, step=5, key=pref + "prob")
    opciones = opciones_q_etiquetas([registro["trimestre_cierre"]])
    q_etq = c5.selectbox(
        "Q de cierre", options=opciones, key=pref + "q",
        index=indice_seguro(opciones, q_etiqueta(registro["trimestre_cierre"])),
    )
    por_etiqueta, por_id = mapa_contactos_lead(conn, cid)
    lista_contactos = [ETIQUETA_SIN_CONTACTO, *por_etiqueta]
    actual = por_id.get(registro["contacto_id"], ETIQUETA_SIN_CONTACTO) if int(registro["cliente_id"]) == cid else ETIQUETA_SIN_CONTACTO
    contacto = st.selectbox(
        "Contacto del proyecto", options=lista_contactos, index=indice_seguro(lista_contactos, actual),
        key=f"{pref}cont_{cid}", help="Personas de este lead; se administran en su ficha.",
    )
    if etapa == "Ganada" and registro["etapa"] != "Ganada":
        st.caption("Al guardar como Ganada, su Q de cierre pasa al trimestre actual.")

    b1, b2 = st.columns(2)
    if b1.button("Guardar cambios", type="primary", key=pref + "guardar", **ANCHO):
        if moneda_pendiente(conn):
            st.error("Antes de editar montos, confirma la moneda en **Configuración → Moneda (USD)**.")
        elif not proyecto.strip():
            st.error("El nombre del proyecto es obligatorio.")
        elif monto <= 0:
            st.error("El monto debe ser mayor que cero.")
        else:
            q_final = q_desde_etiqueta(q_etq)
            if etapa == "Ganada" and registro["etapa"] != "Ganada":
                q_final = q_actual()
            actualizar_oportunidad(
                conn, oid, cid, proyecto, categoria, etapa, monto, probabilidad, q_final,
                contacto_id=por_etiqueta.get(contacto),
            )
            set_flash("success", f"Oportunidad «{proyecto.strip()}» actualizada.")
            st.rerun()
    if b2.button("Ver ficha del lead", key=pref + "ficha", **ANCHO):
        navegar_a_ficha(int(registro["cliente_id"]))
        st.rerun()

    with st.expander("Eliminar esta oportunidad"):
        confirmar = st.checkbox("Confirmo que quiero eliminarla definitivamente", key=pref + "conf_del")
        if st.button("Eliminar oportunidad", key=pref + "del", disabled=not confirmar):
            eliminar_oportunidad(conn, oid)
            set_flash("success", f"Oportunidad ID {oid} eliminada.")
            st.rerun()


if hasattr(st, "dialog"):
    dialogo_editar_oportunidad = st.dialog("Editar oportunidad", width="large")(contenido_editar_oportunidad)
elif hasattr(st, "experimental_dialog"):
    dialogo_editar_oportunidad = st.experimental_dialog("Editar oportunidad")(contenido_editar_oportunidad)
else:  # Streamlit antiguo: se muestra como panel en la parte superior del Pipeline
    dialogo_editar_oportunidad = None


def abrir_editor_oportunidad(conn, oportunidad_id: int) -> None:
    limpiar_estado_dialogo()
    if dialogo_editar_oportunidad is not None:
        dialogo_editar_oportunidad(conn, int(oportunidad_id))
    else:
        st.session_state["_editar_oportunidad"] = int(oportunidad_id)
        st.rerun()


def tarjeta_kanban(conn, fila, indice_etapa: int) -> None:
    """Renderiza una tarjeta interactiva del tablero Kanban."""
    oportunidad_id = int(fila["id"])
    etapa_actual = fila["etapa"]
    q_texto = fila["trimestre"] if q_valido(fila["trimestre_cierre"]) else "sin Q"

    with st.container(border=True):
        st.markdown(
            f"""
            <div class="kanban-card-title">{escapar_html(fila['proyecto'])}</div>
            <div class="kanban-card-meta">
                {escapar_html(studio.etiqueta_lead(fila['cliente'], fila['contacto']))}<br>
                <b>{usd_corto(fila['monto'])}</b> · {int(fila['probabilidad'])}% ·
                cierre {escapar_html(q_texto)}
            </div>
            <div class="kanban-chip">{escapar_html(fila['categoria_ti'])}</div>
            """,
            unsafe_allow_html=True,
        )

        col_atras, col_adelante = st.columns(2)

        etapa_previa = ETAPAS[indice_etapa - 1] if indice_etapa > 0 else None
        etapa_siguiente = ETAPAS[indice_etapa + 1] if indice_etapa < len(ETAPAS) - 1 else None

        if col_atras.button(
            "◀",
            key=f"kb_atras_{oportunidad_id}",
            disabled=etapa_previa is None,
            help=f"Regresar a «{etapa_previa}»" if etapa_previa else "Primera etapa del embudo",
            **ANCHO,
        ):
            studio.confirm_stage(conn,oportunidad_id,etapa_actual,etapa_previa,fila["proyecto"])

        if col_adelante.button(
            "▶",
            key=f"kb_adelante_{oportunidad_id}",
            disabled=etapa_siguiente is None,
            help=f"Avanzar a «{etapa_siguiente}»" if etapa_siguiente else "Última etapa del embudo",
            **ANCHO,
        ):
            studio.confirm_stage(conn,oportunidad_id,etapa_actual,etapa_siguiente,fila["proyecto"])

        if st.button("Editar", key=f"kb_editar_{oportunidad_id}", help="Editar todos los datos", **ANCHO):
            abrir_editor_oportunidad(conn, oportunidad_id)

        if etapa_actual in ETAPAS_ABIERTAS:
            col_g, col_p = st.columns(2)
            if col_g.button(
                "Ganada", key=f"kb_ganada_{oportunidad_id}", help="Marcar como ganada", **ANCHO
            ):
                studio.confirm_stage(conn,oportunidad_id,etapa_actual,"Ganada",fila["proyecto"])
            if col_p.button(
                "Perdida", key=f"kb_perdida_{oportunidad_id}", help="Marcar como perdida", **ANCHO
            ):
                studio.confirm_stage(conn,oportunidad_id,etapa_actual,"Perdida",fila["proyecto"])


def vista_pipeline(conn) -> None:
    encabezado("Pipeline de ventas", "Tablero Kanban del embudo comercial por etapa y línea de solución TI")
    mostrar_flash()

    clientes = df_clientes(conn)
    if clientes.empty:
        st.info("Primero registra al menos un cliente en **Gestión de Clientes**.")
        return

    oportunidades = df_oportunidades(conn)

    pendiente_editar = st.session_state.get("_editar_oportunidad")
    if pendiente_editar is not None:  # solo en versiones de Streamlit sin st.dialog
        with st.container(border=True):
            st.markdown("##### Editar oportunidad")
            contenido_editar_oportunidad(conn, pendiente_editar)
            if st.button("Cerrar", key="cerrar_panel_edicion"):
                st.session_state.pop("_editar_oportunidad", None)
                limpiar_estado_dialogo()
                st.rerun()

    tab_kanban, tab_tabla, tab_alta = studio.tabs(["Tablero Kanban","Lista y acciones","Nueva oportunidad"],"pipeline_tabs")

    # --------------------------- TABLERO KANBAN ------------------------------
    with tab_kanban:
        with st.expander("Filtros del tablero"):
            col_f1, col_f2, col_f3 = st.columns([2, 2, 2])
            with col_f1:
                categorias_sel = filtro_categorias("filtro_categoria_kanban")
            with col_f2:
                cuentas_sel = st.multiselect(
                    "Cliente", placeholder="Sin filtro",
                    options=sorted(clientes["nombre_empresa"].tolist()),
                    default=[],
                    key="filtro_cuentas_kanban",
                )
            with col_f3:
                texto_kanban = st.text_input(
                    "Buscar proyecto", placeholder="Renovación, asesoría, capacitación…", key="filtro_proyecto_kanban"
                )

        tablero = oportunidades.copy()
        if not tablero.empty:
            if categorias_sel:
                tablero = tablero[tablero["categoria_ti"].isin(categorias_sel)]
            if cuentas_sel:
                tablero = tablero[tablero["cliente"].isin(cuentas_sel)]
            if texto_kanban.strip():
                tablero = tablero[
                    tablero["proyecto"].fillna("").str.contains(texto_kanban.strip(), case=False, na=False,regex=False)
                ]

        if tablero.empty:
            st.info("No hay oportunidades que coincidan con los filtros seleccionados.")
        else:
            mostrar_cerradas = st.checkbox(
                "Mostrar cierres ganados y perdidos", value=False, key="chk_cerradas_kanban"
            )
            studio.board(conn,tablero,mostrar_cerradas,abrir_editor_oportunidad,_baja_proyecto)

            st.divider()
            abiertas_tablero = tablero[tablero["etapa"].isin(ETAPAS_ABIERTAS)]
            k1, k2, k3 = st.columns(3)
            k1.metric("Oportunidades en tablero", f"{len(tablero)}")
            k2.metric("Monto en etapas abiertas", usd(float(abiertas_tablero["monto"].sum())))
            k3.metric("Valor ponderado abierto", usd(float(abiertas_tablero["valor_ponderado"].sum())))

    # --------------------------- VISTA DE TABLA ------------------------------
    with tab_tabla:
        col_t1, col_t2, col_t3 = st.columns([2, 2, 2])
        with col_t1:
            etapas_sel = st.multiselect(
                "Filtrar por etapa", placeholder="Sin filtro", options=ETAPAS, default=ETAPAS_ABIERTAS, key="filtro_etapas_tabla"
            )
        with col_t2:
            categorias_tabla = filtro_categorias("filtro_categoria_tabla")
        with col_t3:
            texto_proyecto = st.text_input(
                "Buscar proyecto", placeholder="Renovación, asesoría, capacitación…", key="filtro_proyecto_tabla"
            )

        vista = oportunidades.copy()
        if not vista.empty:
            if etapas_sel:
                vista = vista[vista["etapa"].isin(etapas_sel)]
            if categorias_tabla:
                vista = vista[vista["categoria_ti"].isin(categorias_tabla)]
            if texto_proyecto.strip():
                vista = vista[
                    vista["proyecto"].fillna("").str.contains(texto_proyecto.strip(), case=False, na=False,regex=False)
                ]

        total_filtrado = float(vista["monto"].sum()) if not vista.empty else 0.0
        ponderado_filtrado = float(vista["valor_ponderado"].sum()) if not vista.empty else 0.0

        k1, k2, k3 = st.columns(3)
        k1.metric("Oportunidades filtradas", f"{len(vista)}")
        k2.metric("Monto filtrado", usd(total_filtrado))
        k3.metric("Valor ponderado", usd(ponderado_filtrado))

        if vista.empty:
            st.info("No hay oportunidades que coincidan con los filtros seleccionados.")
        else:
            base = studio.con_contacto(vista)[
                ["id", "cliente", "proyecto", "categoria_ti", "etapa", "monto", "probabilidad",
                 "valor_ponderado", "trimestre_cierre", "actualizado_en"]
            ].copy()
            base["q"] = base["trimestre_cierre"].apply(q_etiqueta)
            base = base.drop(columns=["trimestre_cierre"]).reset_index(drop=True)
            _filas_proyectos(conn, vista, "pipeline")
            with st.expander("Ver tabla completa"):
                st.dataframe(
                    base,
                    hide_index=True,
                    height=380,
                    **ANCHO,
                    column_config={
                        "id": st.column_config.NumberColumn("ID", width="small"),
                        "cliente": st.column_config.TextColumn("Cuenta", width="medium"),
                        "proyecto": st.column_config.TextColumn("Proyecto", width="large"),
                        "categoria_ti": st.column_config.TextColumn("Categoría"),
                        "etapa": st.column_config.TextColumn("Etapa", width="small"),
                        "monto": st.column_config.NumberColumn("Monto USD", format="$%.2f"),
                        "probabilidad": st.column_config.NumberColumn("Probabilidad %", format="%d%%"),
                        "valor_ponderado": st.column_config.NumberColumn("Ponderado", format="$%.2f"),
                        "q": st.column_config.TextColumn("Cierre estimado"),
                        "actualizado_en": st.column_config.TextColumn("Última actualización", width="small"),
                    },
                )

            col_r1, col_r2 = st.columns(2)

            with col_r1:
                st.markdown("##### Resumen por etapa")
                resumen = (
                    vista.groupby("etapa")
                    .agg(
                        oportunidades=("id", "count"),
                        monto=("monto", "sum"),
                        ponderado=("valor_ponderado", "sum"),
                    )
                    .reindex([e for e in ETAPAS if e in vista["etapa"].unique()])
                    .fillna(0)
                    .reset_index()
                )
                st.dataframe(
                    resumen,
                    hide_index=True,
                    **ANCHO,
                    column_config={
                        "etapa": st.column_config.TextColumn("Etapa"),
                        "oportunidades": st.column_config.NumberColumn("Oportunidades"),
                        "monto": st.column_config.NumberColumn("Monto (USD)", format="$%.2f"),
                        "ponderado": st.column_config.NumberColumn("Ponderado (USD)", format="$%.2f"),
                    },
                )

            with col_r2:
                st.markdown("##### Resumen por categoría")
                resumen_cat = (
                    vista.groupby("categoria_ti")
                    .agg(
                        oportunidades=("id", "count"),
                        monto=("monto", "sum"),
                        ponderado=("valor_ponderado", "sum"),
                    )
                    .reindex([c for c in CATEGORIAS_TI if c in vista["categoria_ti"].unique()])
                    .fillna(0)
                    .reset_index()
                )
                st.dataframe(
                    resumen_cat,
                    hide_index=True,
                    **ANCHO,
                    column_config={
                        "categoria_ti": st.column_config.TextColumn("Categoría"),
                        "oportunidades": st.column_config.NumberColumn("Oportunidades"),
                        "monto": st.column_config.NumberColumn("Monto (USD)", format="$%.2f"),
                        "ponderado": st.column_config.NumberColumn("Ponderado (USD)", format="$%.2f"),
                    },
                )

    # --------------------------- NUEVA OPORTUNIDAD ---------------------------
    with tab_alta:
        mapa = opciones_clientes(clientes)
        with st.form("form_nueva_oportunidad", clear_on_submit=True):
            col1, col2 = st.columns([2, 3])
            etiqueta_cliente = col1.selectbox("Cliente *", options=list(mapa.keys()), index=studio.index_for(mapa))
            proyecto = col2.text_input(
                "Nombre del proyecto *",
                placeholder="Plan anual de servicios",
            )

            col_cat, col_etapa = st.columns([3, 2])
            categoria_ti = col_cat.selectbox("Línea de solución TI *", options=CATEGORIAS_TI, index=1)
            etapa = col_etapa.selectbox("Etapa *", options=ETAPAS, index=0)

            col4, col5, col6 = st.columns(3)
            monto = col4.number_input("Monto (USD) *", min_value=0.0, step=1000.0, value=0.0, format="%.2f")
            probabilidad = col5.slider(
                "Probabilidad (%)", min_value=0, max_value=100, value=PROBABILIDAD_SUGERIDA["Prospección"], step=5
            )
            _q_opciones = opciones_q()
            trimestre_cierre = col6.selectbox(
                "Trimestre de cierre estimado (Q) *",
                options=_q_opciones,
                index=indice_seguro(_q_opciones, q_actual()),
                format_func=q_con_meses,
            )

            enviado = st.form_submit_button("Registrar oportunidad", type="primary")

        st.caption(
            "Probabilidad sugerida por etapa: "
            + " · ".join(f"{k} {v}%" for k, v in PROBABILIDAD_SUGERIDA.items())
        )

        if enviado:
            if moneda_pendiente(conn):
                st.error("Antes de capturar montos nuevos, confirma la moneda de los datos existentes en **Configuración → Moneda (USD)**.")
            elif not proyecto.strip():
                st.error("El nombre del proyecto es obligatorio.")
            elif monto <= 0:
                st.error("El monto debe ser mayor que cero.")
            else:
                nuevo_id = crear_oportunidad(
                    conn, mapa[etiqueta_cliente], proyecto, categoria_ti, etapa, monto, probabilidad, trimestre_cierre
                )
                set_flash("success", f"Oportunidad «{proyecto.strip()}» creada con ID {nuevo_id}.")
                st.rerun()


# =============================================================================
# MÓDULO 4 — BITÁCORA DIARIA DE ACTIVIDADES
# =============================================================================


def rango_periodo(periodo: str):
    """Devuelve (desde, hasta) para los periodos rápidos del historial."""
    hoy = date.today()
    if periodo == "Hoy":
        return hoy, hoy
    if periodo == "Esta semana":
        return hoy - timedelta(days=hoy.weekday()), hoy
    if periodo == "Este mes":
        return hoy.replace(day=1), hoy
    if periodo == "Este Q":
        mes_inicio = 3 * ((hoy.month - 1) // 3) + 1
        return date(hoy.year, mes_inicio, 1), hoy
    if periodo == "Últimos 30 días":
        return hoy - timedelta(days=29), hoy
    return None, None


_LEAD_ANONIMO = "Lead sin identificar"


def _categoria_nueva(clave):
    return st.selectbox("Categoría de actividad", [None, *CATEGORIAS_ACTIVIDAD],
                        format_func=lambda c: c or "Automática según las notas y la acción", key=clave)


def _datos_consulta(cliente, clave, actividad=None):
    origen = actividad["origen_consulta"] if actividad is not None else None
    if cliente == OPCION_SIN_CLIENTE or (cliente != _LEAD_ANONIMO and not origen):
        return None, ""
    izquierda, derecha = st.columns([2, 3])
    canal = izquierda.selectbox(
        "Origen de la consulta", ORIGENES_LEAD, index=indice_seguro(ORIGENES_LEAD, origen),
        format_func=lambda valor: "Desconocido" if valor == "Sin especificar" else valor,
        key=f"origen_consulta_{clave}",
    )
    referencia = derecha.text_input(
        "Usuario o referencia (opcional)", placeholder="Ej. Instagram @usuario o mensaje de Facebook",
        value=actividad["referencia"] if actividad is not None else "", key=f"referencia_{clave}",
    )
    return canal, referencia


def _cerrar_edicion_actividad():
    st.session_state.pop("_edicion_actividad", None)
    st.rerun()


def _categoria_rapida(conn, fila):
    aid = int(fila.id)
    with st.container(key=f"editor_categoria_{aid}"), st.form(f"categoria_rapida_{aid}"):
        campo, aplicar, salir = st.columns([4, 1, 1], vertical_alignment="bottom")
        nueva = campo.selectbox("Categoría", CATEGORIAS_ACTIVIDAD,
                             index=CATEGORIAS_ACTIVIDAD.index(fila.categoria))
        guardar = aplicar.form_submit_button("Guardar", type="primary")
        cancelar = salir.form_submit_button("Cancelar")
    if cancelar:
        _cerrar_edicion_actividad()
    if guardar:
        try:
            cambiar_categoria_actividad(conn, aid, fila.categoria, nueva)
        except (ValueError, sqlite3.Error) as error:
            st.error(str(error))
            return
        set_flash("success", f"Actividad #{aid} · {nueva}")
        _cerrar_edicion_actividad()


def _filas_actividad(conn, datos, cuentas, vista):
    pagina = studio.pagina(datos, "pag_" + vista)
    edicion = st.session_state.get("_edicion_actividad")
    if edicion and edicion[0] == vista and edicion[1] not in pagina.id.values:
        st.session_state.pop("_edicion_actividad", None)
    for _, fila in pagina.iterrows():
        aid = int(fila.id)
        cuerpo, accion = studio.fila_acciones(f"{vista}_{aid}", "actividad", ("label", "Cambiar categoría"))
        with cuerpo:
            fecha = str(fila.creado_en)[11:16] if vista == "dia" else fila.fecha
            studio.timeline(datos[datos.id == aid].assign(fecha=fecha))
            if len(fila.notas) > 145:
                with st.expander("Ver detalle"):
                    st.text(fila.notas)
                    st.caption(fila.referencia)
        if accion:
            st.session_state["_edicion_actividad"] = (vista, aid, accion)
            st.rerun()
        if not edicion or edicion[:2] != (vista, aid):
            continue
        if edicion[2] == "extra":
            _categoria_rapida(conn, fila)
        elif edicion[2] == "editar":
            _formulario_editar_actividad(conn, fila, cuentas, df_acciones(conn))
        elif edicion[2] == "eliminar":
            _confirmar_eliminar_actividad(conn, aid, f"#{aid} · {fila.fecha} · {fila.accion} · {fila.cliente}")


def _filas_tareas(conn, tareas, mapa, vista):
    for _, fila in studio.pagina(tareas, "pag_" + vista).iterrows():
        tid = int(fila.id)
        hecha = fila.estado == "Completada"
        extra = ("undo", "Reabrir tarea") if hecha else ("check", "Completar tarea")
        cuerpo, accion = studio.fila_acciones(f"{vista}_{tid}", "tarea", extra)
        cuerpo.text(fila.tarea)
        cuerpo.caption(f"{fila.fecha_limite} · {studio.con_proyecto(fila)} · {fila.prioridad} · {fila.estado}")
        if accion == "editar":
            _editar_tarea_dialogo(conn, tid, mapa)
        elif accion == "eliminar":
            _confirmar_eliminar_tarea(conn, tid, fila.tarea)
        elif accion == "extra":
            if hecha:
                cambiar_estado_tarea(conn, tid, "Pendiente")
                set_flash("success", "Tarea reabierta.")
                st.rerun()
            else:
                confirmar_tarea(conn, tid)


def _formulario_editar_actividad(conn, actividad, mapa_clientes, todas_acciones) -> None:
    """Muestra el editor de la actividad seleccionada desde su propia fila."""
    actividad_id = int(actividad["id"])
    visibles = todas_acciones[
        (todas_acciones["activa"] == 1)
        | (todas_acciones["id"] == int(actividad["accion_id"]))
    ]
    mapa_acciones = dict(zip(visibles["nombre"], visibles["id"].astype(int)))
    opciones_clientes = list(mapa_clientes)
    cliente_id = None if pd.isna(actividad["cliente_id"]) else int(actividad["cliente_id"])
    cliente_actual = next(
        (etiqueta for etiqueta, valor in mapa_clientes.items() if valor == cliente_id),
        OPCION_SIN_CLIENTE,
    )
    if cliente_id is None and actividad["origen_consulta"]:
        cliente_actual = _LEAD_ANONIMO

    with st.container(border=True):
        st.markdown(f"**Editar actividad {actividad_id}**")
        cliente = st.selectbox(
            "Cliente (opcional)", options=opciones_clientes,
            index=indice_seguro(opciones_clientes, cliente_actual), key=f"ed_cli_{actividad_id}",
        )
        with st.form(f"form_editar_actividad_{actividad_id}"):
            categoria = st.selectbox("Categoría de actividad", CATEGORIAS_ACTIVIDAD,
                                     index=CATEGORIAS_ACTIVIDAD.index(actividad["categoria"]),
                                     key=f"ed_categoria_{actividad_id}_{actividad['categoria']}")
            origen, referencia = _datos_consulta(cliente, actividad_id, actividad)
            contacto = _selector_contacto(conn, mapa_clientes[cliente], f"actividad_{actividad_id}",
                                          actividad, etiqueta="Contacto de la actividad")
            proyecto = _selector_proyecto(conn, mapa_clientes[cliente], f"actividad_{actividad_id}", actividad)
            c_accion, c_fecha = st.columns(2)
            accion = c_accion.selectbox(
                "Acción *",
                options=list(mapa_acciones),
                index=indice_seguro(list(mapa_acciones), actividad["accion"]),
                key=f"ed_acc_{actividad_id}",
            )
            fecha = c_fecha.date_input(
                "Fecha *", value=a_fecha(actividad["fecha"]), key=f"ed_fec_{actividad_id}"
            )
            notas_actuales = actividad["notas"]
            notas_actuales = "" if pd.isna(notas_actuales) else str(notas_actuales)
            notas = st.text_input(
                "Notas (opcional)", value=notas_actuales, key=f"ed_not_{actividad_id}"
            )
            guardar_col, cancelar_col = st.columns(2)
            guardar = guardar_col.form_submit_button("Guardar cambios", type="primary")
            cancelar = cancelar_col.form_submit_button("Cancelar")

    if cancelar:
        _cerrar_edicion_actividad()
    if guardar:
        if accion not in mapa_acciones or cliente not in mapa_clientes or not isinstance(fecha, date):
            st.error("Revisa la acción, el cliente y la fecha antes de guardar.")
            return
        try:
            actualizar_actividad(
                conn, actividad_id, fecha, mapa_clientes[cliente], mapa_acciones[accion], notas, contacto, proyecto,
                origen_consulta=origen, referencia=referencia, categoria=categoria,
            )
        except (sqlite3.Error, ValueError) as error:
            conn.rollback()
            st.error(f"No se pudo guardar la actividad. Revisa los datos e inténtalo de nuevo. ({error})")
            return
        set_flash("success", f"Actividad ID {actividad_id} actualizada.")
        _cerrar_edicion_actividad()


def _confirmar_eliminar_actividad(conn, actividad_id, descripcion):
    st.write(f"¿Eliminar **{descripcion}** de la bitácora? Esta acción no se puede deshacer.")
    confirmar, cancelar = st.columns(2)
    if confirmar.button("Eliminar", type="primary", icon=":material/delete:", key=f"confirm_del_act_{actividad_id}"):
        eliminar_actividad(conn, actividad_id)
        set_flash("success", "Actividad eliminada de la bitácora.")
        _cerrar_edicion_actividad()
    if cancelar.button("Cancelar", key=f"cancel_del_act_{actividad_id}"):
        _cerrar_edicion_actividad()


def _cuentas_con_principal(clientes):
    return {
        f"[{int(c.id)}] {c.nombre_empresa}" + (f" (principal: {c.contacto})" if c.contacto else ""): int(c.id)
        for c in clientes.itertuples()
    }


def _selector_proyecto(conn, cliente_id, clave, registro=None):
    if cliente_id is None:
        return None
    filas = conn.execute("""
        SELECT id, proyecto, etapa FROM oportunidades WHERE cliente_id = ?
        ORDER BY etapa IN ('Ganada', 'Perdida'), proyecto COLLATE NOCASE, id
    """, (cliente_id,)).fetchall()
    if not filas:
        st.caption("Esta cuenta aún no tiene proyectos. Puedes continuar sin seleccionar uno.")
        return None
    opciones = {0: "Sin proyecto"}
    for oid, nombre, etapa in filas:
        opciones[oid] = f"{nombre} · {etapa} (#{oid})"
    actual = 0
    if registro is not None and registro["cliente_id"] == cliente_id and pd.notna(registro["oportunidad_id"]):
        actual = int(registro["oportunidad_id"])
    ids = list(opciones)
    elegido = st.selectbox(
        "Proyecto u oportunidad (opcional)", ids, format_func=opciones.get,
        index=ids.index(actual) if actual in opciones else 0, key=f"proyecto_{clave}_{cliente_id}",
    )
    return elegido or None


def _selector_contacto(conn, cliente_id, clave, registro=None, *, etiqueta="Contacto de la tarea"):
    if cliente_id is None:
        return None
    _, nombres = mapa_contactos_lead(conn, cliente_id)
    if not nombres:
        st.caption("Esta cuenta no tiene contactos. Puedes guardar el registro solo con la cuenta.")
        return None
    principal = id_contacto_principal(conn.cursor(), cliente_id)
    actual = None
    if registro is not None and registro["cliente_id"] == cliente_id and pd.notna(registro["contacto_id"]):
        actual = int(registro["contacto_id"])
    opciones = list(nombres)
    if principal in nombres:
        nombres[principal] += " (principal)"
    else:
        nombres[None] = "Sin contacto asignado"
        opciones.insert(0, None)
    return st.selectbox(
        etiqueta, opciones, format_func=nombres.get,
        index=opciones.index(actual if actual in opciones else principal),
        key=f"destinatario_{clave}_{cliente_id}",
    )


@st.dialog("Editar tarea", width="large")
def _editar_tarea_dialogo(conn, tarea_id, mapa):
    registro = conn.execute("SELECT * FROM tareas WHERE id=?", (int(tarea_id),)).fetchone()
    if not registro:
        st.error("La tarea ya no existe.")
        return
    clientes = list(mapa)
    cliente_actual = next((k for k, v in mapa.items() if v == int(registro["cliente_id"])), clientes[0])
    cliente = st.selectbox("Cliente *", clientes, index=clientes.index(cliente_actual), key=f"cliente_dialogo_{tarea_id}")
    with st.form(f"editar_tarea_dialogo_{tarea_id}"):
        contacto = _selector_contacto(conn, mapa[cliente], f"dialogo_{tarea_id}", registro)
        proyecto = _selector_proyecto(conn, mapa[cliente], f"dialogo_{tarea_id}", registro)
        descripcion = st.text_input("Descripción *", value=registro["tarea"] or "")
        c1, c2 = st.columns(2)
        limite = c1.date_input("Fecha límite *", value=a_fecha(registro["fecha_limite"]))
        prioridad = c2.selectbox("Prioridad", PRIORIDADES_TAREA, index=indice_seguro(PRIORIDADES_TAREA, registro["prioridad"], 1))
        guardar = st.form_submit_button("Guardar", type="primary", icon=":material/check:")
    if guardar:
        if not descripcion.strip():
            st.error("La descripción de la tarea es obligatoria.")
            return
        actualizar_tarea(conn, tarea_id, mapa[cliente], descripcion, limite, registro["estado"], prioridad, contacto, proyecto)
        set_flash("success", "Tarea actualizada.")
        st.rerun()


@st.dialog("Eliminar tarea")
def _confirmar_eliminar_tarea(conn, tarea_id, descripcion):
    st.write(f"¿Eliminar **{descripcion}**? Esta acción no se puede deshacer.")
    confirmar, cancelar = st.columns(2)
    if confirmar.button("Eliminar", type="primary", icon=":material/delete:", key=f"confirm_del_task_{tarea_id}"):
        eliminar_tarea(conn, tarea_id)
        set_flash("success", "Tarea eliminada.")
        st.rerun()
    if cancelar.button("Cancelar", key=f"cancel_del_task_{tarea_id}"):
        st.rerun()
def vista_bitacora(conn) -> None:
    encabezado("Bitácora diaria", "Registro de tus actividades comerciales por día")
    mostrar_flash()

    acciones_activas = df_acciones(conn, solo_activas=True)
    if acciones_activas.empty:
        st.warning("No hay acciones activas. Agrégalas en **Configuración → Catálogo de acciones**.")
        return

    clientes = df_clientes(conn)
    mapa_acciones = dict(zip(acciones_activas["nombre"], acciones_activas["id"].astype(int)))
    mapa_clientes = {OPCION_SIN_CLIENTE: None, _LEAD_ANONIMO: None, **_cuentas_con_principal(clientes)}

    tab_dia, tab_historial = studio.tabs(["Registro del día","Historial y resumen"],"log_tabs")

    # ----------------------------- REGISTRO DEL DÍA --------------------------
    with tab_dia:
        dia = st.date_input("Día", value=date.today(), key="bitacora_dia",format="DD/MM/YYYY",width=210)
        frecuentes=list(mapa_acciones)[:5]
        for pref in ("Llamada","WhatsApp","Correo","Visita","Cotización"):
            match=next((a for a in mapa_acciones if pref.lower() in a.lower()),None)
            if match:frecuentes.insert(0,match)
        def elegir(a):st.session_state["log_action"]=a
        with st.container(horizontal=True, key="frecuentes_crm"):
            for a in list(dict.fromkeys(frecuentes))[:5]:
                st.button(a,key=f"pref_{mapa_acciones[a]}",on_click=elegir,args=(a,))
        cliente_sel = st.selectbox(
            "Cliente (opcional)", options=list(mapa_clientes), index=studio.index_for(mapa_clientes),
            key="log_cliente", help="Usa «Lead sin identificar» para consultas sin nombre ni empresa y «Sin cliente» para actividades internas.",
        )
        if cliente_sel == _LEAD_ANONIMO:
            st.caption("Puedes guardar la consulta sin nombre ni empresa. Cuando identifiques al lead, edita la actividad para vincularla a su cuenta.")
        with st.form("form_actividad", clear_on_submit=True):
            accion_sel = st.selectbox("Acción *", options=list(mapa_acciones.keys()),key="log_action")
            categoria = _categoria_nueva("categoria_nueva_actividad")
            origen, referencia = _datos_consulta(cliente_sel, "nueva")
            contacto = _selector_contacto(conn, mapa_clientes[cliente_sel], "bitacora",
                                          etiqueta="Contacto de la actividad")
            proyecto = _selector_proyecto(conn, mapa_clientes[cliente_sel], "bitacora")
            notas = st.text_input("Notas (opcional)", placeholder="Ej. Se envió cotización del proyecto")
            continuar = bool(mapa_clientes[cliente_sel]) and st.checkbox("Programar un seguimiento para esta cuenta")
            enviado = st.form_submit_button("Registrar actividad", type="primary")

        if enviado:
            nuevo_id = crear_actividad(
                conn, dia, mapa_clientes[cliente_sel], mapa_acciones[accion_sel], notas, contacto, proyecto,
                origen_consulta=origen, referencia=referencia, categoria=categoria,
            )
            set_flash("success", f"Actividad registrada (ID {nuevo_id}): {accion_sel} · {dia.isoformat()}.")
            if continuar:
                st.session_state["_seguimiento"] = (mapa_clientes[cliente_sel], contacto, proyecto)
                studio.go("Tareas y Recordatorios","Nueva tarea",mapa_clientes[cliente_sel])
            st.rerun()

        del_dia = studio.con_contacto(df_actividades(conn, dia, dia))
        st.markdown(f"##### Actividades del {dia.strftime('%d/%m/%Y')}")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Actividades del día", f"{len(del_dia)}")
        m2.metric("Clientes distintos", f"{int(del_dia['cliente_id'].nunique())}")
        sin_cuenta = del_dia["cliente_id"].isna()
        m3.metric("Consultas sin identificar", int((sin_cuenta & del_dia["origen_consulta"].ne("")).sum()))
        m4.metric("Sin cliente", int((sin_cuenta & del_dia["origen_consulta"].eq("")).sum()))

        if del_dia.empty:
            st.info("Aún no hay actividades registradas para este día.")
        else:
            resumen_dia = del_dia["accion"].value_counts()
            st.caption(" · ".join(f"{nombre} ×{n}" for nombre, n in resumen_dia.items()))

            _filas_actividad(conn, del_dia, mapa_clientes, "dia")

    # ------------------------- HISTORIAL Y RESUMEN ---------------------------
    with tab_historial:
        periodo = st.radio(
            "Periodo",
            options=["Hoy", "Esta semana", "Este mes", "Este Q", "Últimos 30 días", "Personalizado", "Todo el historial"],
            index=2,
            horizontal=True,
            key="bitacora_periodo",
        )
        if periodo == "Todo el historial":
            desde, hasta = date.min, date.max
        elif periodo == "Personalizado":
            cp1, cp2 = st.columns(2)
            desde = cp1.date_input("Desde", value=date.today() - timedelta(days=29), key="bitacora_desde")
            hasta = cp2.date_input("Hasta", value=date.today(), key="bitacora_hasta")
        else:
            desde, hasta = rango_periodo(periodo)
        if desde > hasta:
            st.error("La fecha inicial no puede ser posterior a la final.")
            return
        if periodo != "Todo el historial":
            st.caption(f"Del {desde.strftime('%d/%m/%Y')} al {hasta.strftime('%d/%m/%Y')}.")

        datos = studio.con_contacto(df_actividades(conn, desde, hasta))
        if datos.empty:
            st.info("No hay actividades registradas en este periodo.")
            return

        cf1, cf2, cf3 = st.columns(3)
        clientes_sel = cf1.multiselect(
            "Cliente", placeholder="Sin filtro", options=sorted(datos["cliente"].unique().tolist()), default=[], key="bitacora_f_cliente"
        )
        acciones_sel = cf2.multiselect(
            "Acción", placeholder="Sin filtro", options=sorted(datos["accion"].unique().tolist()), default=[], key="bitacora_f_accion"
        )
        texto = cf3.text_input("Buscar en notas o referencia", key="bitacora_f_texto")
        origenes = st.multiselect("Origen del lead", ORIGENES_LEAD, key="bitacora_origen", placeholder="Sin filtro",
                                  format_func=lambda o: "Desconocido / sin especificar" if o == "Sin especificar" else o)
        categorias = st.multiselect("Categoría de actividad", CATEGORIAS_ACTIVIDAD, key="bitacora_categoria", placeholder="Sin filtro")

        vista = datos.copy()
        if categorias:
            vista = vista[vista["categoria"].isin(categorias)]
        if clientes_sel:
            vista = vista[vista["cliente"].isin(clientes_sel)]
        if acciones_sel:
            vista = vista[vista["accion"].isin(acciones_sel)]
        if origenes:
            vista = vista[vista["origen_lead"].isin(origenes)]
        if texto.strip():
            vista = vista[vista["notas"].fillna("").str.contains(texto.strip(), case=False, regex=False)
                          | vista["referencia"].str.contains(texto.strip(), case=False, regex=False)]

        if vista.empty:
            st.info("Ninguna actividad coincide con los filtros.")
            return

        dias_activos = int(vista["fecha"].nunique())
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Actividades", f"{len(vista)}")
        k2.metric("Días con actividad", f"{dias_activos}")
        k3.metric("Promedio por día activo", f"{len(vista) / dias_activos:.1f}")
        k4.metric("Clientes distintos", f"{int(vista['cliente_id'].nunique())}")

        col_g1, col_g2 = st.columns(2)
        with col_g1:
            st.markdown("###### Actividades por acción")
            por_accion = vista["accion"].value_counts().rename_axis("Acción").to_frame("Actividades")
            studio.bars(por_accion, height=300, color=COLOR_AZUL_MEDIO)
        with col_g2:
            st.markdown("###### Actividades por día")
            por_dia = vista.groupby("fecha")["id"].count()
            if (hasta - desde).days <= 92:
                por_dia.index = pd.to_datetime(por_dia.index)
                por_dia = por_dia.reindex(pd.date_range(desde, hasta), fill_value=0)
                por_dia.index = por_dia.index.strftime("%Y-%m-%d")
            por_dia_df = por_dia.rename_axis("Día").to_frame("Actividades")
            studio.bars(por_dia_df, height=300, color=COLOR_TURQUESA)

        st.markdown("###### Actividades por categoría")
        studio.bars(vista["categoria"].value_counts().to_frame("Actividades"), height=320)
        st.markdown("###### Detalle")
        detalle = vista[["id", "fecha", "categoria", "accion", "cliente", "origen_lead", "referencia", "proyecto", "notas"]]
        _filas_actividad(conn, vista, mapa_clientes, "historial")
        with st.expander("Ver tabla completa"):
            st.dataframe(
                detalle,
                hide_index=True,
                **ANCHO,
                column_config={
                    "fecha": st.column_config.TextColumn("Fecha", width="small"),
                    "categoria": st.column_config.TextColumn("Categoría", width="medium"),
                    "accion": st.column_config.TextColumn("Acción", width="medium"),
                    "cliente": st.column_config.TextColumn("Cliente", width="medium"),
                    "notas": st.column_config.TextColumn("Notas", width="large"),
                },
            )
        st.download_button(
            "Descargar detalle (CSV)",
            data=csv_bytes(detalle.rename(columns={"id": "ID", "fecha": "Fecha", "categoria": "Categoría", "accion": "Acción", "cliente": "Cliente",
                                                  "origen_lead": "Origen", "referencia": "Referencia", "proyecto": "Proyecto", "notas": "Notas"})),
            file_name=f"crm_actividades_{sello_archivo()}.csv",
            mime="text/csv",
        )


# =============================================================================
# MÓDULO 5 — TAREAS Y RECORDATORIOS
# =============================================================================


@st.dialog("Completar tarea")
def confirmar_tarea(conn, tarea_id, datos=None):
    if datos is None:
        fila = conn.execute("SELECT cliente_id, tarea, contacto_id, oportunidad_id FROM tareas WHERE id=?", (tarea_id,)).fetchone()
        if not fila:
            st.error("La tarea ya no existe.")
            return
        cliente, texto, contacto, proyecto = fila
    else:
        cliente, texto = datos[:2]
        contacto = datos[4] if len(datos) > 4 else None
        proyecto = datos[5] if len(datos) > 5 else None
    empresa = conn.execute("""
        SELECT c.nombre_empresa, COALESCE(NULLIF(k.nombre,''), NULLIF(k.email,''), k.telefono)
        FROM clientes c
        LEFT JOIN contactos k ON k.cliente_id = c.id AND (k.id = ? OR (? IS NULL AND k.principal = 1))
        WHERE c.id = ?
    """, (contacto, contacto, cliente)).fetchone()
    if not empresa:
        st.error("El cliente ya no existe.")
        return
    st.text(studio.etiqueta_lead(*empresa))
    if proyecto:
        nombre = conn.execute("SELECT proyecto FROM oportunidades WHERE id=? AND cliente_id=?", (proyecto, cliente)).fetchone()
        if nombre:
            st.text(f"Proyecto · {nombre[0]}")
    previa = actividad_de_tarea(conn, tarea_id)
    categoria = None
    accion = None
    notas = texto
    if previa:
        st.text(texto)
        st.info(f"Esta tarea ya tiene la actividad #{previa}. Se conservará el registro original.")
    else:
        st.caption(f"Bitácora diaria · {date.today():%d/%m/%Y}")
        acciones = df_acciones(conn, solo_activas=True)
        if acciones.empty:
            st.warning("Activa una acción en Configuración para continuar.")
            return
        opciones = {int(a.id): a.nombre for a in acciones.itertuples()}
        accion = st.selectbox("Acción *", list(opciones), format_func=opciones.get,
                              index=None, placeholder="Selecciona la acción realizada")
        notas = st.text_area("Notas", value=texto)
        categoria = _categoria_nueva(f"categoria_completar_{tarea_id}")
    aceptar, cancelar = st.columns([2, 1])
    if cancelar.button("Cancelar"):
        st.rerun()
    if aceptar.button("Completar" if previa else "Completar y registrar", type="primary",
                      disabled=not previa and accion is None):
        try:
            actividad, nueva = completar_tarea(conn, tarea_id, accion, notas, datos, categoria=categoria)
        except (ValueError, sqlite3.Error) as exc:
            st.error(f"No se guardaron los cambios. {exc}")
            return
        mensaje = (f"Actividad #{actividad} registrada en la bitácora." if nueva
                   else f"Se conservó la actividad #{actividad} en la bitácora.")
        set_flash("success", f"Tarea completada. {mensaje}")
        st.rerun()


def vista_tareas(conn) -> None:
    encabezado("Tareas y recordatorios", "Pendientes comerciales y técnicos por cuenta, con prioridad y vencimiento")
    mostrar_flash()

    clientes = df_clientes(conn)
    if clientes.empty:
        st.info("Primero registra al menos un cliente en **Gestión de Clientes**.")
        return

    mapa = _cuentas_con_principal(clientes)
    tareas = studio.con_contacto(df_tareas(conn))

    pendientes = tareas[tareas["estado"] == "Pendiente"] if not tareas.empty else tareas
    vencidas = pendientes[pendientes["situacion"] == "Vencida"] if not pendientes.empty else pendientes
    para_hoy = pendientes[pendientes["situacion"] == "Para hoy"] if not pendientes.empty else pendientes
    alta_prioridad = (
        pendientes[pendientes["prioridad"] == "Alta"] if not pendientes.empty else pendientes
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Pendientes", f"{len(pendientes)}")
    k2.metric("Vencidas", f"{len(vencidas)}")
    k3.metric("Vencen hoy", f"{len(para_hoy)}")
    k4.metric("Prioridad alta", f"{len(alta_prioridad)}")

    if st.session_state.get("task_tabs") == "Editar / eliminar":
        st.session_state.pop("task_tabs")
    tab_agenda, tab_cal, tab_nueva, tab_done = studio.tabs(
        ["Agenda", "Calendario", "Nueva tarea", "Completadas"], "task_tabs")
    with tab_cal:
        _filas_tareas(conn, studio.agenda(tareas), mapa, "calendario")
    with tab_done:
        done=tareas[tareas.estado=="Completada"]
        if done.empty:st.caption("Sin tareas completadas.")
        else:
            _filas_tareas(conn, done, mapa, "completadas")

    # ---------------------------- NUEVA TAREA --------------------------------
    with tab_nueva:
        seguimiento = st.session_state.pop("_seguimiento", None)
        if seguimiento:
            cid, destinatario, oportunidad = seguimiento
            if destinatario is not None:
                st.session_state[f"destinatario_nueva_{cid}"] = destinatario
            if oportunidad is not None:
                st.session_state[f"proyecto_nueva_{cid}"] = oportunidad
        etiqueta_cliente = st.selectbox("Cliente *", options=list(mapa), index=studio.index_for(mapa),
                                        key="cliente_nueva_tarea")
        with st.form("form_nueva_tarea", clear_on_submit=True):
            contacto = _selector_contacto(conn, mapa[etiqueta_cliente], "nueva")
            proyecto = _selector_proyecto(conn, mapa[etiqueta_cliente], "nueva")
            descripcion = st.text_input(
                "Descripción de la tarea *",
                placeholder="Enviar propuesta y calendario de entregas",
            )

            col3, col4, col5 = st.columns(3)
            fecha_limite = col3.date_input("Fecha límite *", value=date.today() + timedelta(days=3))
            prioridad = col4.selectbox("Prioridad *", options=PRIORIDADES_TAREA, index=1)
            estado = col5.selectbox("Estado *", options=ESTADOS_TAREA, index=0)

            enviado = st.form_submit_button("Agendar tarea", type="primary")

        if enviado:
            if not descripcion.strip():
                st.error("La descripción de la tarea es obligatoria.")
            elif estado == "Completada":
                confirmar_tarea(conn, None, (mapa[etiqueta_cliente], descripcion, fecha_limite, prioridad, contacto, proyecto))
            else:
                nuevo_id = crear_tarea(
                    conn, mapa[etiqueta_cliente], descripcion, fecha_limite, estado, prioridad, contacto, proyecto
                )
                set_flash("success", f"Tarea agendada con ID {nuevo_id}.")
                st.rerun()

    # ------------------------------- AGENDA ----------------------------------
    with tab_agenda:
        if tareas.empty:
            st.info("No hay tareas registradas todavía.")
        else:
            col_f1, col_f2, col_f3, col_f4 = st.columns(4)
            estado_sel = col_f1.multiselect(
                "Estado", placeholder="Sin filtro", options=ESTADOS_TAREA, default=["Pendiente"], key="filtro_estado_tareas"
            )
            prioridad_sel = col_f2.multiselect(
                "Prioridad", placeholder="Sin filtro", options=PRIORIDADES_TAREA, default=[], key="filtro_prioridad_tareas"
            )
            cuentas_sel = col_f3.multiselect(
                "Cliente", placeholder="Sin filtro",
                options=sorted(tareas["cliente"].unique().tolist()),
                default=[],
                key="filtro_cliente_tareas",
            )
            situacion_sel = col_f4.multiselect(
                "Situación", placeholder="Sin filtro",
                options=["Vencida", "Para hoy", "Próxima", "Completada"],
                default=[],
                key="filtro_situacion_tareas",
            )

            vista = tareas.copy()
            if estado_sel:
                vista = vista[vista["estado"].isin(estado_sel)]
            if prioridad_sel:
                vista = vista[vista["prioridad"].isin(prioridad_sel)]
            if cuentas_sel:
                vista = vista[vista["cliente"].isin(cuentas_sel)]
            if situacion_sel:
                vista = vista[vista["situacion"].isin(situacion_sel)]

            st.caption(f"{len(vista)} tarea(s) de {len(tareas)} en total.")

            if vista.empty:
                st.info("No hay tareas que coincidan con los filtros.")
            else:
                with st.expander("Lista completa · "+str(len(vista)),expanded=not any(vista.estado=="Pendiente")):
                    st.dataframe(
                        vista[
                            [
                                "id",
                                "cliente",
                                "proyecto",
                                "tarea",
                                "fecha_limite",
                                "prioridad",
                                "estado",
                                "situacion",
                                "dias_restantes",
                            ]
                        ],
                        hide_index=True,
                        **ANCHO,
                        column_config={
                            "id": st.column_config.NumberColumn("ID", width="small"),
                            "cliente": st.column_config.TextColumn("Cliente", width="medium"),
                            "tarea": st.column_config.TextColumn("Tarea", width="large"),
                            "fecha_limite": st.column_config.TextColumn("Límite", width="small"),
                            "prioridad": st.column_config.TextColumn("Prioridad", width="small"),
                            "estado": st.column_config.TextColumn("Estado", width="small"),
                            "situacion": st.column_config.TextColumn("Situación", width="small"),
                            "dias_restantes": st.column_config.NumberColumn("Días", width="small"),
                        },
                    )

                st.divider()
                st.markdown("##### Próximas acciones")
                sin_completar = vista[vista["estado"] == "Pendiente"]
                if sin_completar.empty:
                    st.caption("No hay tareas pendientes dentro del filtro actual.")
                else:
                    group=None
                    for _, fila in sin_completar.sort_values("_fecha").iterrows():
                        days=int(fila["dias_restantes"])
                        label="Vencidas" if days<0 else "Hoy" if days==0 else "Próximos 7 días" if days<=7 else "Posteriores"
                        if group!=label:
                            st.markdown("**"+label+"**")
                            group=label
                        with st.container(horizontal=True, vertical_alignment="center", gap="small",
                                          key=f"fila_crm_agenda_{int(fila['id'])}"):
                            col_txt = st.container(width="stretch")
                            opciones = st.popover("", icon=":material/more_horiz:", help="Reagendar o abrir cuenta")
                            completar = st.button("", key=f"completar_{int(fila['id'])}", icon=":material/check:", help="Completar tarea", type="tertiary")
                            editar = st.button("", key=f"edit_task_{int(fila['id'])}", icon=":material/edit:", help="Editar tarea", type="tertiary")
                            borrar = st.button("", key=f"delete_task_{int(fila['id'])}", icon=":material/delete:", help="Eliminar tarea", type="tertiary")
                        with opciones:
                            tid=int(fila["id"])
                            if st.button("Abrir cuenta",key=f"acct_{tid}"):
                                studio.go("Gestión de Clientes",cid=int(fila.cliente_id))
                            when=st.date_input("Nueva fecha",value=fila["_fecha"],key=f"when_{tid}")
                            pr=st.selectbox("Prioridad",PRIORIDADES_TAREA,index=indice_seguro(PRIORIDADES_TAREA,fila.prioridad),key=f"pr_{tid}")
                            if st.button("Reagendar",key=f"reschedule_{tid}"):
                                actualizar_tarea(conn,tid,int(fila.cliente_id),fila.tarea,when,fila.estado,pr)
                                set_flash("success","Tarea actualizada.")
                                st.rerun()
                        color = COLOR_PRIORIDAD.get(fila["prioridad"], COLOR_AZUL_ACERO)
                        col_txt.markdown(
                            f"""
                            <div class="alerta-caja" style="border-left:5px solid {color};">
                                <div class="alerta-titulo">{escapar_html(fila['tarea'])}</div>
                                <div class="alerta-sub">{escapar_html(studio.con_proyecto(fila))} ·
                                {escapar_html(fila['prioridad'])} · límite {escapar_html(fila['fecha_limite'])} ·
                                {escapar_html(fila['situacion'])}</div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                        if editar:
                            _editar_tarea_dialogo(conn, int(fila["id"]), mapa)
                        if borrar:
                            _confirmar_eliminar_tarea(conn, int(fila["id"]), fila["tarea"])
                        if completar:
                            confirmar_tarea(conn, int(fila["id"]))


# =============================================================================
# MÓDULO 6 — EXPORTACIÓN DE DATOS
# =============================================================================


def vista_exportacion(conn) -> None:
    encabezado("Centro de reportes", "Excel consolidado y descargas individuales en CSV")
    mostrar_flash()

    clientes = df_clientes(conn)
    oportunidades = df_oportunidades(conn)
    seguimientos = df_actividades(conn)
    tareas = df_tareas(conn)
    sello = sello_archivo()

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Clientes", f"{len(clientes)}")
    col2.metric("Oportunidades", f"{len(oportunidades)}")
    col3.metric("Actividades", f"{len(seguimientos)}")
    col4.metric("Tareas", f"{len(tareas)}")

    tables={}
    report_slot=st.container()
    st.subheader("Descargas CSV")

    # ------------------------- Reporte de clientes ---------------------------
    with st.expander("Clientes"):
        if clientes.empty:
            st.caption("No hay clientes para exportar.")
        else:
            reporte_clientes = clientes.rename(
                columns={
                    "id": "ID",
                    "nombre_empresa": "Nombre empresa",
                    "contacto": "Contacto",
                    "email": "Email",
                    "telefono": "Teléfono",
                    "tipo": "Tipo",
                    "origen_lead": "Origen del lead",
                    "oportunidades": "Oportunidades",
                    "interacciones": "Interacciones",
                    "tareas_pendientes": "Tareas pendientes",
                    "creado_en": "Fecha de alta",
                }
            )
            tables["Clientes"]=reporte_clientes
            st.dataframe(reporte_clientes.head(10), hide_index=True, **ANCHO)
            st.download_button(
                "Descargar clientes (CSV)",
                data=csv_bytes(reporte_clientes),
                file_name=f"crm_clientes_{sello}.csv",
                mime="text/csv",
                type="primary",
            )

    st.divider()

    # ------------------------- Reporte de contactos --------------------------
    with st.expander("Contactos"):
        contactos = df_contactos(conn)
        if contactos.empty:
            st.caption("No hay contactos para exportar.")
        else:
            reporte_contactos = contactos[["id", "cliente", "nombre", "puesto", "email", "telefono", "principal"]].assign(
                principal=lambda d: d["principal"].map({1: "Sí", 0: "No"})
            ).rename(columns={"id": "ID", "cliente": "Lead", "nombre": "Nombre", "puesto": "Puesto",
                              "email": "Email", "telefono": "Teléfono", "principal": "Principal"})
            tables["Contactos"]=reporte_contactos
            st.dataframe(reporte_contactos.head(10), hide_index=True, **ANCHO)
            st.download_button(
                "Descargar contactos (CSV)",
                data=csv_bytes(reporte_contactos),
                file_name=f"crm_contactos_{sello}.csv",
                mime="text/csv",
                type="primary",
            )

    st.divider()

    # ------------------------- Reporte de pipeline ---------------------------
    with st.expander("Pipeline"):
        if oportunidades.empty:
            st.caption("No hay oportunidades para exportar.")
        else:
            reporte_pipeline = oportunidades[
                [
                    "id",
                    "cliente",
                    "contacto",
                    "tipo_cliente", "origen_lead",
                    "proyecto",
                    "categoria_ti",
                    "etapa",
                    "monto",
                    "probabilidad",
                    "valor_ponderado",
                    "trimestre",
                    "creado_en",
                    "actualizado_en",
                ]
            ].rename(
                columns={
                    "id": "ID",
                    "cliente": "Cliente",
                    "contacto": "Contacto",
                    "tipo_cliente": "Tipo de cuenta",
                    "origen_lead": "Origen del lead",
                    "proyecto": "Proyecto",
                    "categoria_ti": "Línea de solución TI",
                    "etapa": "Etapa",
                    "monto": "Monto USD",
                    "probabilidad": "Probabilidad %",
                    "valor_ponderado": "Valor ponderado USD",
                    "trimestre": "Trimestre de cierre (Q)",
                    "creado_en": "Creado",
                    "actualizado_en": "Actualizado",
                }
            )
            tables["Pipeline"]=reporte_pipeline
            st.dataframe(reporte_pipeline.head(10), hide_index=True, **ANCHO)
            st.download_button(
                "Descargar pipeline (CSV)",
                data=csv_bytes(reporte_pipeline),
                file_name=f"crm_pipeline_{sello}.csv",
                mime="text/csv",
                type="primary",
            )

    st.divider()

    # ------------------------- Reporte de bitácora ---------------------------
    with st.expander("Bitácora"):
        if seguimientos.empty:
            st.caption("No hay actividades para exportar.")
        else:
            reporte_bitacora = seguimientos[["id", "fecha", "cliente", "origen_lead", "referencia", "contacto", "proyecto", "categoria", "accion", "notas", "creado_en"]].rename(
                columns={
                    "id": "ID",
                    "fecha": "Fecha",
                    "cliente": "Cliente",
                    "origen_lead": "Origen",
                    "referencia": "Referencia",
                    "contacto": "Contacto",
                    "proyecto": "Proyecto",
                    "categoria": "Categoría",
                    "accion": "Acción",
                    "notas": "Notas",
                    "creado_en": "Registrado",
                }
            )
            tables["Bitácora"]=reporte_bitacora
            st.dataframe(reporte_bitacora.head(10), hide_index=True, **ANCHO)
            st.download_button(
                "Descargar bitácora (CSV)",
                data=csv_bytes(reporte_bitacora),
                file_name=f"crm_bitacora_{sello}.csv",
                mime="text/csv",
                type="primary",
            )

    st.divider()

    # -------------------------- Reporte de tareas ----------------------------
    with st.expander("Tareas"):
        if tareas.empty:
            st.caption("No hay tareas para exportar.")
        else:
            reporte_tareas = tareas[
                ["id", "cliente", "contacto", "proyecto", "tarea", "fecha_limite", "prioridad", "estado", "situacion", "dias_restantes"]
            ].rename(
                columns={
                    "id": "ID",
                    "cliente": "Cliente",
                    "contacto": "Contacto",
                    "proyecto": "Proyecto",
                    "tarea": "Tarea",
                    "fecha_limite": "Fecha límite",
                    "prioridad": "Prioridad",
                    "estado": "Estado",
                    "situacion": "Situación",
                    "dias_restantes": "Días restantes",
                }
            )
            tables["Tareas"]=reporte_tareas
            st.dataframe(reporte_tareas.head(10), hide_index=True, **ANCHO)
            st.download_button(
                "Descargar tareas (CSV)",
                data=csv_bytes(reporte_tareas),
                file_name=f"crm_tareas_{sello}.csv",
                mime="text/csv",
                type="primary",
            )

    st.divider()

    # ------------------------- Resúmenes ejecutivos --------------------------
    with st.expander("Resumen ejecutivo"):
        if oportunidades.empty:
            st.caption("No hay datos suficientes para generar el resumen.")
        else:
            resumen = (
                oportunidades.groupby("etapa")
                .agg(
                    Oportunidades=("id", "count"),
                    Monto_USD=("monto", "sum"),
                    Valor_ponderado_USD=("valor_ponderado", "sum"),
                )
                .reindex(ETAPAS)
                .fillna(0)
                .reset_index()
                .rename(columns={"etapa": "Etapa"})
            )
            tables["Resumen ejecutivo"]=resumen
            st.dataframe(resumen, hide_index=True, **ANCHO)
            st.download_button(
                "Descargar resumen por etapa (CSV)",
                data=csv_bytes(resumen),
                file_name=f"crm_resumen_etapas_{sello}.csv",
                mime="text/csv",
            )

            st.markdown("##### Resumen ejecutivo por línea de solución TI")
            resumen_cat = (
                oportunidades.groupby("categoria_ti")
                .agg(
                    Oportunidades=("id", "count"),
                    Monto_USD=("monto", "sum"),
                    Valor_ponderado_USD=("valor_ponderado", "sum"),
                )
                .reindex(CATEGORIAS_TI)
                .fillna(0)
                .reset_index()
                .rename(columns={"categoria_ti": "Línea de solución TI"})
            )
            tables["Soluciones"]=resumen_cat
            st.dataframe(resumen_cat, hide_index=True, **ANCHO)
            st.download_button(
                "Descargar resumen por categoría (CSV)",
                data=csv_bytes(resumen_cat),
                file_name=f"crm_resumen_lineas_ti_{sello}.csv",
                mime="text/csv",
            )

            st.markdown("##### Proyección por trimestre (Q)")
            proyeccion_q = tabla_proyeccion_q(oportunidades)[
                ["Trimestre", "Oportunidades abiertas", "Pipeline", "Pronóstico ponderado", "Ganado"]
            ].rename(
                columns={
                    "Pipeline": "Pipeline USD",
                    "Pronóstico ponderado": "Pronóstico ponderado USD",
                    "Ganado": "Ganado USD",
                }
            )
            tables["Proyección"]=proyeccion_q
            st.dataframe(proyeccion_q, hide_index=True, **ANCHO)
            st.download_button(
                "Descargar proyección por Q (CSV)",
                data=csv_bytes(proyeccion_q),
                file_name=f"crm_proyeccion_q_{sello}.csv",
                mime="text/csv",
            )

    with report_slot:studio.exports(tables)

__all__ = ['VISTAS_CLIENTES', '_al_cambiar_etapa_dialogo', '_clientes_directorio', '_clientes_ficha', '_clientes_nuevo', '_gestionar_contactos_lead', '_gestionar_oportunidades_cliente', 'abrir_editor_oportunidad', 'aviso_cambios', 'confirmar_eliminaciones', 'contenido_editar_oportunidad', 'limpiar_estado_dialogo', 'navegar_a_ficha', 'rango_periodo', 'tarjeta_kanban', 'vista_bitacora', 'vista_clientes', 'vista_dashboard', 'vista_exportacion', 'vista_pipeline', 'vista_tareas']
