# MonSEO 0.4.0 · evidencia de aceptación local

El 15 de diciembre de 2026 se activó 0.4.0 en 127.0.0.1 con puerto 8766. La base v1 original tenía cero canales y cero tareas. La v2 conserva esos totales. Los proyectos, medios, trabajos y demás secciones de state.json coincidieron con la copia inmediatamente posterior al reinicio. Se comprobó el avance del heartbeat. Las pruebas que crean registros usaron almacenamiento temporal.

## Desglose completo de la brecha inicial

La [matriz original](MONSEO-OPERACION.md) asigna dos puntos indivisibles por condición. Se conservan las 26 condiciones pendientes por un total de 52 puntos. Se acreditan seis condiciones nuevas. Resultado de 48 + 12 = **60/100**. Quedan 40 puntos.

ID | Condición de aceptación | Evidencia o trabajo restante | Ganados
---|---|---|---:
01 | Cobertura de agentes | 41 perfiles equipados de 150. Faltan 109 | 0
02 | Auditoría integral CAPTIA | Faltan módulos externos y despliegues del resto de CAPTIA | 0
03 | Planes dinámicos adaptativos | Falta replanificación ante saturación | 0
04 | Benchmark competitivo remoto | Falta corpus autorizado de competidores | 0
05 | Validación semántica | Falta conjunto de referencia con etiquetas | 0
06 | Validación creativa audiovisual | Falta comparar recomendaciones con resultados reales | 0
07 | Transferencia ViralCine | Falta contrato identificado y prueba | 0
08 | Transferencia Studio | Chromium confirmó el ID en la línea de tiempo de Studio | 2
09 | Transferencia Recorder | Importación aislada de MP4, detección del origen, encolado, medición y memoria | 2
10 | Transferencia Clipper | Chromium confirmó el original en el selector de Clipper PRO | 2
11 | Transferencia Lab | Chromium confirmó el mismo ID en el selector de Lab | 2
12 | Despacho autorizado multiplataforma | Sin publicaciones ni escrituras remotas | 0
13 | Conciliación remota | Solo verificaciones locales guardadas en Publisher | 0
14 | Extracción oficial completa | Falta lectura directa autorizada de plataformas | 0
15 | A/B controlado | Falta asignación controlada y evaluación de incertidumbre | 0
16 | Agregación por campaña | test_calendar agrupa dos piezas por día, campaña y fuente y comprueba el total. No suma porcentajes ni alcance | 2
17 | Evaluación prospectiva | Falta medir recomendaciones futuras sobre cohortes | 0
18 | Trazabilidad de recomendaciones | Falta vincular cada recomendación con decisión y resultado | 0
19 | Retención | Falta ciclo de archivo y eliminación configurable | 0
20 | Salud específica en supervisor | El supervisor recupera el servidor, aún no detecta un trabajador bloqueado | 0
21 | Fallos prolongados | Falta prueba sostenida de recuperación | 0
22 | Interacción con cada control | Navegación y recorridos críticos cubiertos parcialmente | 0
23 | Accesibilidad | Falta prueba completa de teclado y lector de pantalla | 0
24 | Prueba móvil | Chromium táctil emulado a 390 × 844 abrió 26 vistas sin desbordamiento horizontal ni errores JS | 2
25 | Contabilidad de recursos | Faltan mediciones por misión de CPU, RAM y costes | 0
26 | Seguridad integral | Pendiente revisión completa de permisos y límites | 0

## Implementación y pruebas

- El [inventario](MONSEO-AGENTES.md) registra cinco asignaciones adicionales en 0.4.0. Hay 46 herramientas y 30 familias. La asignación parcial no recibe puntos.
- El radar procesó diez temas de US y diez de ES en una ejecución temporal. El cruce conservó ambas fuentes. La comparación temporal se ensayó con capturas controladas. La cuota permite una captura por país y tres globales cada cinco minutos.
- La lectura local de Publisher agrupó 40 tareas por plataforma y campaña. Había comprobaciones guardadas de 28 cargas y cinco tareas en revisión. La herramienta concilia por ID de campaña y plataforma del perfil. La ventana de comprobación incluye hasta 200 tareas. No valida cuentas en línea.
- Las transferencias abren el medio elegido. No disparan render, guardado de proyecto ni publicación. Clipper admite originales. La prueba de Recorder usa un video generado con FFmpeg, sin cámara ni micrófono.
- El servidor anterior carecía de cierre HTTP. Se comprobó dos veces la inactividad, se detuvo únicamente su proceso y el mismo supervisor lo relanzó. Existe una ventana entre la última comprobación y la detención. No se cambió la tarea programada. Las sesiones abiertas requieren recarga por rotación del token.
- El supervisor puede indicar estado degradado durante la prueba de servidor aislado al detectar dos procesos server.py. Comprobar que vuelva a operational al finalizar. No reiniciar por ese aviso temporal.

Desde tools/captia-local-v2 ejecutar en PowerShell con FFmpeg, FFprobe, Playwright y Chromium disponibles.

~~~powershell
python monseo_integration_check.py --suite
python monseo_browser_check.py --live-readonly
~~~

El primer comando ejecutó las 67 pruebas de CAPTIA Local sin omisiones en 56,192 segundos de unittest, además del recorrido Recorder. Usa una instancia desechable, incluido Studio. El segundo crea una misión en el entorno de ensayo y restringe la comprobación de 8766 a GET locales. Requiere un video original en la biblioteca. La verificación cubre el servidor local y sus integraciones, no las suites independientes web o PostgreSQL.
