# CAPTIA CONNECT 2.0 · piloto técnico

## Para producción audiovisual

En Cinema Recorder Cloud, el operador abre Vincular por QR. El teléfono escanea el enlace en el navegador que usará para transmitir. Ambos comparan los ocho caracteres antes de confirmar. El operador puede rechazar con Revocar. En el móvil elige cámara, micrófono o ambos y pulsa Autorizar y transmitir. Mantén la página visible. Detener apaga la captura. Para volver, abre /mobile/index.html en el mismo navegador. Si la instalación usa otro almacén de cookies, repite la vinculación.

El monitor local puede producir eco. Usa auriculares. La mezcla empieza silenciada. Asigna vídeo a cam1 o cam2 y activa la mezcla de cada micrófono deseado. La toma ISO se descarga aparte y ocupa memoria hasta recargar. Usa tomas cortas. WAB continúa disponible como opción local. No ofrecer todavía garantías de capacidad, grabación prolongada o funcionamiento entre redes.

## Operación

- Base main a923c51. El adaptador se inyecta solo en Cinema Cloud. La autenticación del operador usa la sesión de CAPTIA y la pertenencia activa a la organización. El propietario del enlace es el usuario que lo generó.
- Aplicar supabase/migrations/20261220000100_connect_av.sql una vez en una base aislada. Es un esquema privado con RLS sin políticas permisivas. El servidor accede como propietario de las tablas. No otorgar acceso a los roles de navegador. Las consultas del servidor son responsables del aislamiento. Los eventos de estado se guardan en captia_av.audit.
- Configurar en el proyecto web existente, solo en Preview, CONNECT_DATABASE_URL con TLS verificado y rol dedicado, CONNECT_STUN con una URL stun, CONNECT_TURN con URLs turn o turns separadas por comas y CONNECT_TURN_SECRET para TURN REST. Usar CAPTIA_STAGING_API_URL y Auth de pruebas. No reutilizar secretos de producción. Sin TURN las redes restrictivas pueden fallar.
- POST /api/av transporta SDP por HTTPS. Sondeo cada 1,8 s más tiempo de respuesta, sin reenvío de medios por Next. El QR lleva 32 bytes aleatorios en el fragmento y caduca en tres minutos. La cookie móvil Secure HttpOnly se rota en uso cuando restan menos de veinte días de treinta. El identificador de generación invalida respuestas anteriores. Solo una consola por propietario. Revocar requiere que los clientes reciban el cambio. No existe corte forzoso del transporte entre clientes modificados.
- Antes de comercializar, limitar solicitudes y QR por cuenta, purgar SDP y registros vencidos, comprobar desactivación de miembros, rotación y recuperación tras pérdida de respuesta. Medir coste del sondeo y del relay. Falta sincronización entre relojes de fuentes distintas.
- Reversión mediante el despliegue web anterior, retirando las variables CONNECT del entorno. Conservar el esquema y la auditoría. Revocar primero las vinculaciones activas. No cambiar el dominio hasta aprobar Preview.

## Evidencia reproducible

Con Node 24, pnpm y PostgreSQL local desechable, aplicar la migración anterior. Instalar dependencias con pnpm install --frozen-lockfile. Desde apps/web definir CONNECT_DATABASE_URL para postgres en 127.0.0.1 con puerto explícito. Usar Chromium de Playwright o indicar su ejecutable con CHROME. Ejecutar node test/av-smoke.mjs. Los dos contextos usan captura sintética y WebRTC real. Playwright deriva POST directamente a exchange. El ensayo no incluye Next, Auth, cookies, escaneo óptico, compositor ni redes externas.

| Criterio | Puntos obtenidos | Máximo |
|---|---:|---:|
| Canje concurrente de un solo uso | 8 | 8 |
| Denegar aprobación de otro usuario y otra organización en PostgreSQL | 8 | 8 |
| Vídeo en avance y pista de audio recibida, un emisor Chromium | 10 | 10 |
| Generación de archivo ISO mayor de 1000 bytes | 4 | 4 |
| Revocación y retirada del stream móvil | 5 | 5 |
| HTTPS, QR óptico, Auth, cookies, RLS por rol y renovación | 0 | 15 |
| Android, iPhone, Chrome, Edge, Safari y PWA instalada | 0 | 10 |
| Redes externas, TURN, reconexión y diagnóstico | 0 | 10 |
| 1/2/4/8 equipos físicos y consumo | 0 | 10 |
| Composición, audio audible, sincronía, reproducción y Supra Studio | 0 | 15 |
| Preview y reversión ensayada | 0 | 5 |
| **Total de evidencia local** | **35** | **100** |

Para cada plataforma repetir con 1, 2, 4 y 8 dispositivos durante 30 minutos por Wi-Fi y datos móviles. Registrar versión, RTT, FPS, pérdidas y bytes con getStats, CPU y RAM del proceso y bytes facturados por el relay multiplicados por su tarifa. Forzar relay en pruebas, cortar red, cambiar de operador, revocar y comprobar el cese de pistas. Medir desfase con una claqueta al comienzo y final de programa e ISO. Importar el programa en Supra Studio, reproducirlo y comparar duración y pistas. Conservar resultados fuera de Git.