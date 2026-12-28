# CAPTIA Broadcast Engine 1.0 — auditoría de Fase 0
Base auditada: main 50c019e2e9206afac60a14da7bb1148c8ae226f7.
Inspección del árbol y fuentes; no se auditó cada línea de todo el monorepo.

| Componente | Existente | Decisión |
|---|---|---|
| Cinema Recorder (recorder-pro.html) | canvas compositor, escenas, PiP, virtual set, pantalla, MediaRecorder, marcadores y disco | Reutilizar canvas y salida master; no crear otro compositor |
| cinema-mixer.js | AudioContext, bus, compresor, limitador, ganancias, monitor, canales | Reutilizar master.stream; DSP adicional pendiente |
| cinema-wab.js y WAB | QR/sesiones, recepción WebRTC, recuperación | Reutilizar para corresponsales, validar fuera de LAN |
| captia_recorder.py | importación y finalización de contenedor | No reemplazar, grabación simultánea pendiente |
| captia_studio.py / Supra | edición, exportación FFmpeg y biblioteca | Usar para postproducción, no para codificar directo |
| captia_link.py / Clipper | captura y registro de URL autorizada, descargas | No asumir que una captura de archivo es ingest en vivo al compositor |
| captia_publisher.py / Publisher | publicación/campañas | Integración posterior; no confundir publicación de archivos con RTMP |
| server.py | HTTP loopback, token y Origin para POST, supervisor, FFmpeg PATH, registro de actividad | Añadir rutas de prueba y contar emisión como operación activa |
| CONNECT 2.0, captia_connect.py, apps/web/lib/av.ts, mobile/av.js | sesiones nube, WebRTC, ejecución local supervisada; pruebas documentadas | Reusar contratos, validar relé y control remoto antes de activar |
| Harness | operaciones, campañas y revisión | Agentes Live News pendientes; sin ejecución autónoma de nuevos feeds |
| Vercel | plano web, assets/portal; no proceso persistente FFmpeg | No ejecutar encoder permanente en funciones serverless |
| Supervisor | heartbeat y tareas locales, protección actualización por actividad | Reportar estado del motor al endpoint de actividad existente |
| OBS | WebSocket opcional heredado | Se conserva; ruta Broadcast sin dependencia de OBS |

Riesgos: captura canvas dependiente de pestaña, VP8->H.264 recodificación en CPU, memoria de colas, desconexión, estado ambiguo de publicación remota, derechos de fuentes, aislamiento multiusuario, almacenamiento y licencias. La primera prueba está restringida a loopback, una sesión, 720p/25fps, máximo diez minutos. No se certifica 24h ni PC física.
