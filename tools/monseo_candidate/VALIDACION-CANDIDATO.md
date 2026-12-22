# MonSEO 0.6.0-rc1 · 16 de diciembre de 2026

Base tomada de ../captia-local-v2/MONSEO-VALIDACION.md, primera entrada del día. Producción 64, candidato inicial 72 por 03, 05, 19 y 21. Candidato local propuesto 78/100. La puntuación histórica presupone CAPTIA integrado. No se volvió a auditar esa base.

| ID | Incremento | Evidencia y alcance |
|---|---:|---|
| 01 | 2 | 150 identificadores y 150 reglas distintas de análisis, transformación, redacción o comprobación. test_profiles verifica que cada regla produce un valor con evidencia estructurada y contrasta cuatro resultados exactos. test_profiles_parallel ejecuta los 150 perfiles en la cola. La especialidad es local y determinista. No mide calidad editorial contra una referencia externa |
| 18 | 0 | Historial por intento, nota, decisión con copia del resultado, reserva vinculada a la revisión, liberación, informe, estudios y antecedentes. test_missions usa un reloj simulado para la observación posterior a la reserva. La ejecución externa sigue sin verificar. Las decisiones preexistentes se marcan legacy |
| 22 | 2 | controls_check recorre las 26 vistas, 147 campos, 64 envíos, 57 botones de acción, 87 desplegables y 8 enlaces de contenido. Se ejercitan controles de pausa y reanudación. La prueba comprueba eventos y envío de campos con transporte simulado, sin validar destinos externos ni todas las combinaciones de valores |
| 23 | 0 | Salto al contenido, foco visible, avisos, encabezados y etiquetas. Tab alcanzó 363 controles visibles del contenido, y Chromium comprobó nombres accesibles. Falta lector real |
| 25 | 2 | Dos misiones concurrentes, tres pasos por misión, sin muestras ausentes. usage_log conserva CPU de proceso, pico de RAM residente, duración y coste API en USD por intento. La vista resume las 200 misiones más recientes. RAM es el máximo de los pasos, no se suma. Incluye el intérprete hijo. Coste de API cero por diseño para rank, brief y seo. No se estima electricidad ni coste del equipo. Un fallo sin muestra queda marcado como incompleto |
| 26 | 0 | Se probaron rechazos de token en 22 acciones, origen, host, tipo, tamaño, codificación de transferencia, claves duplicadas, permisos de herramientas, separación por canal y nonce de script. La vista previa limita conexiones y tiempo de espera. Falta comprobación integral en CAPTIA |

## Reproducción desde tools/monseo_candidate

```powershell
python -B -m unittest test_candidate test_monseo.TestEngine.test_profiles_parallel test_monseo.TestEngine.test_parallel test_monseo.TestEngine.test_calendar test_monseo.TestEngine.test_trace test_monseo.TestEngine.test_supervision test_monseo.TestEngine.test_registry_capacity test_monseo.TestEngine.test_stop test_monseo_studies
python -B controls_check.py
python -B prepare_release.py
```

Pasaron 15 pruebas en 34,980 s y el recorrido aislado en Chromium instalado. No se abrió el entorno estable. La prueba del navegador carga el HTML directamente con datos temporales e intercepta el tráfico. La política HTTP se prueba por separado.

Para usar las especialidades, en Agentes elegir el criterio e introducir un objeto JSON. Por ejemplo, para 01-03 usar {"volumen":[2,4,9]} y comprobar una aceleración de 3. Para 16-01 usar {"texto":"sol","glosario":{"sol":"sun"}}. Los operadores top, mean, delta y median esperan listas. rank usa un objeto de puntuaciones, gap calcula los faltantes de la segunda lista en la primera y draft sustituye los campos de la plantilla. Una entrada insuficiente devuelve los requisitos. Usar datos autorizados y sin secretos.

## Entrega sin activar

releases/fd8c2026d79244e7867f76b3313311eb contiene baseline.sqlite3, upgrade 0.6.0-rc1 y rollback 0.5.0. Los dos árboles se iniciaron sin trabajadores y pasaron integridad y claves foráneas con cero canales. Se verificaron hashes y coincidencia del manifiesto de reversión con el estable. La copia de origen se abrió en modo de solo lectura. El directorio releases está excluido de Git.

Antes de instalar, validar integración y regenerar en frío tras detener controladamente servicio y supervisor. Conservar la base real, instalar solo los archivos del manifiesto y el manifiesto al final. Para revertir antes de admitir escrituras, restaurar rollback y la base del corte si hubo migración. Conciliar primero si ya hubo escrituras. Nunca instalar las bases de ensayo ni runtime.

Ver AUTORIZACIONES.md para las 8 condiciones externas y las verificaciones pendientes de 18, 23 y 26.
