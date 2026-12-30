# CRM Local · v3.9.0

*Proyecto de Manuel Eduardo Pabón Rodrigo*

Desarrollé este CRM en Solidem y lo uso en mi flujo de trabajo personal para gestionar cuentas, oportunidades y seguimientos. **La versión que utilizo es de uso exclusivo de Solidem** y opera con una base de datos real de clientes.

En GitHub comparto dos formas de conocer el proyecto. La implementación interna y la base de clientes de Solidem permanecen privadas.

- **Versión general de marca blanca**. Se instala en tu equipo, inicia con una base vacía y permite adaptar la marca y las categorías a tu negocio.
- **Demo interactiva**. Permite probar los flujos principales en el navegador con los mismos datos ficticios de las capturas.

**[Probar la demo interactiva →](https://rawcdn.githack.com/mortalp0/local-crm/00876ed5c6d20ebd2182f81946eb94b99fed0393/index.html)** · [Decisiones de diseño](Docs/DECISIONS.md) · [Historial de versiones](Docs/CHANGELOG.md)

La demo abre en el navegador sin cuenta ni instalación. Si raw.githack muestra el aviso de contenido externo, pulsa **Open the page**. Usa solo datos ficticios. Los cambios quedan en tu pestaña y se descartan al recargar.

**Prueba en un minuto** · En el tablero, cambia *Diseño de catálogo* a *Ganada* y observa cómo cambian los importes. Después completa una tarea y busca el seguimiento en *Bitácora*. Pulsa **Reiniciar** para volver a la cartera de las capturas.

![Tablero de ventas con doce oportunidades agrupadas en prospección, diagnóstico, cotización y negociación](Docs/capturas/pipeline.png)

*Pipeline de ventas con datos ficticios. Cada columna muestra el número de oportunidades y su valor total en USD.*

## Por qué lo desarrollé

En Solidem llevábamos el seguimiento comercial en una hoja de Excel y no contábamos con un CRM. Al retomar una cuenta, necesitaba poder responder tres preguntas en un mismo lugar. ¿Qué habíamos acordado con el cliente? ¿En qué etapa estaba la oportunidad? ¿Qué me tocaba hacer después?

Quería organizar la información en mi propia computadora, siguiendo el modelo comercial y el flujo de trabajo que me enseñaron. Dividí la aplicación en módulos y diseñé una interfaz más visual para que fuera fácil pasar del panorama general de las ventas al detalle de una conversación.

Por ejemplo, después de enviar una cotización, registro en la bitácora con quién hablé, actualizo la etapa de la oportunidad y programo una llamada. Cuando retomo la cuenta, puedo consultar lo acordado y ver qué sigue.

La aplicación local está desarrollada en Python con Streamlit, SQLite y pandas. Cada instalación guarda sus datos en el equipo, sin sincronización automática entre computadoras.

## Recorrido por el CRM

Las capturas muestran una misma cartera ficticia de 14 cuentas. Abre cada sección para ver cómo se organiza el trabajo desde la primera consulta hasta el reporte de ventas.

<details>
<summary><strong>Inicio · ¿Qué necesita atención hoy?</strong></summary>

El panel reúne los indicadores de ventas y separa los seguimientos vencidos de los compromisos de hoy y de los próximos siete días.

![Resumen de ventas, pronóstico ponderado y agenda de seguimiento](Docs/capturas/inicio.png)

</details>

<details>
<summary><strong>Clientes · Consultar el historial de una cuenta</strong></summary>

Busca por empresa, contacto, correo o teléfono. El directorio resume los proyectos, las actividades y las tareas pendientes de cada cuenta. Pulsa su nombre para abrir la ficha.

![Directorio de clientes con filtros por tipo de cuenta y origen del contacto](Docs/capturas/clientes.png)

</details>

<details>
<summary><strong>Bitácora · Revisar la actividad comercial</strong></summary>

Filtra las interacciones por periodo, cliente o acción. En este ejemplo, el equipo registró 42 actividades con 14 clientes durante diciembre.

![Resumen mensual con gráficas de actividades por acción y por día](Docs/capturas/bitacora.png)

</details>

<details>
<summary><strong>Tareas · Programar el siguiente contacto</strong></summary>

La agenda vincula cada pendiente con su cuenta y oportunidad. Al completar una tarea, el CRM registra la actividad en la bitácora.

![Agenda con tareas vencidas, prioridades y fechas de seguimiento](Docs/capturas/tareas.png)

</details>

<details>
<summary><strong>Reportes · Preparar una revisión de ventas</strong></summary>

Descarga el libro completo de Excel o elige las columnas que necesitas y revisa una vista previa antes de exportar.

![Centro de reportes con selección de columnas y vista previa del directorio](Docs/capturas/exportar.png)

</details>

## Evolución del proyecto

[Del Excel al primer diseño del CRM](Docs/ORIGENES.md) cuenta cómo pasé de registrar visitas y prospectos a plantear una agenda vinculada con cada proyecto. Las dos primeras filas resumen solicitudes recuperadas de notas de desarrollo con Claude. El historial de cambios disponible empieza en v2.4.

| Etapa | Qué cambió |
|---|---|
| v1.0 · propuesta | Planteé un MVP en un solo archivo con cuentas, oportunidades, bitácora, indicadores y exportación CSV. |
| v2.0 · propuesta | Pedí un tablero Kanban, filtros por línea de negocio y alertas de tareas vencidas o para hoy. |
| v2.4–v2.10 | Pasé de una primera aplicación funcional a separar cuentas y contactos, modularizar el código y validar las importaciones. |
| v3.0–v3.1.1 | Reorganicé el tablero por etapas y conecté las tareas con la bitácora para evitar registros duplicados. |
| v3.2.0–v3.7.2 | Incorporé el contacto y proyecto de cada seguimiento, consultas sin identificar, clasificación de actividades y navegación continua por el directorio. |
| v3.8.0–v3.9.0 | Preparé la edición pública de marca blanca y una demo interactiva con la misma cartera ficticia de las capturas. |

- [Decisiones comerciales y técnicas](Docs/DECISIONS.md) explica qué problemas motivaron cada cambio y qué sigue pendiente.
- [Arquitectura](Docs/ARCHITECTURE.md) compara la aplicación local en Python y SQLite con la demo web en JavaScript. La demo cubre los flujos principales. El calendario, la importación, Excel y los respaldos pertenecen a la aplicación local.
- [Historial de versiones](Docs/CHANGELOG.md) reúne los hitos internos y las entregas públicas.
- [Versionado y pruebas](Docs/VERSIONING.md) incluye un caso reproducible para verificar la demo.

## Inicio rápido · aplicación local

Desde la raíz del proyecto con Python 3.12 en Windows, ejecuta en PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r Local/requirements.txt
cd Local
..\.venv\Scripts\python.exe -m streamlit run app.py
```

Abre la dirección local que indica Streamlit. Usa Ctrl+C para detener el servidor. Ejecuta siempre desde Local para cargar la configuración de red de ese directorio.

## Personalización

- Edita [marca.toml](marca.toml) y reinicia el servidor. El nombre aparece en la pestaña y en el encabezado. El subtítulo aparece en el menú lateral.
- Define las categorías antes de registrar oportunidades. Cambiar la lista no renombra los registros existentes. Conserva General como categoría predeterminada.
- Carga el logotipo en Configuración y ajusta su tamaño. Se guarda en la base local. En la misma sección puedes editar el catálogo de acciones.
- Los importes se expresan en USD. La interfaz incluye un tema propio y un modo oscuro.

## Datos y límites

La primera ejecución crea Datos/crm.db sin clientes. La aplicación es para uso individual en localhost, sin autenticación ni cifrado propio. Evita sesiones simultáneas y la sincronización de archivos con la base abierta.

Importación permite descargar plantillas y validar registros. Exportación genera Excel o CSV. Crea respaldos desde Configuración. Para restaurar, cierra el servidor y ejecuta `..\.venv\Scripts\python.exe respaldo.py` desde Local. Usa únicamente copias de confianza.

Git excluye bases, respaldos, exportaciones y secretos locales habituales. Revisa los archivos antes de publicar cualquier cambio.

## Pruebas

Desde Local ejecuta `..\.venv\Scripts\python.exe -B -m unittest discover -s tests`. Las pruebas cubren integridad, contactos, agenda, edición de registros y restauración.

[Historial](Docs/CHANGELOG.md) · [Desarrollo asistido](Docs/AI_DISCLOSURE.md)

## Licencia

[MIT](LICENSE) · © 2026 Manuel Eduardo Pabón Rodrigo
