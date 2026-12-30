# Versionado y comprobaciones

La versión se define en [config.py](../Local/crm/config.py). Desde v3.1 el proyecto distingue tres tipos de cambio.

- **Mayor** cuando cambia de forma incompatible el formato de datos o un flujo de trabajo.
- **Menor** cuando se incorpora una capacidad compatible.
- **Parche** cuando se corrige el comportamiento sin incorporar una función importante.

Los números históricos conservan la notación con la que se registraron. El [historial](CHANGELOG.md) documenta entregas, no cada edición de un archivo.

## Cómo reviso una entrega

1. Comparo los cambios con el comportamiento anterior. Reviso qué módulos leen o escriben los campos afectados, en especial los vínculos entre cuenta, proyecto, contacto y tarea.
2. Desde `Local`, ejecuto `python -B -m unittest discover -s tests`. Para migraciones, trabajo sobre una copia y comparo cantidades, relaciones e integridad antes y después.
3. Compruebo el recorrido desde una cuenta de prueba hasta una actividad y su seguimiento. Completo, reabro y vuelvo a completar una tarea para detectar duplicados.
4. Verifico los límites de importación, la exportación CSV y que datos, respaldos y archivos privados queden fuera del paquete. La restauración se ensaya en un directorio aislado con el servidor detenido.
5. Actualizo la versión y el historial si corresponde a una entrega. Distingo los cambios visibles, las migraciones y las limitaciones pendientes.

## Prueba reproducible de la demo

- Al abrir el tablero deben verse 12 oportunidades abiertas. Cambia **Diseño de catálogo** de Prospección a Ganada. El importe abierto debe bajar de USD 78,850 a USD 72,750.
- Completa una tarea. La bitácora pasa de 56 a 57 actividades. Reabre y vuelve a completar esa tarea. El total debe seguir en 57.
- Filtra los reportes por **Bruma Estudio** y descarga el CSV. Comprueba que contenga únicamente los proyectos de esa cuenta.
- Pulsa **Reiniciar** para recuperar los importes y las actividades originales.

## Pendientes del diseño local

Mantener pruebas de restauración periódicas y copias externas protegidas. Antes de plantear un uso compartido hay que definir propiedad de cuentas, permisos, concurrencia y recuperación. Estas necesidades siguen abiertas en el [registro de decisiones](DECISIONS.md).
