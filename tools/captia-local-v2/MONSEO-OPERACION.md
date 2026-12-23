# MonSEO 0.4.0 · puerto 8766

[Validación actual y desglose de los 52 puntos](MONSEO-VALIDACION.md)

## Histórico de la versión 0.3

Base de código 0078670 en fix/connect-shared-access. La revisión de SQLite local en modo de solo lectura confirmó esquema 1, 150 perfiles, 30 familias y 118 perfiles sin herramienta. El servidor inicializa Engine al arrancar y valida Host, Origin y token antes de cada POST. El supervisor consulta /api/health del servidor. Esa ruta no certifica la salud del trabajador MonSEO.

## Registro de fases

1. Inventario en [MONSEO-AGENTES.md](MONSEO-AGENTES.md). De 37 herramientas y 32 perfiles equipados se pasa a 41 y 36. Quedan 114 sin asignación. Los perfiles son registros que delegan a funciones de Python. No hay 150 procesos autónomos.
2. SQLite v2 incorpora steps, calendar y outcomes. Una misión reserva tres plazas de las 25 de la cola. El ranking usa valores declarados, el brief recupera alertas y la revisión SEO usa tema y notas del brief. El modo supervisado espera aprobación entre pasos. El rechazo bloquea al sucesor hasta cambiar la decisión o cancelar. Una cancelación afecta a descendientes pendientes. La pausa permite finalizar procesos en curso bajo revisión. De uno a dos trabajadores según CPU, con bloqueo compartido para Ollama. Al reiniciar se reanudan cálculos rank, brief y seo con menos de tres intentos. Otras interrupciones requieren revisión.
3. Radar RSS bajo demanda con país de dos letras, máximo una solicitud por cinco minutos al encolar. Una consulta US devolvió temas reales. No se verificaron otros mercados ni disponibilidad continua. Las demás investigaciones dependen del material aportado. El flujo workflow anterior conserva su lista de revisión estática. Las plantillas creativas, los escenarios de ingresos y las comparaciones A/B descriptivas no demuestran resultados.
4. Reservas UTC internas con prioridad, máximo editorial elegido de cuatro diarias por perfil, bloqueo de hora y salida idéntica. Una reserva con informe no se elimina. Una aprobación revocada queda visible en el calendario. No se despachan piezas. Publisher aporta cuentas y comprobaciones guardadas mediante state(), con selección de campos. Sin actualización remota de tokens ni verificación independiente. Studio, Clipper, Recorder y Lab siguen como accesos de navegación. No se identificó un contrato de ViralCine en el módulo local.
5. Informes diarios JSON autorizados por reserva, con date en AAAA-MM-DD y métricas numéricas. Comparar solo periodos y fuentes equivalentes. Los descensos entre observaciones no prueban causas. Compartidos por mil vistas requiere misma fecha, pieza, origen y vistas positivas. La memoria clasifica resultados y recupera alertas en briefs. El panel limita el historial reciente de varias tablas a 200 filas y las observaciones a 500 globales. No existe paginación completa ni conciliación con analítica remota.

## Matriz local de aceptación

Cada fila vale diez puntos. Cada condición separada por una barra vertical vale dos puntos y se puntúa solo cuando se cumple completa. Es una rúbrica técnica local propuesta para esta entrega.

Área | Puntos | Condiciones acreditadas | Pendientes
---|---:|---|---
Inventario | 6 | conteo en SQLite / registro de código / mapa de brechas | cobertura total de agentes / auditoría integral de CAPTIA
Orquestación | 8 | plan dependiente / prioridad y cancelación / aprobación por paso / límite concurrente probado | planes dinámicos con recursos adaptativos
Inteligencia | 4 | RSS real US / cálculo histórico de compartidos | benchmarking remoto autorizado / validación semántica / validación creativa audiovisual
Producción | 0 | Ninguna transferencia probada | ViralCine / Studio / Recorder / Clipper / Lab
Distribución | 6 | 220 perfiles locales / reserva aprobada / rechazo de duplicados | despacho autorizado multiplataforma / conciliación remota
Analítica | 4 | importación por pieza / alerta por descenso | extracción oficial completa / pruebas A/B controladas / agregación de cartera
Memoria | 4 | persistencia de resultados / consulta de historial experimental | evaluación prospectiva / trazabilidad completa de recomendaciones / política de retención
Continuidad | 6 | copia verificada / restauración aislada / recuperación tras interrupción | supervisor con salud específica / prueba prolongada de fallos
Interfaz | 4 | 25 vistas abiertas / misión creada desde Chromium | recorrido de cada control / accesibilidad auditada / prueba móvil
Gobierno y economía | 6 | aislamiento de informes por canal / filtrado de recibos / pausa probada | contabilidad integral de recursos / auditoría completa de seguridad

