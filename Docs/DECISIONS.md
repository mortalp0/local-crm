# Decisiones de diseño

[Volver al proyecto](../README.md) · [Historial](CHANGELOG.md) · [Arquitectura](ARCHITECTURE.md)

## Del Excel al seguimiento por cuenta

En una hoja podía anotar el resultado de una llamada. Al retomar una venta, me interesaba saber con quién había hablado, para qué proyecto y qué había quedado pendiente. Esas preguntas guiaron el diseño de la ficha de cliente, el tablero y la agenda.

| Problema | Qué elegí y por qué | Cuándo |
|---|---|---|
| Un contacto podía aparecer en más de un lugar. | Separé contactos y cuentas para mantener los datos de la persona en una sola ficha. | v2.5 |
| Editar directamente en una tabla hacía menos evidente qué registro iba a cambiar. | Separé la consulta de las acciones de alta, edición y eliminación. Las bajas piden confirmación. | v2.7 |
| Quería comparar etapas y ver cuánto dinero estaba en juego. | Organicé el tablero por etapa, con cantidad e importe por columna. Los cierres se muestran a petición para reservar espacio a las ventas abiertas. | v3.1 |
| Una llamada de seguimiento podía quedar registrada dos veces. | Completar una tarea crea una actividad en la misma transacción. Si la reabro y vuelvo a completarla, conservo el primer registro. | v3.1 |
| El contacto principal de una cuenta no siempre era el destinatario de una tarea. | Incorporé primero el contacto específico y después el proyecto en agenda y bitácora. Los vínculos son opcionales para conservar el historial anterior. | v3.2.0–v3.4.0 |
| Algunas consultas llegaban antes de conocer a la persona. | Permití registrar origen y referencia sin inventar un cliente. Puedo vincular la consulta cuando identifico la cuenta. | v3.5.0 |
| El canal de comunicación no explicaba el propósito del trabajo. | Separé acción, origen y categoría. Una llamada puede ser de prospección o seguimiento. Las correcciones manuales de categoría se conservan. | v3.6.0–v3.7.0 |
| Volver de una ficha interrumpía la búsqueda. | Reemplacé la paginación del directorio por una lista continua que conserva los filtros. | v3.7.2 |

## Registro técnico del MVP

Estos identificadores corresponden al registro de decisiones del desarrollo interno. La columna de alcance aclara qué se mantiene en la edición pública.

| ID | Decisión y motivo | Alcance |
|---|---|---|
| D-001 | Streamlit y SQLite permitieron construir una herramienta para una estación de trabajo sin administrar un servidor compartido. | Adoptada. Uso individual en localhost. |
| D-002 | Separar la base de los archivos de código permite actualizar la interfaz sin sustituir los registros. | Adoptada. La edición pública crea `Datos/crm.db`. |
| D-003 | Mantener `app.py` como entrada durante la modularización evitó cambiar el comando habitual de arranque. | Adoptada en v2.8. |
| D-004 | Asignar una conexión SQLite por sesión evita compartir una conexión mutable. | Adoptada. SQLite serializa las escrituras. No habilita colaboración simultánea. |
| D-005 | Limitar el tamaño de las importaciones y la expansión de XLSX reduce el consumo de memoria. | Adoptada. 20 MB por archivo y 40 MB acumulados en el diseño del importador. |
| D-006 | El cifrado de la aplicación exige resolver gestión de claves, migración y recuperación. | Pendiente. El almacenamiento local depende de los permisos y el cifrado del dispositivo. |
| D-007 | Posponer propietarios por registro y roles hasta definir cómo se asignan las cuentas. | Pendiente para una eventual versión multiusuario. |
| D-008 | Comparar integridad y registros antes de retirar una base anterior. | Criterio histórico para migraciones. La distribución pública se inicia vacía. |

## Publicación para el portafolio

En v3.8.0 separé la marca y las categorías en un archivo de configuración para que otras personas pudieran adaptar la aplicación. Para la demo elegí una copia en memoria por pestaña. Dos visitantes pueden probar el mismo caso sin interferir entre sí. A cambio, los cambios se pierden al recargar y la demo no ejecuta las operaciones de SQLite.

[Probar el caso en el navegador](https://rawcdn.githack.com/mortalp0/local-crm/00876ed5c6d20ebd2182f81946eb94b99fed0393/index.html) · [Comparar las dos ediciones](ARCHITECTURE.md)
