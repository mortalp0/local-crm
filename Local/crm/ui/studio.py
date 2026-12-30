"""Componentes de interacción compartidos. No modifican el esquema."""
import calendar, io, re, sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path
from urllib.parse import quote
import pandas as pd
import streamlit as st
from .. import core, config


def fila_acciones(clave, objeto, extra=None, bloquear_baja=False):
    """Reserva el texto flexible y agrupa los controles al final de la fila."""
    with st.container(horizontal=True, vertical_alignment="center", gap="small", key=f"fila_crm_{clave}"):
        cuerpo = st.container(width="stretch", gap=None)
        def boton(icono, ayuda, accion, bloqueado=False):
            return st.button("", icon=f":material/{icono}:", help=ayuda, type="tertiary",
                             key=f"{clave}_{accion}", disabled=bloqueado)
        accion = None
        if extra and boton(*extra, "extra"):
            accion = "extra"
        if boton("edit", f"Editar {objeto}", "editar"):
            accion = "editar"
        ayuda = "Esta acción tiene registros. Puedes desactivarla." if bloquear_baja else f"Eliminar {objeto}"
        if boton("delete", ayuda, "eliminar", bloquear_baja):
            accion = "eliminar"
    return cuerpo, accion


def pagina(df, clave, tamano=12):
    """Mantiene los controles de edición limitados a la página visible."""
    ids = tuple(df["id"])
    if st.session_state.get(clave + "_ids") != ids:
        st.session_state[clave + "_ids"] = ids
        st.session_state[clave] = 0
    if len(df) <= tamano:
        return df
    inicio = st.session_state.get(clave, 0)
    fin = min(inicio + tamano, len(df))
    with st.container(horizontal=True, vertical_alignment="center", key=f"paginas_crm_{clave}"):
        st.caption(f"{inicio + 1}–{fin} de {len(df)}", width="stretch")
        for delta, icono, ayuda, limite in [
            (-tamano, "chevron_left", "Página anterior", inicio == 0),
            (tamano, "chevron_right", "Página siguiente", fin == len(df)),
        ]:
            st.button("", key=f"{clave}_{icono}", icon=f":material/{icono}:", help=ayuda,
                      disabled=limite, on_click=st.session_state.update, args=({clave: inicio + delta},))
    return df.iloc[inicio:fin]

def etiqueta_lead(empresa, contacto):
    empresa = core._t(empresa)
    contacto = core._t(contacto)
    if not contacto or contacto.casefold() in ("n/a", empresa.casefold()):
        return empresa
    if not empresa or empresa.casefold() == "n/a":
        return contacto
    return f"{empresa} — {contacto}"

def con_proyecto(fila):
    return fila["cliente"] + (f" · {fila['proyecto']}" if fila["proyecto"] else "")


def con_contacto(df):
    """Combina los nombres solo para la vista, sin alterar los datos de exportación."""
    return df.assign(cliente=[etiqueta_lead(e, c) for e, c in zip(df.cliente, df.contacto)])

def go(section,tab=None,cid=None):
    s=st.session_state
    s['_nav_seccion']=section
    if section=='Gestión de Clientes':
        s['_nav_clientes']=(tab or 'Ficha del lead',cid)
    if tab and section in ('Pipeline de Ventas','Tareas y Recordatorios','Bitácora diaria'):
        s['_open_tab']=tab
        s['_account']=cid
    st.rerun()

def tabs(labels,name,default=None):
    target=st.session_state.pop('_open_tab',None)
    if target in labels:
        st.session_state[name]=target
    return st.tabs(labels,key=name,default=default or labels[0],on_change='rerun')

def index_for(mapping):
    cid=st.session_state.get('_account')
    return next((i for i,x in enumerate(mapping.values()) if cid and x==cid),0)

def quick(cid=None):
    with st.container(horizontal=True, gap='small', key="accesos_crm"):
        items=[('Cliente','person_add','Gestión de Clientes','Nuevo lead','N'),
               ('Oportunidad','add_chart','Pipeline de Ventas','Nueva oportunidad','O'),
               ('Actividad','edit_note','Bitácora diaria','Registro del día','B'),
               ('Tarea','add_task','Tareas y Recordatorios','Nueva tarea','T')]
        for label,icon,section,tab,k in items[bool(cid):]:
            if st.button(label,key='create_'+k,icon=f':material/{icon}:',shortcut='Alt+'+k,
                         type='primary' if label=='Actividad' else 'secondary',help='Crear · Alt+'+k):
                go(section,tab,cid)

