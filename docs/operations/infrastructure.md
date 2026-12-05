# CAPTIA · Centro de Operaciones

Abre **Configuración → Infraestructura · Centro de Operaciones** en CAPTIA Cloud. Selecciona una organización con una sesión MFA y un equipo CONNECT propio. La última conexión proviene del último contacto autenticado del equipo. Los trabajos en pantalla corresponden a la ventana reciente del historial CONNECT.

## Windows

El lanzador anterior abría otra consola con `server.py` y comprobaba el puerto 8766. El lanzador actual reutiliza el supervisor, registra una tarea de Windows con una sola instancia y arranca en el próximo inicio de sesión del mismo usuario. Los procesos ya detectados conservan sus puertos y su configuración.

Desde la raíz del repositorio, usa el mismo usuario de la estación. Para una instalación estándar, carga mediante tu mecanismo existente `CAPTIA_CONNECT_TOKEN` en PowerShell y pasa los mismos argumentos del agente. Conserva las variables de biblioteca, puertos, certificados y WAB personalizadas antes de instalar.

```powershell
& .\ENCENDER-CAPTIA.ps1 -EnableWab -EnableOllama -ConnectArguments @('--link-local', (Resolve-Path .\tools\captia-local-v2\data).Path, '--local-port', '8766')
```

En los siguientes arranques, ejecuta `& .\ENCENDER-CAPTIA.ps1` si necesitas iniciar la tarea manualmente. La credencial de CONNECT queda protegida con DPAPI en el perfil de la cuenta que instaló la tarea. El arranque automático ocurre al iniciar sesión en Windows. Para retirar la tarea, ejecuta `& .\tools\captia-local-v2\DESINSTALAR-SUPERVISOR.ps1`. El supervisor sale tras su ciclo y conserva datos y servicios. Tras reinstalar, facilita de nuevo los argumentos y la credencial originales.

## Contrato de Cloud

El agente usa la conexión HTTPS saliente de CONNECT. El backend exige MFA para encolar el comando y recuperar el resultado. Comprueba el propietario del equipo, serializa solicitudes por dispositivo, conserva la auditoría de CONNECT y marca las solicitudes en cola como vencidas tras dos minutos cuando el equipo vuelve a consultar. La misma clave devuelve el mismo trabajo. Reutilizarla con un comando distinto devuelve conflicto.

| Acción | Resultado verificable |
|---|---|
| Medir estado y detectar duplicados | CPU, RAM, discos, modelos de GPU visibles para Windows, revisión del repositorio, PID, puertos y tiempo de actividad. Los PIDs candidatos se agrupan por parentesco para evitar contar un lanzamiento mediante Python de entorno virtual como dos servicios. |
| Iniciar supervisor y servicios configurados | Inicia la tarea registrada si está lista. El supervisor comprueba identidad y ocupación de puertos antes de iniciar procesos ausentes. CONNECT debe estar disponible para recibir la solicitud. |
| Iniciar CAPTIA LOCAL, WAB u Ollama | El supervisor aplica las mismas comprobaciones de proceso y puerto. Las solicitudes explícitas de WAB y Ollama vencen tras 90 segundos. |
| Crear respaldo de código | Bundle Git verificado por ID de trabajo con SHA-256, guardado en `%LOCALAPPDATA%\CAPTIA\Infrastructure\Backups`. Incluye historial de la revisión en disco. |
| Respaldar metadatos operativos | ZIP local de la biblioteca vinculada, con JSON validado, instantáneas SQLite por base y manifiesto SHA-256. Incluye la base WAB configurada o la predeterminada, si existe. |
| Consultar registros | Estado y resultado reciente de solicitudes CONNECT del equipo. |

FFmpeg se inspecciona como proceso de trabajo. Clipper y Publisher se ejecutan dentro del servidor local y Cinema Recorder captura en el navegador. Sus estados de actividad aún no proporcionan un contrato de drenaje que cubra todas las capturas en curso. Parada, reinicio, actualización y optimización remotas de motores quedan pendientes de ese contrato. La interfaz enlaza a las herramientas de actualización de Cloud desde Configuración. Los respaldos operativos de medios, credenciales, SQLite y configuraciones siguen el procedimiento de [continuidad operativa](continuous-operation.md).

Las pestañas de Cinema Recorder actualizadas notifican actividad mientras graban, están en pausa o finalizan el archivo. El contador usa los reportes recientes y pierde visibilidad si una pestaña queda fuera de línea. Un cero comunicado nunca autoriza una parada.

Para ensayar recuperación de los metadatos, usa una carpeta nueva. El script verifica el manifiesto y la integridad SQLite antes de entregar la copia.

```powershell
python -B .\tools\captia-local-v2\operation_backup.py restore <archivo.zip> <carpeta-nueva>
```

El ZIP no copia videos ni ficheros de credenciales. Las credenciales cifradas con DPAPI dentro de las bases requieren el usuario y la estación originales.

## Validación

El reporte de Windows se puede comprobar de forma independiente con `powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/captia-local-v2/SUPERVISAR-CAPTIA.ps1 -Report`. En la estación se observaron escuchas en 8766, 8767, 8768 y 11434 y dos candidatos CONNECT. El diagnóstico no termina procesos. Verifica ambos candidatos con la configuración local antes de cerrar el agente sobrante.
