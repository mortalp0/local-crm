# De Excel al primer diseño de CRM Local

**Ing. Manuel Eduardo Pabón Rodrigo** · Solidem · Corte documental del 30 de diciembre de 2026

[Volver al README](../README.md) · [Historial desde v2.4](CHANGELOG.md) · [Decisiones de diseño](DECISIONS.md)

La pregunta que mejor resume el proyecto es qué pasa cuando una misma empresa pide dos cotizaciones. Si anoto «llamar el viernes» junto al nombre de la empresa, al volver a la hoja todavía tengo que averiguar a quién llamar y sobre cuál propuesta. En el CRM puedo asociar la tarea con una cuenta, una persona y un proyecto, y conservar la conversación en la bitácora.

Este recorrido combina tres fuentes. Las notas recuperadas de conversaciones con Claude describen **solicitudes**. El historial interno registra **cambios desde v2.4**. El código y las pruebas permiten **comprobar el estado de v3.9.0**. Faltan las fechas exactas de las dos primeras propuestas y los archivos de esas iteraciones. Las etiquetas v1.0 y v2.0 se conservan como nombres de trabajo.

## Antes del CRM

| Periodo | Herramienta o propuesta | Pregunta que buscaba responder |
|---|---|---|
| Tercer y cuarto trimestre de 2026 | Hoja de visitas y mensajes. El 2 de noviembre se acotó a visitas. | ¿Cómo simplificar la captura y medir la efectividad de las visitas? |
| 2 de noviembre de 2026 | Hoja de prospectos de redes sociales con fecha, empresa, contacto, red, campaña, solución, origen, etapa y monto estimado. | ¿Qué campañas generan oportunidades y cuánto podrían valer? |
| Noviembre de 2026 | Propuesta de bitácora SDR en un único HTML sin conexión, con almacenamiento local, CSV, respaldo JSON y métricas mensuales y trimestrales. | ¿Cómo comparar la actividad diaria con una meta de 15 registros? |

Son antecedentes de trabajo comercial. Las notas no acreditan que se importaran esas hojas ni que el CRM reutilizara código de la bitácora SDR.

## v1.0 · Una cuenta y sus conversaciones

Quería una aplicación local en un único `app.py`. El diseño pedía Python, Streamlit y el módulo nativo `sqlite3`, con creación automática de tablas. Para mantener la interfaz sencilla propuse métricas, tablas, selectores, pestañas y formularios nativos de Streamlit.

| Tabla propuesta | Información que debía conservar |
|---|---|
| `clientes` | Empresa, contacto, correo, teléfono y tipo de cuenta (Prospecto, Cliente o Aliado). |
| `oportunidades` | Cuenta, proyecto, etapa, importe en MXN, probabilidad y fecha de cierre. |
| `seguimientos` | Cuenta, fecha y notas de la interacción. |

La barra lateral debía reunir cinco módulos. **Inicio** mostraría el valor del pipeline, los prospectos activos y la conversión. **Clientes** concentraría las cuentas. **Pipeline** permitiría filtrar por etapa. **Bitácora** conservaría los contactos comerciales. **Exportación** daría salida a CSV.

El recorrido solicitado era **Prospección → Visita técnica → Cotización → Negociación → Ganada o Perdida**. La edición de marca blanca usa *Diagnóstico* en la segunda etapa y expresa los importes en USD. Las notas no permiten fechar esos cambios.

## v2.0 · Saber qué sigue y cuándo hacerlo

El siguiente pedido incorporaba tareas con cuenta, descripción, fecha límite, estado y prioridad. La idea era abrir el CRM y distinguir los compromisos de hoy de los vencidos. El tablero propuesto usaría columnas de Streamlit con tarjetas de cliente, monto, probabilidad y controles para avanzar de etapa.

También pedí comparar el pipeline por línea de negocio. Las seis líneas originales eran ciberseguridad y firewalls, redes y Wi-Fi, CCTV y control de acceso, cableado e infraestructura, licenciamiento y software, y servicios y soporte. Se propusieron filtros en Inicio y Pipeline, una gráfica de ingresos por línea e indicadores de pendientes y vencimientos. Hoy las categorías se definen en [marca.toml](../marca.toml).

| Punto de diseño | Solicitud inicial | Edición pública v3.9.0 |
|---|---|---|
| Organización | Un archivo Python. | [app.py](../Local/app.py) conserva la entrada. La implementación se distribuye en el paquete [crm](../Local/crm/). |
| SQLite | Se propuso `WAL` con `synchronous=NORMAL` para reducir bloqueos. | [get_connection](../Local/crm/core.py) configura `DELETE`, `FULL`, claves foráneas y 30 segundos de espera. Se mantiene el uso individual. |
| Tablero | Tarjetas mediante `st.columns`. | [Componente de Streamlit](../Local/crm/ui/board.js) con columnas por etapa y confirmación de cambios en la aplicación local. |
| Bitácora | Tabla `seguimientos` asociada a una empresa. | `actividades` distingue acción, categoría, contacto y proyecto. También admite consultas sin identificar. |

No hay evidencia suficiente para afirmar que la combinación WAL/NORMAL llegó a utilizarse o que un fallo concreto motivó la configuración actual.

## Diciembre de 2026 · Una empresa, varios proyectos

Las notas describen dos dificultades. Para modificar un registro había que localizar una pestaña y editar texto. Además, hacía falta distinguir varios proyectos de una misma cuenta. La referencia `cliente_id` del primer diseño ya era compatible con varias oportunidades por empresa. Sin el código de aquella etapa no se puede atribuir el problema a una restricción de la base o a la interfaz.

| Necesidad | Evidencia posterior |
|---|---|
| Identificar el registro antes de editarlo. | v2.7 documenta acciones explícitas sobre contactos y proyectos. v3.7.0 incorpora controles por fila y v3.7.2 conserva los filtros al volver al directorio. |
| Separar las personas de la empresa. | v2.5 documenta la normalización de contactos. Hoy una cuenta admite varios contactos y como máximo uno principal. |
| Distinguir el proyecto de cada llamada. | v3.2.0 y v3.3.0 documentan el contacto en tareas y actividades. v3.4.0 incorpora el vínculo opcional con la oportunidad. |
| Conservar datos durante los cambios de esquema. | El código de migración de contactos incluye respaldo previo. No se presupone que toda migración histórica se ejecutara o tuviera copia. |

Las sugerencias recuperadas de Claude coinciden en varios puntos con funciones posteriores. Esa coincidencia no establece cuándo se adoptó cada idea ni quién propuso primero la solución.

## Qué se comprobó

En una base SQLite temporal inicializada con v3.9.0 se creó una cuenta de prueba con dos oportunidades distintas. La consulta por `cliente_id` devolvió las dos y `PRAGMA foreign_key_check` no devolvió incidencias. El [esquema actual](ARCHITECTURE.md#esquema-sqlite-de-v390) se obtuvo de esa inicialización, sin abrir una base comercial.

- [Integridad y migraciones](../Local/tests/test_crm.py) cubre la normalización de contactos, la conservación de cuentas sin contacto y la validación de oportunidades.
- [Agenda y bitácora](../Local/tests/test_agenda.py) comprueba los vínculos entre registros, el rechazo de proyectos de otra cuenta, la reapertura y la reversión de una operación fallida.
- [Edición en pantalla](../Local/tests/test_edicion_filas.py) comprueba la vuelta al directorio con filtros y la cancelación de una baja.

Las pruebas corresponden a la edición pública. Sigue sin constar qué pruebas se ejecutaron en v1.0 y v2.0, cuáles fueron las fechas de entrega o si existieron versiones intermedias antes de v2.4.