def contact(row):
    phone=re.sub(r'\D','','' if pd.isna(row.telefono) else str(row.telefono))
    email='' if pd.isna(row.email) else str(row.email).strip()
    links=[]
    if len(phone)>=7:
        links.append(f'<a href="tel:{phone}">Llamar</a>')
        if len(phone)==10:phone='52'+phone
        links.append(f'<a href="https://wa.me/{phone}" target="_blank" rel="noopener noreferrer">WhatsApp</a>')
    if '@' in email:links.append(f'<a href="mailto:{quote(email,safe="@.")}">Correo</a>')
    if links:st.html('<div class="links">'+' · '.join(links)+'</div>')

@st.dialog('Buscar en el CRM', width='large')
def search(conn):
    q=st.text_input('Empresa, contacto, proyecto, tarea o nota',placeholder='Escribe parte del nombre…')
    if not q.strip():return
    found=0
    for kind,df,cols in [
        ('Cuenta',core.df_clientes(conn),['nombre_empresa','contacto','telefono','email']),
        ('Contacto',core.df_contactos(conn),['nombre','cliente','puesto','email']),
        ('Proyecto',con_contacto(core.df_oportunidades(conn)),['proyecto','cliente']),
        ('Tarea',con_contacto(core.df_tareas(conn)),['tarea','cliente','proyecto']),
        ('Actividad',con_contacto(core.df_actividades(conn)),['accion','cliente','referencia','origen_lead','proyecto','notas'])]:
        if df.empty:continue
        labels=df[cols].fillna('').astype(str).agg(' · '.join,axis=1)
        sub=df[labels.str.contains(q.strip(),case=False,regex=False)]
        if sub.empty:continue
        found+=len(sub)
        st.caption(f'{kind} · {len(sub)} coincidencias')
        for idx,row in sub.head(6).iterrows():
            cid=row['id'] if kind=='Cuenta' else row['cliente_id']
            if st.button(labels[idx][:110],key=f'search_{kind}_{idx}',icon=':material/arrow_outward:'):
                if pd.isna(cid):go('Bitácora diaria','Historial y resumen')
                go('Gestión de Clientes',cid=int(cid))
    if not found:st.info('Prueba con otro nombre o teléfono.')

def sidebar(conn):
    if st.button('Buscar en CRM',icon=':material/search:',shortcut='Ctrl+K',width='stretch'):
        search(conn)
    pending=core.df_tareas(conn)
    pending=pending[pending.estado=='Pendiente'].sort_values('_fecha')
    with st.popover(f'Pendientes · {len(pending)}',icon=':material/notifications:',width='stretch'):
        if pending.empty:st.caption('Tu agenda está al día.')
        for r in pending.head(5).itertuples():
            proyecto = f' · {r.proyecto}' if r.proyecto else ''
            st.text(f'{r.fecha_limite} · {etiqueta_lead(r.cliente, r.contacto)}{proyecto} · {r.tarea}')
        if st.button('Ver agenda'):go('Tareas y Recordatorios','Agenda')

def bars(df,height=320,color='#075A8B'):
    colors=color if isinstance(color,list) else [color]
    colors=[{'#8bb4d2':'#407ea4','#0098ad':'#008297'}.get(c,c) for c in colors]
    top=max(1,float(df.abs().max().max()))
    html='<div class="plot" tabindex="0" style="max-height:'+str(height)+'px">'
    for label,row in df.iterrows():
        for i,(name,value) in enumerate(row.items()):
            title=escape(str(label)) + (' · '+escape(str(name).split(' (')[0]) if len(row)>1 else '')
            num=f'${value:,.2f}' if 'USD' in str(name) else f'{value:,.0f}'
            html+=f'<div class="bar"><span>{title}</span><b>{num}</b><i><em style="width:{abs(value)*100/top:.3f}%;background:{colors[i%len(colors)]}"></em></i></div>'
    st.html(html+'</div>')

def timeline(df):
    for r in df.head(6).itertuples():
        title=escape(str(r.accion))+' · '+escape(str(r.cliente or 'Interna'))
        if r.origen_consulta:
            origen = 'Origen desconocido' if r.origen_consulta == 'Sin especificar' else r.origen_consulta
            title += ' · ' + escape(origen)
            if r.referencia:
                title += ' · ' + escape(r.referencia)
            title += f' · #{int(r.id)}'
        if r.proyecto:
            title += ' · ' + escape(r.proyecto)
        note=escape(str(r.notas or '')[:145])
        st.html(f'<div class="event"><small>{escape(str(r.fecha))} · {escape(r.categoria)}</small><b>{title}</b><div>{note}</div></div>')

