# Historial de CRM Local

[Antecedentes de v1.0 y v2.0](ORIGENES.md) · [Esquema actual](ARCHITECTURE.md#esquema-sqlite-de-v390)

Las fechas de las dos primeras propuestas no se conservaron. El registro de cambios empieza en v2.4 como versión base. La primera entrada fechada es v2.5, del 9 de diciembre de 2026.

## v3.9.0 · 30 diciembre 2026

- Demo web con seis módulos, una cartera sintética y cambios en memoria por pestaña. El botón Reiniciar restaura la muestra.
- Incorporación al portafolio de las decisiones técnicas y comerciales, la arquitectura y la cronología de desarrollo.
- Sin cambios en el esquema de SQLite. La demo se distribuye de forma independiente.

## v3.8.0 · 30 diciembre 2026

- Primera edición pública con licencia MIT, marca configurable mediante TOML y categorías generales.
- La instalación nueva crea una base vacía. La galería del README utiliza datos de ejemplo.

## Antecedentes del desarrollo interno

Las versiones siguientes proceden del registro original de desarrollo. Son hitos documentados, no etiquetas ni lanzamientos publicados en GitHub. Se ordenaron por versión y se reunieron las dos entradas de v2.10. Las rutas y los procesos históricos pueden diferir de los actuales.

### v3.7.2 · 21 diciembre 2026

- El directorio muestra todas las cuentas en una lista continua. El nombre abre la ficha y los filtros se conservan al volver. Se retiraron la paginación y la tabla duplicada del directorio.

### v3.7.1 · 21 diciembre 2026

- Los botones de cada registro se alinean a la derecha y pasan debajo del texto en pantallas estrechas. El menú lateral se adapta al ancho de pantalla.
- Se ajustaron la separación de las columnas del Pipeline, el contraste de nombres y controles en modo oscuro y la posición de Guardar y Cancelar al cambiar categorías. Sin cambios en los datos.

### v3.7.0 · 21 diciembre 2026

- La etiqueta de cada actividad abre el cambio rápido de categoría. El lápiz abre la edición completa y la papelera pide confirmación.
- Los controles por registro también están en Clientes, Contactos, Proyectos, Pipeline, Tareas y el catálogo de acciones. Las tareas completadas se reabren desde la flecha de retorno.
- Las listas largas se dividen en páginas. Las tablas completas del directorio, las oportunidades y el historial siguen disponibles. Sin cambios en la base de datos.

### v3.6.0 · 21 diciembre 2026

- Bitácora registra la categoría de actividad por separado de la acción y del origen del lead. Al actualizar una base anterior se agrega la columna categoria y se clasifican las actividades una sola vez.
- Los nuevos registros, las tareas completadas y la importación usan las notas y la acción para clasificar. Si faltan indicios se asigna Sin clasificar. Las correcciones manuales se conservan.
- Historial y resumen permite consultar todo el periodo, filtrar por categoría, ver los totales y corregir registros por ID. Los reportes de Bitácora incluyen la categoría.

### v3.5.0 · 21 diciembre 2026

- Bitácora permite registrar un lead sin identificar con origen y referencia opcional sin crear cuentas ficticias. El contador diario distingue estas consultas de las actividades sin cliente. Cada consulta conserva su propio ID.
- El historial permite filtrar por origen y buscar referencias. El origen y la referencia aparecen en los reportes y se conservan al vincular la consulta a una cuenta. Para programar una tarea se requiere una cuenta.
- Al iniciar se agregan origen_consulta y referencia a actividades. Los registros anteriores sin cliente conservan su clasificación.

### v3.4.0 · 21 diciembre 2026

- Tareas y Bitácora permiten elegir y editar el proyecto de la cuenta. El vínculo se conserva al programar un seguimiento, reagendar y registrar la primera actividad de una tarea completada.
- El proyecto aparece en las tarjetas, el historial, el calendario y los reportes. La búsqueda también permite encontrar tareas y actividades por proyecto.
- Al iniciar se agrega el campo opcional oportunidad_id a tareas y actividades. Los registros anteriores quedan sin proyecto. Eliminar o trasladar una oportunidad a otra cuenta quita el vínculo y conserva las tareas y actividades.

### v3.3.0 · 21 diciembre 2026

- Al registrar o editar una actividad en Bitácora puedes elegir un contacto de la cuenta. Se propone el principal si existe. Las actividades internas y las cuentas sin contactos siguen disponibles.
- Programar un seguimiento conserva el contacto elegido en Nueva tarea. Los reportes CSV y Excel de Bitácora incluyen la columna Contacto. Se reutiliza el campo de la versión 3.2.0 sin migraciones adicionales.

### v3.2.0 · 21 diciembre 2026

- Nueva tarea y los dos editores permiten elegir un contacto de la cuenta. Agenda, calendario, búsquedas y el reporte de tareas muestran al destinatario. La primera actividad generada al completar la tarea conserva el contacto elegido.
- Al iniciar se agrega el campo opcional contacto_id a tareas y actividades. Los registros anteriores y aquellos cuyo contacto se elimine siguen mostrando el principal si existe.

### v3.1.1 · 21 diciembre 2026

- Agenda, Calendario, Inicio, Bitácora y la búsqueda muestran el contacto principal junto a la empresa. Si la empresa figura como N/A y hay un nombre, se muestra solo la persona.
- Pipeline usa el contacto del proyecto y, si falta, el principal de la cuenta. Sin migraciones ni cambios en los datos guardados.

### v3.1 · 18 diciembre 2026

- El Pipeline ahora se organiza únicamente por etapa, en columnas horizontales ordenadas según el proceso. Se eliminaron los límites de tarjetas y cada columna permite desplazamiento vertical.
- Los encabezados muestran cantidad y monto total por etapa, con colores propios. Las fichas compactas muestran proyecto, cliente, monto, probabilidad y trimestre; los cierres atrasados o sin trimestre tienen una marca visible.
- Se mantienen filtros, edición y cambio de etapa con confirmación. Las etapas Ganada y Perdida permanecen ocultas inicialmente y se muestran al activar el control de cierres.
- Se incorporó el origen del lead, con migración compatible, edición en la ficha, filtros en clientes y soporte en importaciones Excel.
- Completar una tarea registra su actividad en una transacción y evita duplicarla al reabrir y completar la misma tarea.
- Se añadieron pruebas de regresión para completar/reabrir tareas y para el origen del lead en edición e importación.

### v3.0 · 15 diciembre 2026

- Diseño adaptable, accesos rápidos y preferencias por sesión.
- Indicadores, gráficos locales, próximos compromisos y actividad.
- Apertura de fichas desde el directorio y Kanban con confirmación.
- Registro rápido, programación de seguimiento y calendario.
- Excel consolidado, filtros de reporte, respaldo verificado y restauración sin servidor activo.
- El motor de persistencia y las tablas de negocio se conservan.

### v2.10 · 15 diciembre 2026

- Se unificó la ejecución local y se separaron los directorios de código, datos y respaldos.
- Se incorporaron una interfaz adaptable, iconos y opciones de movimiento reducido.

### v2.9 — 2026-12-10

- Se simplificaron la sección «Acerca del proyecto» y los créditos visibles.

### v2.8 — 2026-12-10

- Se reorganizó la implementación en el paquete `crm/`; `app.py` queda como punto de entrada compatible.
- Cada sesión de Streamlit obtiene su propia conexión SQLite, evitando compartir una conexión mutable entre sesiones.
- Los nombres de respaldo incluyen mayor precisión temporal y sufijo aleatorio para evitar colisiones.
- Se limitaron las cargas de importación y la expansión de libros XLSX; se añadió `openpyxl` a dependencias.
- Se añadieron `ARCHITECTURE.md`, `TODO.md`, `PROMPT_LIBRARY.md` y `DECISIONS.md`, y se actualizó la puesta en marcha.
- La suite no se ejecutó durante este cambio.

### v2.7 — 2026-12-09

- Contactos y oportunidades ahora se agregan, editan y eliminan desde botones específicos en la ficha de la cuenta seleccionada.
- Para editar o eliminar se elige el registro en una lista; los cambios se capturan en formularios con validación y confirmación de bajas.
- La tabla del pipeline se convirtió en una lista de consulta con acciones para editar o eliminar la oportunidad seleccionada.
- Se conservaron los formularios y las protecciones de confirmación para clientes, actividades y tareas.
- Se añadieron pruebas de flujos CRUD para contactos, oportunidades, actividades y tareas.

### v2.6 — 2026-12-09

- Se añadió una nota breve de autoría, propósito y herramientas de apoyo.

### v2.5 — 2026-12-09

#### Interfaz

- Se reorganizó la navegación lateral en Comercial, Seguimiento y Datos y ajustes; el número de tareas pendientes aparece junto a su sección.
- El dashboard ahora destaca cuatro indicadores, muestra la agenda antes del análisis y ofrece acceso rápido a crear una tarea. Los indicadores secundarios quedan plegados.
- El directorio de clientes pasó a ser de consulta, con filtros agrupados y acceso a la ficha para editar.
- La ficha separa Resumen, Contactos, Proyectos y Actividad. Las cuentas sin datos de contacto muestran un mensaje neutral.
- Las etapas cerradas del Kanban quedan ocultas por defecto y aparecen en dos columnas separadas cuando se solicitan.
- Se afinó la jerarquía tipográfica, el espaciado de métricas y la presentación del menú.

#### Operación y datos

- La base activa offline se guarda en el perfil local de Windows; al iniciar se copia la base que estaba junto al código y se conserva el original.
- Se normalizaron los datos personales en `contactos` y se quitaron sus columnas duplicadas de `clientes`, con respaldo previo.
- Se añadieron protecciones SQLite para valores comerciales y vínculos de oportunidades con contactos.
- Se protegió la exportación CSV frente a fórmulas y la previsualización de SVG frente a contenido activo y referencias externas.
- Se agregaron pruebas automatizadas de migración, relaciones, valores inválidos, exportación, SVG y copiado local.

### v2.4 — versión base

Versión que estaba declarada en el código antes de iniciar este historial. Incluía dashboard, clientes y contactos, pipeline, bitácora, tareas, importación, exportación y configuración. No había un historial de cambios previo disponible.
