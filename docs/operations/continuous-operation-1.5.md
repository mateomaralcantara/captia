# CAPTIA 6.0 · Activación operativa 1.5

El candidato parte de `76cddb7`. El sufijo `96c0e5` identifica un respaldo de la entrega 1.4.

## Identidad y transición de Windows

La tarea `CAPTIA Infrastructure` estaba en ejecución, con inicio al iniciar sesión e `IgnoreNew`. Los agentes CONNECT con PID 12604 y 13300 estaban en la sesión interactiva, fuera de la tarea. La credencial no estaba disponible en las variables de entorno del proceso de auditoría ni en las de usuario o equipo. El perfil de la tarea auditado carece de credencial CONNECT.

La API candidata agrega una verificación de identidad con la misma autorización de dispositivo que el polling. La consulta no reclama trabajos ni actualiza la última conexión. El instalador puede exigir que la credencial vigente coincida tanto con el nombre esperado en Cloud como con el vínculo de la biblioteca local antes de guardarla por DPAPI. Se mantiene el mutex por credencial y se añade un bloqueo de archivo mantenido por el sistema operativo para la biblioteca vinculada. Los agentes antiguos siguen sujetos a su propio código hasta la transición.

## Estado operativo y mantenimiento

El Centro de Operaciones recibe las grabaciones sin cierre confirmado, los errores de lectura del registro, las capturas de enlace y las solicitudes locales activas. Los totales de render incluyen Studio y Lab. Se conserva la distinción entre la preparación de Harness y los envíos de Publisher. Un heartbeat vencido conserva la grabación pendiente en disco hasta que llegue una confirmación posterior. Las pestañas antiguas o que empezaron sin conexión pueden tener actividad sin registrar.

El marcador local `%LOCALAPPDATA%\CAPTIA\Infrastructure\maintenance` inhibe los nuevos arranques del supervisor candidato. El heartbeat indica el modo de mantenimiento. La ausencia del marcador o un recuento de cero no autoriza detener procesos. Aún falta un contrato de drenaje para bloquear nuevas operaciones y certificar el cierre de grabaciones, transferencias, renders y envíos antes de activar otra versión o revertirla.

## Estado de publicación

La base local conserva 2 campañas aprobadas, 1 en borrador, 5 envíos en revisión con 4 identificadores remotos y 1 cuenta habilitada. Harness conserva 2 preparaciones terminadas y 1 con error. La biblioteca mantiene 6 originales y 7 clips.

Pasaron 28 pruebas Python en entorno aislado, el typecheck y la compilación de API. La prueba aislada del controlador verificó que la consulta de identidad es de solo lectura y solo devuelve el identificador y el nombre del equipo. El caso de integración de identidad contra PostgreSQL queda pendiente.

En esta intervención se mantuvieron los procesos reales y la configuración de la estación. Los cambios quedaron en el candidato local. La API pública informó base, migraciones y JWKS operativos y la Web redirigió a login. Queda pendiente verificar la identidad de CAPTIA-PC-01 con la credencial existente, conseguir una ventana de transición, consolidar CONNECT, probar el cierre de VS Code y verificar el arranque y la recuperación. El reinicio de Windows requiere autorización específica. La publicación en `main` queda condicionada a esa validación y al ensayo de la API contra una base desechable.

## Activación no disruptiva

La credencial DPAPI existente verificó en modo de solo lectura la identidad Cloud de CAPTIA-PC-01 y su vínculo con la biblioteca local. La tarea CAPTIA Infrastructure estaba en ejecución con `IgnoreNew`. La comprobación registró dos procesos CONNECT y un proceso WAB descendientes de VS Code. CAPTIA LOCAL estaba fuera del supervisor. El supervisor candidato reconoce tanto el lanzador de WAB mediante `wab.py` como el arranque mediante `captia_wab.start()`.

El servicio vigente devolvió 200 para `/api/state` y 404 para `/api/health` y `/api/operation-workers`. La prueba aislada del candidato pasó con los tres endpoints. Las consultas a producción local, Publisher y Harness mostraron cero trabajos activos en los estados visibles. El inventario registró 13 elementos multimedia, incluidos 7 clips, 2 campañas aprobadas, 1 borrador, 1 cuenta social habilitada y 4 identificadores remotos. El ZIP operativo de `maintenance-20261206-020818` pasó la comprobación CRC.

El corte queda pendiente de la comprobación manual de grabaciones guardadas, el cierre de las sesiones de Cinema Recorder y la pausa de admisión en origen, incluido Cloud. La prueba técnica de diez minutos se ejecuta con VS Code abierto una vez completado el corte. La prueba física de cierre de VS Code queda pendiente y se registra por separado.

## Retorno a operación productiva

La activación 1.5 queda suspendida hasta una nueva ventana. La estación se mantuvo en servicio. El directorio de infraestructura carecía de marcadores de mantenimiento, drenaje y parada, y el heartbeat informó `maintenance=false`. Publisher conservó dos campañas aprobadas, una en borrador y cinco envíos en revisión con cuatro identificadores remotos. No hubo cambios de admisión, campañas ni envíos.

Respondieron las interfaces de Cinema Recorder, Clipper PRO, Supra Studio, Video & Audio Lab, Publisher y Harness. Wireless Audio Bridge y Ollama respondieron a sus sondas locales. CAPTIA LOCAL devolvió la biblioteca y sirvió rangos de un original y un clip. La API pública de Cloud informó estado saludable. La comprobación de la biblioteca y de los flujos de producción desde Cloud requiere una sesión de la organización. El supervisor aún informa CONNECT degradado por las instancias duplicadas observadas. Queda por confirmar desde Cloud que el equipo está recibiendo y completando trabajos.