def agenda(df):
    d=st.date_input('Fecha de referencia',key='calendar_date',format='DD/MM/YYYY')
    mode=st.segmented_control('Periodo',['Mes','Semana'],default='Mes',selection_mode='single')
    weeks=calendar.Calendar().monthdatescalendar(d.year,d.month)
    if mode=='Semana':weeks=[w for w in weeks if d in w]
    html='<div class="calendar">'+''.join('<b>'+n+'</b>' for n in ('Lun','Mar','Mié','Jue','Vie','Sáb','Dom'))
    for week in weeks:
        for day in week:
            rows=df[df['_fecha']==day]
            open_count=sum(rows.estado=='Pendiente')
            cls='today' if day==date.today() else 'outside' if day.month!=d.month else ''
            html+=f'<div class="{cls}">{day.day}'
            if len(rows):html+=f'<strong>{open_count} pend. · {len(rows)} total</strong>'
            html+='</div>'
    st.html(html+'</div>')
    sub=df[df['_fecha'].between(weeks[0][0],weeks[-1][-1])].sort_values('_fecha')
    if sub.empty:
        st.caption('No hay tareas en este periodo.')
    return sub

def excel(tables):
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill,Font
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    book=Workbook()
    book.remove(book.active)
    for name,df in tables.items():
        ws=book.create_sheet(name)
        ws.freeze_panes='B2'
        for i,values in enumerate([df.columns,*df.itertuples(index=False,name=None)],1):
            for j,x in enumerate(values,1):
                x=None if pd.isna(x) else x
                if isinstance(x,str):x=ILLEGAL_CHARACTERS_RE.sub('',x)
                c=ws.cell(i,j,x)
                if isinstance(x,str):c.data_type='s'
                if i==1:
                    c.fill=PatternFill('solid',fgColor='075A8B')
                    c.font=Font(color='FFFFFF',bold=True)
                    ws.column_dimensions[c.column_letter].width=24
        ws.auto_filter.ref=ws.dimensions
    buf=io.BytesIO()
    book.save(buf)
    return buf.getvalue()

