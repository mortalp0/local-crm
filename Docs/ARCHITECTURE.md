# Arquitectura y alcance

[README](../README.md) · [Decisiones](DECISIONS.md) · [Historial](CHANGELOG.md)

## Dos formas de explorar el proyecto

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
