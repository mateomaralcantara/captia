# CAPTIA QR Control Center 1.0

En **Cinema Recorder → Wireless Microphone Studio**, pulsa **Iniciar servicio WAB** si el servicio está apagado. Cuando WAB esté disponible, **Vincular teléfono** crea una sesión independiente por micrófono. CAPTIA detecta la IPv4 privada de la ruta predeterminada. En equipos con varios adaptadores se puede definir `WAB_IP` en el entorno antes de iniciar CAPTIA.

Cada tarjeta conserva el QR original de la sesión y muestra la cuenta regresiva durante 24 horas. **Capturar QR** abre una vista del original. Desde la tarjeta se puede ampliar a pantalla completa, descargar JPG de 2048 × 2048 a calidad 0.98, descargar PNG a la misma resolución o guardar el SVG original. También se puede copiar la imagen PNG, copiar el enlace o imprimir el QR. **Renovar** sigue creando una sesión nueva cuando el operador lo solicita.

**Abrir escáner QR** en Cinema y **Escáner QR** en CAPTIA 6.0 abren el mismo diálogo. Importa una imagen o pulsa **Autorizar y activar cámara**. Tras conceder el permiso, el selector identifica los dispositivos expuestos por el navegador. El diálogo libera sus pistas al leer un QR, cerrarse o salir de la página. Con una cámara de Cinema activa o una grabación en curso se puede usar la importación.

La decodificación usa `BarcodeDetector` si ofrece QR y recurre a jsQR 1.4.0, incluido con su licencia en `wireless-audio-bridge`. Las imágenes se leen en el navegador. El resultado aparece como texto y la condición de vinculación vigente requiere una coincidencia con una sesión activa conocida por Cinema. Los enlaces desconocidos y los esquemas rechazados carecen de acciones de navegación.

El arranque usa `POST /api/wab/start`, el token de sesión y los controles de host y origen de CAPTIA. El endpoint fija el ejecutable y el script en el servidor. Un bloqueo local serializa los arranques y WAB conserva la exclusividad de sus puertos. Los enlaces de vinculación usan fragmentos URL y WAB entrega las sesiones con `Cache-Control: no-store`. El SVG se conserva en la base privada de WAB y contiene la misma credencial visual que la imagen exportada.

## Respaldo

`wab-backups/qr-control-20261203-122225` contiene las copias previas de Cinema Recorder, CAPTIA 6.0, el servidor local y la carpeta WAB.

## Verificación

Ejecutado en Windows, con Chrome y servicios CAPTIA y WAB en puertos aislados.

| Prueba | Resultado |
| --- | --- |
| Sesiones WAB | 6 pruebas aprobadas. Incluyen vencimiento exacto a las 24 horas, recuperación del SVG sin invocar el generador, sesiones independientes, CORS y credenciales. |
| Servidor y flujo local existente | 8 comprobaciones aprobadas, incluidas importación, render 9:16, rangos HTTP, segmentación y exportación local. |
| Exportación e importación QR | Chrome descargó JPG, PNG y SVG, y decodificó los tres al reimportarlos. El SVG descargado coincidió byte por byte con el original. |
| Vista y salida | Se comprobó la vista ampliada y se verificaron las llamadas de impresión y portapapeles en Chrome mediante interceptación de esas interfaces. El portapapeles recibió un PNG de 2048 × 2048 y la impresión recibió el original. |
| Escáner y fuentes | Se decodificó un QR a través de una webcam virtual de Chrome. El valor `javascript:` se mostró como no permitido y la pista terminó. Durante una grabación, el escáner bloqueó la apertura de la webcam. |
| Inicio de WAB | Se rechazaron solicitudes sin token o con origen ajeno. El botón arrancó WAB, dos solicitudes simultáneas reutilizaron el servicio y una prueba directa comprobó que dos arranques devolvieron el mismo proceso. |
| Regresión de Cinema | QR estable tras recargar y reiniciar WAB, dos micrófonos WebRTC independientes, revocación, grabación audiovisual con ISO y grabación de solo audio. |

El ensayo utilizó audio y video virtuales. Quedan sin verificación física la webcam, el teléfono, el portapapeles del sistema y la impresora. La vista de pantalla completa se comprobó como diálogo de tamaño completo en Chrome sin interfaz.

Desde `tools/captia-local-v2`:

```powershell
python -B -m unittest discover -s wireless-audio-bridge -v
python -B test_local.py
$env:WAB_TEST_CHROME_FLAGS = '--no-sandbox'
node wireless-audio-bridge/test_browser.mjs 10.0.0.176
```

Sustituye la IP del ejemplo por la IPv4 privada local. La prueba de Chrome usa ffprobe, el Python de WAB con sus dependencias locales y un perfil aislado.
