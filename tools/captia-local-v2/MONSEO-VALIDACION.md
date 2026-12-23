## 2026-12-16 · producción 64/100 · candidato local 72/100

El GET de estado y HTML confirmó 0.5.0 en 8766 (PID 7644) y 0.6.0-rc1 en 8767 (PID 1492 durante el ensayo). Solo el segundo sirvió reprioritize. El cálculo conserva los 64 puntos históricos de CAPTIA integrado. La vista previa independiente no reproduce las integraciones multimedia.

Desde tools/monseo_candidate se verificaron los cambios de ubicación y las dos condiciones nuevas.

| ID | Evidencia | Puntos sobre producción |
|---|---|---|
| 03 | test_monseo.TestEngine.test_overflow y test_replan pasaron tras separar módulos | 2 |
| 05 | monseo_eval.py reprodujo 36/40 y 16/20 en los conjuntos propios | 2 |
| 19 | test_retention.py y ejecución de schedule con política temporal. Archivo, conservación, purga, plazo inválido y tareas preservadas | 2 |
| 21 | recovery_check.py mantuvo un bloqueo de escritura 130 s, 10 errores, recuperación en 130,87 s totales, tres resultados únicos, un intento por tarea e integridad correcta | 2 |

La retención afecta únicamente a memory. Se activa con runtime/retention.json y dos enteros positivos, por ejemplo `{"active_days":30,"archive_days":90}`. El segundo plazo comienza al archivar. Revisión horaria. Desactivada por defecto.

Para probar usar `python -I -B preview.py` solo mientras WAB LAN esté libre. Cerrar con Ctrl+C antes de activar WAB. El supervisor permanente sigue lanzando server.py, que verifica monseo_stable.lock antes de abrir datos. No usar el modo live-readonly del recorrido multimedia para evaluar el candidato aislado.

`python -B prepare_release.py` prepara upgrade y rollback en releases y comprueba ambas bases desde una copia SQLite consistente. Ensayo f9534cbaba714bf7a0e5a80ea1dd96c2 con cero canales. No instala. Antes de promover se requiere validar CAPTIA integrado, comprobar inactividad, detener de forma controlada supervisor y servicio y regenerar el paquete en frío. Instalar únicamente archivos del manifiesto y el manifiesto al final. Conservar la base real. Para revertir antes de reabrir escrituras, recuperar los archivos de rollback y la base del corte en frío si hubo migración. Tras nuevas escrituras conciliar primero. Nunca instalar runtime ni una copia de ensayo.

Quedan 14 condiciones. Trabajo local pendiente en 01 (especialidades), 18 (historial de decisiones y resultados), 22 (todos los controles), 23 (teclado y lector), 25 (recursos y costes por misión concurrente) y 26 (auditoría integral, solo se verificaron tres rechazos HTTP). Se necesita acceso a despliegues y permisos para 02, corpus autorizado para 04, observaciones reales para 06, 15 y 17, y autorización y acceso oficial para 12, 13 y 14. Los protocolos de 15 y 17 ya existen, sin exposición acreditada.

## Fase 4 · candidato sin activar · 16 condiciones pendientes

Servicio 0.5.0 en 8766 con 64/100. Candidato aislado con 68/100 en la rúbrica local por 03 y 05. Faltan 01, 18, 04, 06, 14, 17, 12, 13, 15, 19, 02, 21, 22, 23, 25 y 26. Ninguna fase cerrada. No fusionar ni instalar los commits intermedios por separado.

El servicio carga el HTML en cada petición. Durante el desarrollo pudo mostrar controles incompatibles. Se restituyó monseo.html de 019c2f4 y se comprobó que el servicio sano ya no entrega reprioritize. El motor candidato requiere monseo_candidate.html, monseo_studies.py y monseo_ab.py además de los componentes previos. Un reinicio desde este directorio puede cargar el candidato. No se hizo una activación ni se verificó compatibilidad con main.

Desde tools/captia-local-v2 ejecutar los seis casos de fase 1 junto con test_monseo_studies y test_monseo.TestEngine.test_parallel. Pasaron 10 pruebas. python monseo_browser_check.py --keyboard verificó en Chromium aislado etiqueta del perfil, navegación con Enter, foco en encabezado, Tab, selección de ranking, creación de un paso y cambio visible de prioridad. No cubre todos los controles ni un lector de pantalla.

python monseo_measure.py requiere psutil. Una ejecución local en base temporal midió 78,125 ms de CPU de proceso, 81,8033 ms transcurridos y RSS de 30 253 056 a 30 466 048 bytes entre pasos. Ranking, brief y SEO sin coste de API. No mide picos entre muestras, energía ni costes por misión concurrente. Sin acreditación. Quedan pendientes la auditoría de despliegues y permisos, revisión integral de seguridad y recuperación prolongada.

## Fase 3 · trabajo parcial · 68/100 locales

