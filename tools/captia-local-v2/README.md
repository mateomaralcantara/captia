# CAPTIA 6.0 2.0 — laboratorio privado local

Entrega incremental para Windows/Linux. No es una reescritura del backend NestJS ni una migración de Supabase. El HTML reemplaza el prototipo bajo `docs/prototipo/` y el servicio local se instala separadamente. El instalador conserva el HTML original y se niega a sobrescribir una instalación existente. No subas copias de respaldo, videos ni credenciales a GitHub.

## Inicio
1. Instala Python 3.10+ y FFmpeg (incluye ffprobe y libx264). Comprueba `python --version`, `ffmpeg -version` y `ffprobe -version`.
2. En PowerShell, desde la carpeta extraída: `powershell -NoProfile -ExecutionPolicy Bypass -File .\INICIAR-CAPTIA.ps1`.
3. Abre http://127.0.0.1:8766/ . El servidor debe mantenerse encendido. También puedes ejecutar `python server.py`.
4. Para integrar en tu copia de CAPTIA: `powershell -NoProfile -ExecutionPolicy Bypass -File .\INSTALAR-EN-PROYECTO.ps1` . El script utiliza la ruta indicada en el chat por defecto; permite `-Proyecto` para cambiarla.

## Funciones
- Media: importación real al disco, análisis de duración y resolución, reproducción con soporte de rangos HTTP.
- Studio: recorte temporal, vista previa del original, ajuste 9:16/16:9/1:1 con bandas si hace falta, exportación MP4 H.264/AAC. No es un editor multipista; la previsualización no aplica en vivo el reencuadre de salida.
- Clipper: segmentación por duración (hasta 20 por solicitud), no detección semántica IA. Cada trabajo se ejecuta secuencialmente.
- Creator: almacenamiento de ideas/guiones escritos manualmente.
- Publisher: borradores, aprobación explícita de derechos y destino, programación local, exportación de paquetes con video y metadatos. YouTube opcional. Instagram, Facebook, TikTok: preparación manual, sin envío automático.
- Android: detecta dispositivos ADB existentes y abre scrcpy (instala ambas herramientas y autoriza el dispositivo). No crea emuladores ni simula SIMs.
- Harness: cola local y eventos. Modelos/agentes LLM, correo, VoIP, VPN, Supabase, analítica remota, streaming web y aprovisionamiento Android quedan pendientes.

## YouTube opcional
Activa YouTube Data API v3 en Google Cloud y crea credenciales OAuth tipo escritorio. Conserva el archivo client_secrets.json fuera del repositorio. Instala `python -m pip install -r requirements-youtube.txt` y ejecuta `python youtube_auth.py C:\ruta\client_secrets.json`. Se muestra el canal autorizado; copia su ID y confirma con SI. El token se conserva en data/credentials (no se comparte). Un único canal/token a la vez. En Publisher selecciona YouTube, ID de canal, visibilidad y declaraciones pertinentes. Empieza con privado. La API y el estado de tu cuenta determinan si se acepta la carga y la visibilidad efectiva. Una carga aceptada no garantiza que ya esté visible. Si hay un fallo ambiguo, revisa YouTube Studio antes de repetir: no existe reintento automático. Revisa políticas y cuotas: https://developers.google.com/youtube/data/reference/rest/v3/videos/insert .

## Seguridad y operación
Servicio de un solo operador en 127.0.0.1, validación Host/Origin y token anti-CSRF en escrituras. No desplegar en red pública. Protege la carpeta data con permisos del sistema operativo. No hay login multiusuario. Ejecuta una sola instancia por carpeta de datos. No borres data al actualizar. El servidor conserva estado JSON de manera atómica; render interrumpido pasa a error y publicación interrumpida pasa a revisión. Sin automatización de cuentas, spam ni verificación telefónica de terceros. Los videos importados se copian y requieren espacio adicional; vigila el espacio libre.

## Datos y salida
`data/media/` originales y clips, `data/exports/` paquetes, `data/state.json` estado, `data/credentials/` credenciales. Puedes cambiar la ubicación antes de arrancar con `$env:CAPTIA_DATA = 'D:\CAPTIA-DATA'`. Para cambiar el puerto, ajusta CAPTIA_PORT (el enlace file:// utiliza el predeterminado 8766). Para restaurar el prototipo anterior, copia manualmente el archivo .backup-* a su nombre original después de cerrar el servidor.

## Prueba reproducible
Ejecuta `python test_local.py` con FFmpeg instalado. Usa una carpeta temporal y no llama a redes sociales.

## Integración incremental
El prototipo original se conserva y enlaza a este motor. No ejecutar el instalador antiguo que reemplaza el HTML.

## CAPTIA CONNECT

Con la migración de CONNECT aplicada en CAPTIA CLOUD, abre Producción con una sesión MFA y registra un equipo en tu organización. Copia la credencial que aparece al registrarlo, configúrala en ese equipo como variable de entorno `CAPTIA_CONNECT_TOKEN` y ejecuta `python captia_connect.py`. Puedes especificar otro origen HTTPS de CAPTIA API mediante `--api`. El agente imprime la carpeta de trabajo y solo inicia conexiones HTTPS salientes.

Copia a `inbox` del equipo los videos autorizados. Los nombres admiten letras ASCII, números, guiones o guiones bajos y las extensiones MP4, MOV, MKV o WebM. Las exportaciones aparecen en `exports` dentro del directorio del equipo. Los perfiles creados en CONNECT se guardan en el SQLite del mismo equipo. El diagnóstico comprueba herramientas instaladas y disponibilidad de Ollama. Los guiones requieren el modelo local `qwen3:1.7b`.

### Vincular una biblioteca de CAPTIA LOCAL existente

Deja CAPTIA LOCAL encendido. Detén únicamente `captia_connect.py` con `Ctrl+C` en su consola o detén la tarea que lo ejecuta. Actualiza el repositorio con `git pull --ff-only origin main` y vuelve a ejecutar el agente desde `tools/captia-local-v2`, con la misma variable `CAPTIA_CONNECT_TOKEN` y los mismos argumentos `--api` y `--workspace` que ya usabas (si aplican). Para la instalación estándar:

```powershell
python captia_connect.py --link-local (Resolve-Path .\data).Path --local-port 8766
```

Si el servidor local usa `CAPTIA_DATA` o `CAPTIA_PORT` personalizados, indica la carpeta y el puerto que usa esa instancia. El agente verifica que el servidor de loopback sirve esa carpeta y crea `.captia-connect-device`, que vincula la biblioteca a la credencial existente. Solo ese equipo puede usar ese vínculo. CAPTIA LOCAL conserva el control de sus archivos y bases; CONNECT reutiliza sus contratos mediante una lista de operaciones autorizadas. El modo sin `--link-local` mantiene su biblioteca aislada. Las tareas antiguas que usan `inbox` y `exports` conservan ese espacio dedicado.

En CAPTIA CLOUD, abre Producción, selecciona el equipo y pulsa **Actualizar estado**. La consola debe indicar **Biblioteca local vinculada** y reflejar los medios, clips y motores de CAPTIA LOCAL. Para comprobar el agente con bibliotecas desechables, ejecuta `python -m unittest test_connect test_workspace`.
