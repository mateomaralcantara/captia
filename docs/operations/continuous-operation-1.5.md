# CAPTIA OS · Activación operativa 1.5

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
