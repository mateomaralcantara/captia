# CAPTIA 6.0 · Continuidad operativa 1.4

Auditoría de la estación del 5 de diciembre de 2026, hora de Santo Domingo. Revisión de origen `c2ab4ad`.

| Fase | Resultado y pendiente |
| --- | --- |
| Auditoría y respaldo | Bundle Git verificado y seis metadatos restaurados en un directorio nuevo con SHA-256 e integridad SQLite. La captura incluye estado local, Harness, Publisher, MonSEO, vínculo CONNECT y sesiones WAB. Queda verificar las rutas efectivas de configuración Windows y material de credenciales de la estación para su respaldo. |
| Supervisor de Windows | La tarea `CAPTIA Infrastructure` estaba en ejecución, con activación al iniciar sesión, contexto interactivo e `IgnoreNew`. El perfil de la tarea carece de configuración y credencial DPAPI para CONNECT y tiene WAB y Ollama deshabilitados. Los servicios encontrados pueden tener otros lanzadores. Queda identificar el origen de la credencial vigente, consolidar los lanzadores y verificar el próximo inicio de sesión en una ventana de mantenimiento. |
| Control de instancias | 8766 correspondía a CAPTIA LOCAL. 8767 y 8768 pertenecían al mismo árbol de WAB. 11434 correspondía a Ollama. Se detectaron dos CONNECT iniciados desde PowerShell, ambos con biblioteca linked y API explícita. La identificación por nombre y parentesco es conservadora y también puede señalar servidores de ensayo. Falta confirmar cuál conserva la configuración que corresponde a la estación antes de adoptar una sola instancia. |
| Recuperación | Hay sondas HTTP para LOCAL, WAB y Ollama, heartbeat local y un historial rotado de transiciones e intentos. Los lanzamientos de servicios ausentes esperan 30, 60, 120 y 240 segundos entre intentos. Tras el quinto intento se espacian a 30 minutos mientras persista el fallo. Cinco minutos continuos con sonda operativa restablecen el presupuesto. Los procesos vivos degradados se conservan hasta disponer de un contrato de drenaje verificable. El presupuesto se guarda en memoria durante la sesión del supervisor. |
| Campañas | La copia restaurada tenía 2 aprobadas, 1 borrador, 2 tareas en borrador y 5 envíos en revisión. Cuatro tareas en revisión conservaban identificador remoto y había una cuenta habilitada. Harness registraba 2 preparaciones terminadas y 1 con error. El Centro de Operaciones muestra conteos de Publisher y preparaciones activas de Harness a partir del motor vinculado. Las tareas pendientes con identificador remoto quedan fuera de la cola automática y pasan a revisión al recuperar el worker. |
| Actualizaciones | La cola versionada existente supera un ensayo de drenaje y rollback con SQLite temporal. Faltan la activación y reversión integral por servicio, el inventario de versiones efectivas y el bloqueo coordinado ante capturas, renders o envíos. |
| Centro Cloud | El informe existente conserva métricas y PID e incorpora resultados de sondas y totales de campaña opcionales, compatibles con agentes previos. La Web pública redirigió a login y `/v1/health` de API confirmó base, migraciones y JWKS. La CLI de Vercel mostró despliegues de producción Ready para ambos proyectos. Pendientes la sesión MFA de ambos administradores, el acceso autenticado de extremo a extremo y la gestión remota de mantenimiento, reinicio e historial. |
| Validación | Typecheck completo, 26 pruebas Python con biblioteca temporal, prueba funcional local con FFmpeg y ensayo PowerShell de sonda, propiedad de puerto, errores de lanzamiento y backoff. Los cambios de Publisher que ya estaban en el árbol se integraron con una prueba de recuperación. La segunda ejecución reveló un acceso transitorio al archivo de puerto en Windows. Tras corregir la espera, pasaron las 26 pruebas. Las suites API y Web con base desechable quedan por repetir. Docker estaba detenido y no se encontró otro PostgreSQL de pruebas. El cierre de VS Code, la caída real de un agente y el arranque de Windows quedan pendientes. |

## Respaldo de código y metadatos

El directorio temporal del ensayo es `captia-1.4-96c0e5614cf44442bbec1a3b2f79b8b2` en el perfil Windows. Los artefactos quedan fuera del repositorio.

| Archivo | SHA-256 |
| --- | --- |
| `code.bundle` | `7f6bc4ae5a5428c0603b21593824c4ec3dc06da538a954dc66847d7821119e85` |
| `operations.zip` | `6a474d21caf28e81e55daa16dc13a9b99013d10bc4afa7e1fe41750a97834fd0` |
| `operations-with-wab.zip` | `28dbbdef9a7572eb9b295c30bc934dc4d452a54157ca075b3fb6aa3cb9214252` |

El bundle cubre el historial alcanzable desde la revisión de origen. La restauración de ensayo cubre los metadatos locales incluidos en el ZIP. Las pruebas de esta entrega utilizaron una biblioteca separada. La publicación queda pendiente de las verificaciones de producción y de una ventana segura para activar cambios locales.
