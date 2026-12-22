# CAPTIA 6.0 · Continuidad operativa

## Alcance de esta entrega

En `development/continuous-operation` se entrega el núcleo local del Master Orchestrator para adopción explícita, un supervisor de Windows, un panel inicial en Configuración, separación de variables Cloud para Preview y un inventario local de cuentas sociales. Los flujos de producción todavía ejecutan sus motores existentes. La referencia de código previa a la implementación es `7c75c2a`. Los cambios activos del prototipo y los archivos locales preexistentes quedaron fuera de esta entrega.

## Inventario

| Componente | Dónde se ejecuta | Estado y efecto de una actualización |
|---|---|---|
| CAPTIA Web y Next.js | Navegador y servidor web en Vercel | Navegación, autenticación y control. Una recarga puede perder el estado de una captura iniciada en la pestaña. |
| CAPTIA API y Supabase | Vercel y Supabase | NestJS coordina dispositivos, permisos y trabajos CONNECT. Supabase aloja Postgres y Auth. CONNECT ya tiene identificadores, reclamación y vencimiento de 45 segundos; el trabajo vencido pasa a fallo, sin reanudar su ejecución física. |
| CAPTIA LOCAL | Windows, servicio Python en loopback y FFmpeg | Cola y biblioteca locales. Studio y trabajos antiguos conservan su recuperación previa al iniciar. El servidor ejecuta motores dentro de su proceso. |
| CAPTIA CONNECT | Agente Python local con HTTPS saliente | Consume trabajos Cloud, opera sobre su espacio local y puede usar una biblioteca vinculada. Actualizar la interfaz no requiere reiniciarlo. |
| WAB 4.0 | Python local, receptor web y teléfonos en LAN | SQLite conserva emparejamientos y metadatos. WebRTC y el audio activo dependen de los clientes vivos. Reiniciar el navegador, la red o el proceso puede cortar el audio; persistir una sesión no restaura el flujo perdido. |
| Cinema Recorder | Navegador y almacenamiento local | La pestaña captura; CAPTIA LOCAL recibe y registra medios. Una toma ya guardada y una toma abierta en MediaRecorder tienen garantías diferentes. |
| Clipper y Clip Library | HTML en navegador, FFmpeg y almacenamiento local | Procesamiento local y reconciliación de archivos. La indexación puede volver a recorrer archivos; un render interrumpido requiere la política de recuperación de su motor. |
| Publisher | Interfaz web y worker local | Campañas persistentes en SQLite, aprobación explícita, verificación remota y envío YouTube opcional. Los envíos ambiguos quedan en revisión. Las otras tres redes usan entrega manual. |
| MonSEO y Ollama | Servicio y modelo locales | MonSEO relaciona borradores, biblioteca y Publisher. Ollama sirve inferencia en loopback. Reiniciarlo corta inferencias activas. |
| GitHub y Vercel | Cloud | GitHub usa `main` como rama predeterminada y tiene CI. Vercel distribuye la interfaz y API. El conector disponible no identificó los proyectos CAPTIA ni pudo inspeccionar el alias documentado de la API. |

## Entornos y despliegue