def exports(tables):
    if not tables:return
    with st.expander('Excel consolidado y reporte personalizado',expanded=True):
        st.download_button('Descargar Excel completo',excel(tables),'crm_'+date.today().isoformat()+'.xlsx',
                           mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',icon=':material/download:',type='primary')
        name=st.selectbox('Personalizar reporte',list(tables))
        df=tables[name]
        fields=st.multiselect('Columnas · vacío incluye todas',df.columns.tolist(),key='fields_'+name,placeholder='Todas las columnas')
        dates=[x for x in df if any(k in x.lower() for k in ('fecha','límite','alta','creado'))]
        if dates and st.checkbox('Filtrar fechas',key='period_'+name):
            col=st.selectbox('Campo de fecha',dates)
            bounds=st.date_input('Periodo',(date.today().replace(day=1),date.today()))
            if len(bounds)!=2:return
            df=df[pd.to_datetime(df[col],errors='coerce').dt.date.between(*bounds)]
        view=df[fields] if fields else df
        st.caption(f'{len(view)} registros · {len(view.columns)} columnas')
        st.dataframe(view.head(10),hide_index=True)
        st.download_button('Descargar selección',excel({name:view}),name+'.xlsx',key='download_custom')

def backup(conn,folder):
    folder.mkdir(exist_ok=True)
    path=folder/('crm_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.db')
    with closing(sqlite3.connect(path)) as dest:
        conn.backup(dest)
        if dest.execute('pragma integrity_check').fetchall()!=[('ok',)] or dest.execute('pragma foreign_key_check').fetchall():
            raise ValueError('Respaldo sin validar')
    return path

def settings(conn):
    folder=config.DATA_DIR.parent/'Respaldos'
    st.subheader('Preferencias de la sesión')
    full=st.toggle("Usar ancho completo del logotipo configurado",value=st.session_state.get("full_logo",False))
    if full!=st.session_state.get("full_logo",False):
        st.session_state.full_logo=full
        st.rerun()
    compact=st.toggle('Vista compacta',value=st.session_state.get('dense',False))
    motion=st.toggle('Animaciones',value=st.session_state.get('motion',True))
    dark=st.toggle('Tema oscuro',value=st.session_state.get('night',False))
    if (compact,motion,dark)!=(st.session_state.get('dense',False),st.session_state.get('motion',True),st.session_state.get('night',False)):
        st.session_state.update(dense=compact,motion=motion,night=dark)
        st.rerun()
    st.subheader('Datos y respaldos')
    st.caption('Datos/crm.db · uso local · una sesión a la vez')
    if st.button('Verificar integridad'):
        ok=conn.execute('pragma integrity_check').fetchone()[0]=='ok' and not conn.execute('pragma foreign_key_check').fetchall()
        if ok:st.success('Integridad y relaciones correctas.')
        else:st.error('Revisa la base antes de continuar.')
    if st.button('Crear respaldo verificado',icon=':material/save:'):
        try:st.success(backup(conn,folder).name)
        except (OSError,sqlite3.Error,ValueError) as exc:st.error(str(exc))
    files=sorted(folder.glob('*.db'),key=lambda p:p.stat().st_mtime,reverse=True)
    if files:st.caption('Último archivo en Respaldos · '+files[0].name)
    st.info('Para restaurar, cierra el servidor y ejecuta Restaurar.bat en la carpeta principal. Se conserva una copia previa.')
@st.dialog('Confirmar cambio de etapa')
def confirm_stage(conn,oid,origin,target,title):
    st.text(title)
    st.write(f'{origin} → **{target}**')
    st.caption('Se aplicará la probabilidad sugerida para la nueva etapa.')
    if target=="Ganada":st.caption("El cierre se registrará en el trimestre actual.")
    a,b=st.columns(2)
    if a.button('Confirmar cambio',type='primary',key='confirm_stage'):
        fresh=core.df_oportunidades(conn)
        if not ((fresh.id==oid)&(fresh.etapa==origin)).any():
            st.error('La operación cambió. Actualiza la pantalla.')
            return
        core.mover_etapa(conn,oid,target)
        st.session_state.flash={'tipo':'success','mensaje':f'Oportunidad {oid} · {target}'}
        st.rerun()
    if b.button('Cancelar',key='cancel_stage'):st.rerun()

def board(conn,df,closed,editor,eliminar):
    here=Path(__file__).parent
    widget=st.components.v2.component('crm_board',
        html='<div class="board"></div>',js=(here/'board.js').read_text('utf8'),
        css=(here/'board.css').read_text('utf8'))
    lanes=[]
    allowed={}
    stages=config.ETAPAS if closed else config.ETAPAS_ABIERTAS
    trimestre_actual=core.q_actual()
    for grupo in stages:
        sub=df[df.etapa==grupo].sort_values('monto',ascending=False)
        items=[]
        sub=sub[sub.etapa.isin(stages)]
        for r in sub.itertuples():
            allowed[int(r.id)]=r
            items.append(dict(id=int(r.id),title=str(r.proyecto),amount=f'${r.monto:,.2f}',client=etiqueta_lead(r.cliente, r.contacto),
                              category=str(r.categoria_ti),stage=str(r.etapa),prob=int(r.probabilidad),quarter=str(r.trimestre or 'Sin trimestre'),
                              alerta=bool(r.etapa in config.ETAPAS_ABIERTAS and (not core.q_valido(r.trimestre_cierre) or r.trimestre_cierre<trimestre_actual))))
        lanes.append(dict(name=grupo,total=f'${sub.monto.sum():,.2f}',count=len(sub),items=items))
    st.caption('Cada columna muestra oportunidades, monto total y etapa. Desplázate horizontalmente entre etapas y verticalmente dentro de cada columna.')
    res=widget(key='crm_kanban',data=dict(lanes=lanes,stages=stages,colors=config.COLOR_ETAPA,dark=st.session_state.get('night',False),
               dense=st.session_state.get('dense',False),motion=st.session_state.get('motion',True),byStage=True),on_action_change=lambda:None)
    action=res.action
    if not isinstance(action,dict) or not isinstance(action.get('id'),int) or action['id'] not in allowed:return
    r=allowed[action['id']]
    if action.get('edit'):editor(conn,int(r.id))
    elif action.get('delete'):eliminar(conn,int(r.id),f"{r.proyecto} · {r.cliente}")
    elif action.get('stage') in config.ETAPAS and action['stage']!=r.etapa:
        confirm_stage(conn,int(r.id),r.etapa,action['stage'],str(r.proyecto))



