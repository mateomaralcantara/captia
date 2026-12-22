## Actualización local en Windows

El worktree de integración prepara las actualizaciones. El supervisor ejecuta la única instalación activa en captia/tools/captia-local-v2. El origen de navegador se mantiene en http://127.0.0.1:8766. Usar el mismo perfil para recuperar escenas de IndexedDB.

- Arranque de la instalación existente desde captia con `./ENCENDER-CAPTIA.ps1`.
- Desde captia-6.0, ejecutar `./CAPTIA.ps1 -Action Update` con el candidato revisado y limpio. Ejecuta pruebas, comprueba la inactividad, guarda la configuración y los archivos que cambiarán, respalda las bases y ensaya la recuperación. Actualiza el código local y verifica las pantallas, MonSEO, FFmpeg y los identificadores del catálogo. Si falla el arranque o la comprobación, revierte el código mediante el supervisor. Nunca restaura automáticamente datos de usuario sobre los actuales. Revisar los respaldos en %LOCALAPPDATA%/CAPTIA/Updates. No aplica migraciones, cambios de infraestructura ni despliegues web.
- Hacer la actualización sin sesiones de captura abiertas. Tras un corte eléctrico durante el mantenimiento, revisar el archivo maintenance y la carpeta previous antes de reanudar el servicio.

## Prueba física de aceptación

1. Conectar la Sony ZV-E10 en transmisión USB o por capturadora. En Cinema Recorder seleccionar la fuente real y confirmar imagen continua y encuadre. Usar auriculares.
2. Probar cada micrófono por separado y confirmar medidor, silencio y ausencia de saturación. Conectar el teléfono WAB y comprobar que solo se oye una señal.
3. Compartir una ventana sin datos privados. Grabar 30 segundos alternando cámara y pantalla. Dar una palmada al inicio y al final. Finalizar y reproducir el archivo completo para revisar sincronía y continuidad.
4. Abrir una escena anterior sin sobrescribirla. Importar la nueva toma en Studio, recortar y exportar un fragmento. Revisar la exportación y preparar un borrador en Publisher sin enviarlo.
