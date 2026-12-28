# Arquitectura
Fase 1: Cinema Recorder -> canvas.captureStream(25) + master.stream audio -> MediaRecorder WebM VP8/Opus -> POST secuenciado autenticado -> cola acotada Python -> FFmpeg stdin (demux WebM, pipe whitelist) -> H.264/AAC FLV por RTMP a 127.0.0.1:1935/live/captia-test -> receptor FFmpeg de prueba.
Las pruebas usan patrón de color y tono de prueba; no se emite públicamente. El receptor se inicia separadamente; no se crea servidor multimedia adicional permanente.
Estado conectando hasta progreso de frames del codificador; ese progreso no certifica recepción en un servicio tercero. Cierre ordenado y watchdog.
Modos futuros: local (actual), híbrido (CONNECT autenticado + control web), cloud (worker persistente fuera de Vercel). Source, Composition, Audio, Encoding, Transport, Multistream, Recording y Reliability son capacidades de un mismo núcleo, no ocho nuevos servicios. 
Separar posteriormente contribución (WebRTC/SRT/RTMP ingest), distribución (RTMPS/SRT) y reproducción (HLS/WebRTC) con autorización. Mantener un solo repositorio. No introducir MediaMTX/LiveKit hasta decidir por capacidad y licencias.