15 · POST local /api/monseo/assign recibe channel, hypothesis, origin, days y pairs con 2 a 16 pares de reservas de igual fecha por par. Devuelve asignación aleatoria A/B persistente. evaluate informa diferencias pareadas, error estándar y valor p bilateral por enumeración de signos bajo la hipótesis nula de ausencia de efecto. Solo interpreta la asignación si las exposiciones respetan el protocolo. python -m unittest test_monseo_studies comprueba el cálculo con datos de prueba. Sin exposición observada, no se acredita. Siguen pendientes 12, 13 y 19. No se despacharon publicaciones ni se borraron datos.

## Fase 2 · trabajo parcial · 68/100 locales

17 · POST local /api/monseo/cohort con channel, hypothesis, origin, days y listas A y B de IDs de reservas futuras. Exige igual campaña, fechas y tamaños. Cada reserva queda vinculada al protocolo y no se puede liberar mientras exista ese vínculo. POST /api/monseo/evaluate con channel e id calcula vistas diarias por pieza y diferencia B menos A solo con días UTC completos y evidencia del origen previsto. Repetir python -m unittest test_monseo_studies. Pruebas de contrato en memoria, sin puntos. 04, 06 y 14 siguen pendientes de corpus, observaciones y acceso oficial autorizado. El estado consultado en 8766 no contenía reservas ni resultados.

## Fase 1 · candidato aislado sobre 0.5.0

03 · +2 locales. Plan según objetivo, espera persistente y reevaluación de antecesores, capacidad y prioridad al seleccionar trabajo. El fallo libera plazas para otras ramas. El reintento requiere intervención. Desde tools/captia-local-v2 ejecutar python -m unittest test_monseo.TestEngine.test_goal test_monseo.TestEngine.test_overflow test_monseo.TestEngine.test_replan test_monseo.TestEngine.test_supervision test_monseo.TestEngine.test_cancel_priority test_monseo.TestEngine.test_trace.

05 · +2 locales por evaluación de intención de búsqueda en español. python monseo_eval.py imprime precisión, exhaustividad y errores. Dos conjuntos editoriales propios con cinco clases equilibradas. Desarrollo 34/40 antes y 36/40 tras ajustar el singular. Segundo conjunto 16/20, precisión macro 90 %, exhaustividad macro 80 %. Las cuatro omisiones se clasificaron como indeterminadas. Sin validación independiente ni estimación de rendimiento en tráfico real.

01 y 18 · 0. El perfil 02-03 incorpora clasificación. La cobertura de 150 especialidades sigue pendiente. POST local /api/monseo/trace con channel y task devuelve antecesores, fuente, decisiones vigentes, eventos, reservas y resultados locales. Falta ejecución externa verificada e historial completo de revisiones. Total local 68/100, servicio sin actualizar 64/100.

## MonSEO 0.5.0 · validación aislada

La línea base documentada de 0.4.0 es 60/100. Se acreditan las condiciones 07 y 20 por dos puntos cada una. Resultado local de 64/100. El servicio que ya estaba abierto no se reinició.

| Condición | Evidencia | Incremento |
|---|---|---:|
| 07 · Entrada desde ViralCine | En Agentes, seleccionar canal y pegar el JSON autorizado del plano. Se probó E01-P02-SE-DETIENEN-V1.json de ViralCine v7, esquema 1.0. Conservó los identificadores y produjo cuatro borradores. Solo se importan metadatos. | 2 |
| 20 · Detección de bloqueo | Cada trabajador registra su pulso monotónico. Tras 120 segundos sin avance aparece en stalled. Se probó un pulso atrasado junto a otro sano y la clasificación del supervisor con respuesta simulada. El supervisor consulta /api/health?monseo=1. No reinicia trabajos bloqueados. | 2 |
| 01 · Agentes | test_profiles_parallel ejecutó los 150 perfiles por lotes de 25 con dos plazas y cuatro consumidores de prueba. La extracción por término y línea es compartida. Falta comprobar las especialidades completas. | 0 |
| 13 · Conciliación | Resultados consulta YouTube oEmbed con ID y autor declarados. M7lc1UVf-VE devolvió Google for Developers. El cruce por ID con recibos públicos procesados se probó con datos simulados. | 0 |

En Radar se configura un país por canal y se desactiva con OFF. Se consulta al activar y después cada hora mientras el servicio esté en marcha. La cola y las cuotas pueden aplazar la ejecución. Una captura temporal de US devolvió 10 temas. Desde la segunda captura se comparan los temas con la anterior.

Resultados admite informes diarios autorizados. La memoria vincula el resumen a la tarea reservada. SEO propone volver a probar el tipo de pieza con mayor media de vistas por día observado entre aquellos con al menos dos piezas aprobadas. Se excluyen las fechas anteriores a la reserva. Las muestras son descriptivas y no demuestran causalidad.

Quedan 36 puntos en las condiciones 01–06, 12–15, 17–19, 21–23 y 25–26 de la tabla histórica. Para repetir las pruebas locales se usan los comandos del final de esta página sin el parámetro --live-readonly.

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
