# CAPTIA CONNECT 2.0 · piloto técnico

## Para producción audiovisual

En Cinema Recorder Cloud, el operador abre Vincular por QR. El teléfono escanea el enlace en el navegador que usará para transmitir. Ambos comparan los ocho caracteres antes de confirmar. El operador puede rechazar con Revocar. En el móvil elige cámara, micrófono o ambos y pulsa Autorizar y transmitir. Mantén la página visible. Detener apaga la captura. Para volver, abre /mobile/index.html en el mismo navegador. Si la instalación usa otro almacén de cookies, repite la vinculación.

El monitor local puede producir eco. Usa auriculares. La mezcla empieza silenciada. Asigna vídeo a cam1 o cam2 y activa la mezcla de cada micrófono deseado. La toma ISO se descarga aparte y ocupa memoria hasta recargar. Usa tomas cortas. WAB continúa disponible como opción local. No ofrecer todavía garantías de capacidad, grabación prolongada o funcionamiento entre redes.

## Preview compartida

Reservar una organizacion interna de Captia y un operador de pruebas sin acceso a datos reales. Configurar CONNECT_TEST_ORG_ID y CONNECT_TEST_USER_ID como UUID en minusculas solo en Preview. Sin ambos valores se deniega el intercambio. El servidor comprueba la membresia activa tambien al canjear el QR y consultar desde el movil. Mantener produccion deshabilitada. No utilizar service_role como credencial de Preview.

Desde la raiz del piloto, con PostgreSQL desechable en 127.0.0.1 puerto 57439 y directorio .testpg-av, ejecutar node apps/web/test/av-shared.mjs. Crea bases locales aleatorias y conserva la copia previa y la restaurada. Los permisos ampliados de service_role solo simulan un backend privilegiado en el laboratorio. La copia local no sustituye el respaldo remoto. Verificar por separado el rol dedicado, el acceso HTTPS, el QR optico y una toma con camara y microfono fisicos antes de promover.

## Operación

- Base main a923c51. El adaptador se inyecta solo en Cinema Cloud. La autenticación del operador usa la sesión de CAPTIA y la pertenencia activa a la organización. El propietario del enlace es el usuario que lo generó.
- Ensayar supabase/migrations/20261220000100_connect_av.sql en PostgreSQL local. En Captia compartido, verificar primero que Auth, API y PostgreSQL corresponden al mismo proyecto, revisar las migraciones pendientes y disponer de respaldo y restauraci?n comprobados. Es un esquema privado con RLS sin políticas permisivas. El rol dedicado necesita USAGE en core y captia_av, SELECT de membres?as y organizaciones, SELECT, INSERT y UPDATE en device e INSERT en audit. Con RLS requiere pol?ticas restringidas al usuario y organizaci?n de prueba antes de habilitar Preview. No otorgar acceso a los roles de navegador. Las consultas del servidor son responsables del aislamiento. Los eventos de estado se guardan en captia_av.audit.
- Configurar en el proyecto web existente, solo en Preview, CAPTIA_STAGING_CONNECT_DATABASE_URL con TLS verificado y rol dedicado, CONNECT_STUN con una URL stun, CONNECT_TURN con URLs turn o turns separadas por comas y CONNECT_TURN_SECRET para TURN REST. Usar CAPTIA_STAGING_API_URL, CAPTIA_STAGING_SUPABASE_URL y CAPTIA_STAGING_SUPABASE_PUBLISHABLE_KEY de pruebas. La ejecuci?n local usa CONNECT_DATABASE_URL. No reutilizar secretos de producción. Sin TURN las redes restrictivas pueden fallar.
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
## Segunda ronda de laboratorio

El cliente reinicia la negociación ante fallo de ICE o cierre del transporte móvil mientras mantiene el permiso y la captura. Una desconexión breve tiene seis segundos de margen. La pérdida prolongada de señalización detiene la captura. En una nueva visita el usuario debe volver a pulsar Autorizar y transmitir. La consola conserva las asignaciones de vídeo y la selección de mezcla durante la recuperación. Verificar estas dos últimas funciones en Cinema real.

Desde apps/web, en el mismo entorno local que av-smoke, ejecutar node test/av-capacity.mjs. Este ensayo añade emisores hasta 1, 2, 4 y 8 y comprueba bytes de audio, fotogramas decodificados y el par ICE seleccionado. Cierra el transporte del primer móvil y exige una conexión nueva sin QR. Se observaron rutas host a host en las cuatro etapas. Con ocho fuentes el RTT de las muestras estuvo entre 1 y 29 ms. Esto mide transporte local, no retardo audiovisual ni capacidad sostenida.

Se observaron candidatos srflx con stun:stun.cloudflare.com:3478, valor predeterminado configurable. En un ensayo separado con un emisor y un relay UDP temporal en una interfaz privada del equipo se observaron candidatos relay en ambos extremos, audio, vídeo y recuperación con RTT de 3 ms. La variante sobre loopback agotó el tiempo de espera. No se probó Internet entre redes ni se provisionó TURN público.

Para reproducir el relay solo en laboratorio aislado, instalar desde la raíz npm install --prefix .testpg-turn --no-save --ignore-scripts node-turn@0.0.6 y definir TEST_TURN_IP con la interfaz privada del banco de pruebas antes de ejecutar el ensayo de capacidad. El servidor temporal recibe las credenciales directamente del ensayo. Esto no verifica la integración TURN REST de coturn. Para evaluar un relay administrado por el operador, omitir TEST_TURN_IP, configurar CONNECT_TURN y CONNECT_TURN_SECRET y definir FORCE_RELAY=1. No usar el servidor de laboratorio en producción.

El enlace válido nace en /produccion/recorder-pro mediante Vincular por QR. La ruta /mobile/index.html sin fragmento solo recupera una autorización existente. No copiar el fragmento del QR en registros o documentación.
