# Arquitectura y alcance

[README](../README.md) · [Decisiones](DECISIONS.md) · [Historial](CHANGELOG.md)

## Alcance de la edición pública

La implementación de uso exclusivo de Solidem forma parte de mi flujo de trabajo personal y opera con la base de clientes de la empresa. Esa instalación y sus registros permanecen privados. La arquitectura descrita aquí corresponde a las dos variantes que comparto en GitHub. Ninguna se conecta a la base interna de Solidem.

| | Aplicación local | [Demo web](https://rawcdn.githack.com/mortalp0/local-crm/00876ed5c6d20ebd2182f81946eb94b99fed0393/index.html) |
|---|---|---|
| Ejecución | Python y Streamlit en localhost | HTML, CSS y JavaScript en GitHub Pages |
| Estado | SQLite en el equipo | Copia en memoria por pestaña |
| Inicio | Base vacía en una instalación nueva | 14 cuentas, 14 oportunidades, 56 actividades y 10 tareas ficticias |
| Seguimiento | Agenda, calendario, bitácora y relaciones persistentes | Agenda, altas, cambios de etapa, actividades y reapertura de tareas |
| Datos | Importación, Excel, CSV, respaldos y restauración | CSV de oportunidades filtradas y reinicio de la muestra |
| Personalización | Marca, logotipo, preferencias y catálogos | Marca de ejemplo y fecha fija del 30 de diciembre de 2026 |

## Aplicación local

```mermaid
flowchart TD
    A[Local/app.py] --> B[crm/main.py]
    B --> C[admin.py · navegación y marca]
    B --> D[ui · vistas y tablero]
    B --> E[imports.py · validación y carga]
    D --> F[core.py · reglas y persistencia]
    E --> F
    C --> F
    F --> G[(Datos/crm.db)]
    G --> H[respaldo.py · restauración fuera de línea]
```

- [Configuración](../Local/crm/config.py) lee la marca, las categorías y la versión. [main.py](../Local/crm/main.py) abre la conexión de la sesión, prepara el esquema y despacha la vista.
- [views.py](../Local/crm/ui/views.py) organiza las pantallas. [studio.py](../Local/crm/ui/studio.py) reúne controles, agenda, búsqueda y reportes. El [tablero](../Local/crm/ui/board.js) comunica la oportunidad y la etapa elegidas a Python para validarlas antes de confirmar el cambio.
- [core.py](../Local/crm/core.py) contiene las reglas de negocio, migraciones y acceso a SQLite. [imports.py](../Local/crm/imports.py) valida y procesa cargas. [respaldo.py](../Local/respaldo.py) verifica la copia y las relaciones al restaurar con el servidor cerrado.

### Ejemplo de integridad

Una cuenta puede tener varios contactos y proyectos. Una tarea puede referirse a uno de cada uno. Al completar la tarea, la aplicación actualiza el estado y registra la actividad en una sola transacción. Si se reabre, el historial conserva el primer evento. Al eliminar el proyecto se preservan las tareas y actividades sin ese vínculo. Las [pruebas](../Local/tests/) cubren la persistencia y los flujos de edición.

## Demo web

[app.js](../demo/app.js) carga [data.json](../demo/data.json), una selección de campos del conjunto sintético usado en las capturas. Cada carga crea una copia independiente. Los formularios modifican esa copia y el CSV se genera en el navegador. La demo no conecta con la base local ni envía los registros introducidos a una API.

El pronóstico suma el importe de cada oportunidad abierta multiplicado por su probabilidad. La muestra arranca con USD 78,850 en 12 oportunidades abiertas, USD 38,335 ponderados y USD 11,900 ganados. Al cambiar de etapa se aplica la probabilidad sugerida de la etapa de destino.

Para probar la demo en desarrollo, ejecuta `python -m http.server 8000 --bind 127.0.0.1 --directory demo` desde la raíz y abre [localhost:8000](http://localhost:8000). GitHub Pages está configurado para publicar únicamente el contenido de `demo/` desde la raíz de la rama `gh-pages`. Actualizar `main` por sí solo no actualiza esa rama.

## Esquema SQLite de v3.9.0

El punto de entrada delega la creación y la actualización de las tablas en [core.init_db](../Local/crm/core.py). Esta lista refleja las columnas obtenidas con `PRAGMA table_info` después de inicializar una base vacía. Incluye los campos añadidos durante las migraciones.

| Tabla | Columnas |
|---|---|
| `clientes` | `id`, `nombre_empresa`, `tipo`, `creado_en`, `origen_lead` |
| `contactos` | `id`, `cliente_id`, `nombre`, `puesto`, `email`, `telefono`, `principal`, `creado_en` |
| `oportunidades` | `id`, `cliente_id`, `proyecto`, `categoria_ti`, `etapa`, `monto`, `probabilidad`, `fecha_cierre`, `creado_en`, `actualizado_en`, `contacto_id`, `trimestre_cierre` |
| `tareas` | `id`, `cliente_id`, `tarea`, `fecha_limite`, `estado`, `prioridad`, `creado_en`, `actualizado_en`, `contacto_id`, `oportunidad_id` |
| `actividades` | `id`, `fecha`, `cliente_id`, `accion_id`, `notas`, `creado_en`, `actualizado_en`, `contacto_id`, `oportunidad_id`, `origen_consulta`, `referencia`, `categoria` |
| `tarea_actividad` | `tarea_id`, `actividad_id` |
| `catalogo_acciones` | `id`, `nombre`, `activa`, `orden`, `creado_en` |
| `configuracion` | `clave`, `valor`, `binario`, `actualizado_en` |

```mermaid
erDiagram
    clientes ||--o{ contactos : agrupa
    clientes ||--o{ oportunidades : tiene
    clientes ||--o{ tareas : requiere
    clientes o|--o{ actividades : registra
    contactos o|--o{ oportunidades : participa
    contactos o|--o{ tareas : recibe
    contactos o|--o{ actividades : participa
    oportunidades o|--o{ tareas : contextualiza
    oportunidades o|--o{ actividades : contextualiza
    catalogo_acciones ||--o{ actividades : clasifica
    tareas ||--o| tarea_actividad : origina
    actividades ||--o| tarea_actividad : enlaza
```

La tabla de configuración es independiente. En `tarea_actividad`, la clave primaria sobre la tarea y la unicidad de la actividad impiden que la misma tarea tenga dos registros de finalización vinculados.

[Comparar con las tres tablas propuestas en v1.0](ORIGENES.md)