**48/100**. No acredita producción. No se verificaron OAuth, modelos en ejecución, prestaciones bajo carga sostenida ni regresión de los demás módulos. No se consumieron APIs de pago ni se publicaron contenidos.

## Pruebas y actualización

Desde tools/captia-local-v2, ejecutar en PowerShell con Python y SQLite con JSON1. El segundo comando requiere Playwright y Chromium disponibles.

~~~powershell
python -m unittest -v test_monseo
python monseo_browser_check.py
~~~

Diez pruebas superadas. La creación secuencial de 220 perfiles y una lectura tardó 8,591 s en la última ejecución aislada. El navegador usa un servidor temporal con las rutas de MonSEO y una sesión de prueba. Los recibos y los informes usan ejemplos sintéticos. La consulta pública US se hizo aparte.

1. Registrar el estado de Git y preservar los cambios propios. Conservar una copia privada de los archivos de la versión instalada y de la configuración. Comprobar CAPTIA_DATA y CAPTIA_PORT en el entorno del servidor. No mezclar bases ni iniciar dos servidores sobre el mismo directorio.
2. En una ventana de mantenimiento, pausar MonSEO y confirmar con el operador que no hay capturas, trabajos, transferencias ni publicaciones en curso. Aplicar el procedimiento del supervisor descrito en [operación continua](../../docs/operations/continuous-operation-1.5.md). El marcador de mantenimiento solo impide nuevos arranques en el supervisor compatible. Cerrar el servidor en su consola con Ctrl+C cuando sea seguro y confirmar que el puerto queda libre.
3. Crear una copia privada fuera de Git. Conservar el nombre mostrado. El script rechaza sobrescrituras. Solo cubre SQLite de MonSEO.

~~~powershell
$base = if ($env:CAPTIA_DATA) { $env:CAPTIA_DATA } else { Join-Path $PWD 'data' }
$db = Join-Path $base 'monseo/monseo.sqlite3'
$backup = Join-Path $env:LOCALAPPDATA ("monseo-" + [guid]::NewGuid() + ".sqlite3")
python monseo_backup.py $db $backup
if ($LASTEXITCODE) { throw 'No continuar sin copia válida' }
Write-Output $backup
~~~

4. Instalar juntos captia_monseo.py, monseo_tools.py, monseo_ops.py, monseo_backup.py y monseo.html. Mantener monseo-agents.json. La primera apertura de una base v1 también crea pre-v2-*.sqlite3 junto a la base antes de migrarla. Proteger estas copias como datos privados.
5. Restablecer el modo de arranque anterior. Si estaba supervisado, retirar el marcador creado para esta intervención y dejar que lo inicie el supervisor. En modo manual ejecutar .\INICIAR-CAPTIA.ps1 en su consola. Consultar /api/health y /monseo en el puerto configurado (8766 por defecto). Confirmar versión 0.4.0, avance del pulso tras actualizar, perfiles y tareas pendientes antes de reanudar MonSEO.
6. Para revertir, repetir el cierre seguro, guardar íntegra la carpeta monseo actual incluidos archivos auxiliares y restaurar los archivos de programa previos. Con el servidor detenido usar python monseo_backup.py $backup $db en una carpeta monseo nueva y vacía. Verificar la salida antes de reiniciar. Los cambios posteriores a la copia permanecen en la carpeta archivada y requieren conciliación.

No incluir data, bases, registros, tokens, informes privados ni archivos audiovisuales en Git. En la fase 0.4 se reinició el servidor mediante el supervisor permanente. Incluir también lab-pro.html para el traspaso de medios.