- Desarrollo vive en `development/**`. CI valida pushes en esas ramas, `staging` y `main`, además de PR. El trabajo adicional de Windows ejecuta el contrato de continuidad exclusivamente sobre archivos temporales.
- Un Preview de Vercel usa `CAPTIA_STAGING_API_URL`, `CAPTIA_STAGING_SUPABASE_URL` y `CAPTIA_STAGING_SUPABASE_PUBLISHABLE_KEY` para Web. API usa `CAPTIA_STAGING_DATABASE_URL` y `CAPTIA_STAGING_SUPABASE_URL`, verifica JWT por JWKS y prescinde de la clave de servicio. Habilitar variables de sistema de Vercel y confirmar en la compilación que `VERCEL_ENV=preview`. Los nombres separados evitan heredar las variables ordinarias; el aislamiento efectivo requiere que los destinos sean proyectos distintos y que las credenciales estén acotadas por entorno.
- Antes del primer Preview, verificar que los dos proyectos corresponden al repositorio y que la rama de producción es `main`. Activar Vercel Authentication en ambos, validar que las URLs de rama y despliegue requieren autenticación y comprobar que Web autenticado puede llegar a la API protegida. Configurar un origen CORS explícito. Si el plan y la configuración no permiten el flujo protegido, usar staging local hasta verificar una alternativa autorizada. [Vercel Deployment Protection](https://vercel.com/docs/deployment-protection)
- Staging físico necesita carpetas locales, workspace CONNECT, puertos, equipo y sesión de base independientes. Iniciar Python con `CAPTIA_ENVIRONMENT=staging`, usar una biblioteca de prueba sin credenciales reales y dirigir CONNECT a la API aislada. Los dos flujos de carga remota de Publisher rechazan los entornos explícitos distintos de producción, incluso si encuentran una cuenta. Las instalaciones antiguas conservan el valor implícito de producción, por lo que el entorno de prueba debe declararse antes de iniciar el proceso.
- Configuración muestra el Update Center por defecto. `CAPTIA_UPDATE_CENTER=false` lo desactiva. Las referencias estable y candidata se registran con `CAPTIA_STABLE_REVISION` y `CAPTIA_CANDIDATE_REVISION`. El panel consulta las comprobaciones de GitHub y muestra equipos y trabajos CONNECT de la organización activa. Vincula Publisher y los proyectos Vercel de Web y API para operaciones con los permisos del proveedor. La programación y el drenaje administrativo desde Web siguen pendientes.

## Cola y workers

`operation_queue.py` crea una base SQLite adicional. Cada trabajo tiene UUID, clave idempotente, versión fija, checkpoint, intento y lease. La reclamación y el límite por motor se verifican dentro de una transacción. Las versiones del mismo motor deben usar el mismo límite de concurrencia. El token del lease impide que un intento vencido confirme o modifique un trabajo. Los reintentos recuperables esperan un backoff acotado. El artefacto de un intento debe escribirse en una ruta temporal propia; el handler debe comprobar la propiedad antes de confirmar cualquier efecto externo al SQLite.

`operation_worker.py` ejecuta un handler con renovación del lease. La señal de drenaje permite terminar la ejecución en curso y dejar de reclamar. El lanzador del motor debe asociar sus señales de salida a ese evento. Cada versión debe conservar su ejecutable y adoptar nuevos trabajos con su versión explícita. Durante una actualización compatible, el worker antiguo sigue disponible mientras queden trabajos asignados a su versión. En rollback, nuevos trabajos vuelven a la versión anterior; los asignados a la candidata necesitan su worker hasta terminar.

Una operación de publicación debe usar una clave derivada del destino y del contenido aprobado, declarar la intención antes del primer envío y persistir el identificador remoto como recibo. Si se pierde la confirmación, queda en `review` y requiere reconciliación con el proveedor. La librería de cola aún carece de interfaz de reconciliación y de adaptadores de producción. La recuperación de fragmentos de grabación requiere persistir segmentos válidos desde el navegador y sigue pendiente.

## Supervisor y respaldos

Ejecutar `powershell.exe -NoProfile -File tools/captia-local-v2/SUPERVISAR-CAPTIA.ps1` con una política de ejecución que permita el script. Sin argumentos inspecciona los procesos y puertos. `-StartMissing -Watch` habilita arranque y vigilancia de servicios ausentes, con un minuto entre intentos por servicio. `-EnableWab` y `-EnableOllama` son explícitos. Para CONNECT pasar `-ConnectArguments` con los argumentos usados por el equipo y conservar el token en el entorno. El supervisor conserva los procesos que detecta y no mata servicios con un puerto ocupado. La comprobación por nombre de script es conservadora y puede requerir revisar un conflicto, especialmente si se ejecutan varias instalaciones.

Antes de un rollout físico, registrar los paths reales de biblioteca, WAB, CONNECT y credenciales. Capturar SQLite con su API de backup o mediante una instantánea coherente y verificar `integrity_check` sobre las copias. Respaldar medios, configuración y estados JSON con una instantánea consistente. Mantener el respaldo de credenciales bajo la identidad original de Windows para DPAPI. Restaurar primero en un directorio de ensayo y comprobar recuentos, hashes y vínculo CONNECT. El baseline de Git protege el código versionado; el respaldo de datos operativos y el arranque automático de Windows requieren validación en la estación.

### Reiniciar la estación

Tras verificar que concluyeron las operaciones, cerrar cada proceso desde su consola o aplicación original. Conservar las carpetas, puertos y variables de la instalación. Desde la raíz del repositorio, comprobar primero qué procesos siguen vivos y luego iniciar únicamente los ausentes.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tools\captia-local-v2\SUPERVISAR-CAPTIA.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tools\captia-local-v2\SUPERVISAR-CAPTIA.ps1 -StartMissing -Watch -EnableWab -EnableOllama
```

Para CONNECT, volver a usar su consola o tarea existente si ya conserva las variables de la estación. Para una instalación estándar vinculada a la biblioteca local, con el token y la configuración ya presentes en el entorno:

```powershell
Set-Location .\tools\captia-local-v2
python -B -u .\captia_connect.py --link-local (Resolve-Path .\data).Path --local-port 8766
```

Usar los argumentos originales si `--api`, `--workspace`, `--link-local` o el puerto son personalizados. Mantener el lanzador original de WAB si la instalación define un host, una IP o un origen Cloud específicos.

Aplicar expand-contract para cambios Cloud o locales. Añadir primero columnas o tablas compatibles, verificar versiones vieja y nueva contra el mismo esquema y migrar datos por lotes. Retirar campos en una entrega posterior, tras drenar workers anteriores y agotar el plazo de rollback. Si falla el rollout, deshabilitar la función y restaurar el código/alias compatible. La reversión de Vercel reasigna el despliegue, mientras la restauración de datos tiene un procedimiento independiente. Hobby admite rollback instantáneo al despliegue de producción inmediatamente anterior. [Vercel Instant Rollback](https://vercel.com/docs/instant-rollback)

## Social Hub

`GET /api/social-hub/accounts` reutiliza el registro de Publisher y devuelve identidad, proveedor y estado local sin devolver tokens. `credentials_stored` indica presencia de material OAuth, sin confirmar validez remota. El Publisher existente usa DPAPI para YouTube y renueva el token cuando es posible. Su baja actual borra la credencial local; la revocación ante el proveedor queda pendiente. El cargador YouTube heredado usa su propio fichero de tokens y queda por migrar.

| Plataforma | Requisito para activar un conector oficial |
|---|---|
| YouTube | Proyecto Google y consentimiento OAuth con alcance de carga. Los proyectos sin auditoría sujetos a la restricción de Google cargan en privado. Validar canal y cuotas en el proyecto. [YouTube Data API](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert) |
| TikTok | Aplicación con Content Posting API y consentimiento `video.publish` para Direct Post. La publicación pública de Direct Post requiere auditoría. Consultar el perfil del creador y las restricciones de la cuenta antes de enviar. [TikTok Content Posting API](https://developers.tiktok.com/doc/content-posting-api-get-started/) |
| Instagram | Cuenta profesional, flujo de autenticación seleccionado y alcance de publicación correspondiente, con App Review y acceso avanzado según los usuarios atendidos. Consultar límites de publicación y esperar el procesamiento del contenedor. [Meta Instagram Publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing/) |
| Facebook | Página con acceso concedido, token de Página y permisos de publicación correspondientes, incluida revisión y acceso avanzado cuando aplique. [Meta Pages API](https://developers.facebook.com/docs/pages-api/posts/) |

La siguiente integración usa IDs de Clip Library y borradores de MonSEO como referencias, sin otorgarles permiso de envío. Cada adaptador debe comprobar alcance, estado de autorización, expiración, límites y aprobación explícita para la combinación archivo-cuenta. OAuth nuevo, revocación remota y gestión de cuotas siguen pendientes para el Hub.

## Verificación y estado

| Escenario | Evidencia |
|---|---|
| Actualización compatible, drenaje de un motor y reversión de versión | Simulación sobre SQLite temporal con dos versiones y otro motor activo. No hubo redeploy HTTP simultáneo con una campaña física. |
| Salida inesperada y reanudación | Subproceso Python real finalizado con `os._exit`; expiración y backoff mediante reloj simulado; checkpoint y bloqueo del lease anterior comprobados. Sin corte de energía ni reinicio de Windows. |
| Duplicados | Se simuló pérdida de lease tras declarar el envío; el trabajo quedó en revisión y una segunda inserción devolvió el mismo ID. Sin llamadas a proveedores. |
| Biblioteca | Prueba local real con FFmpeg, importación, rangos HTTP, render, segmentación en dos clips, exportación y persistencia. Datos temporales. |
| WAB | Seis pruebas de persistencia y sesiones. En Chrome con dispositivos simulados y un fixture HTTPS se verificaron QR, cuatro clientes, pistas, reconexión, grabación e ISO. El diagnóstico de Windows detectó WAB, CONNECT y Ollama existentes. Sin prueba de audio entre dispositivos físicos durante un reinicio. |

La verificación de tipos de los cuatro paquetes pasó. La suite conjunta de continuidad, CONNECT y workspace pasó 13 pruebas. El commit de implementación es `5e25356`; el baseline de código es `7c75c2a`. GitHub recibió `108988e` en `main` y registró ambos despliegues Vercel como exitosos. La Web pública respondió 200 en `/login` y la API devolvió 200 en `/v1/health`, con base de datos y comprobación de esquema en estado `ok`.

Las cuatro migraciones versionadas son `20261119000100`, `20261203000100`, `20261203000200` y `20261203000300`. El diff entre `7c75c2a` y `108988e` carece de cambios SQL. CI aplicó las cuatro a Supabase local de prueba. El endpoint de salud comprueba elementos core del esquema y la conectividad. Para confirmar qué filas están registradas en el historial remoto, conectar una sesión de Supabase con acceso al proyecto de producción; tomar el identificador de la configuración de `SUPABASE_URL` en el proyecto API y ejecutar `supabase login`, `supabase link --project-ref <ref>` y `supabase migration list --linked`. [Supabase CLI](https://supabase.com/docs/reference/cli/supabase-migration-list)

Para inspeccionar directamente los despliegues, usar la cuenta Vercel con acceso a `captia` y `captia-8uc5` en `monseoweb-project`, ejecutar `vercel login` y consultar cada alias con `vercel inspect <alias> --scope monseoweb-project`. Los estados publicados por GitHub y el sondeo anónimo de las URLs públicas están disponibles aun sin credenciales del dashboard. [Vercel Inspect](https://vercel.com/docs/cli/inspect)
