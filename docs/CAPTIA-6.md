# CAPTIA 6.0

Candidata local en `integration/captia-6.0`. La rama de referencia es `origin/main`. El servicio local usa http://127.0.0.1:8766 y el dominio previsto es https://captia.monseoweb.com. Mantener las conexiones del proyecto Supabase Captia existente.

## Operación

Desde PowerShell en la raíz del repositorio, usar `./CAPTIA.ps1` con una acción.

- `-Action Check` consulta main y muestra los commits pendientes sin instalarlos.
- `-Action Validate` inicia un servidor aislado, comprueba las ocho pantallas y Voice Lab, renderiza una composición y ejecuta las pruebas Python y de duración en Node. Requiere Python, FFmpeg, FFprobe y Node.
- `-Action Package` exige una rama limpia y valida antes de exportar el commit a LocalAppData/CAPTIA/Candidates. Conservar el SHA-256 mostrado. Es un archivo de código para revisión.
- `-Action Start` reutiliza ENCENDER-CAPTIA y la tarea CAPTIA Infrastructure. Usar únicamente en la instalación definitiva. El supervisor gestiona el servidor y CONNECT.

## Antes de activar

Revisar los cambios del candidato y los hashes de monseo_stable.lock. El arranque exige los ocho archivos protegidos. Conservar la configuración del supervisor, CAPTIA_DATA, los perfiles de navegador y las credenciales. Verificar restauración de medios, proyectos y bases de datos en una ubicación aislada. Comprobar cámara, micrófono, escenas, WAB, CONNECT móvil, dominio y permisos de las cuentas de publicación. Mantener el servicio existente hasta completar estas comprobaciones. No aplicar automáticamente migraciones ni reemplazar carpetas de datos.

## Procedencia

Los PR 1, 3, 4 y 5 estaban integrados en main. Se incorporaron localmente el PR 2, la cadena 6 a 13, CONNECT Cloud y los cambios de MonSEO, Studio y Publisher. La versión avanzada de Cinema y su mezclador proceden de 6e99d58. Comparar perfiles y escenas antiguas antes de retirar las variantes locales. El laboratorio tools/monseo_candidate se conserva separado de la ruta estable.
