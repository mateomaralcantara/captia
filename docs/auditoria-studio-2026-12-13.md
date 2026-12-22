# CAPTIA 6.0 · Auditoría de Supra Studio

13 de diciembre de 2026 · Windows · Python 3.13 · Edge sin interfaz · FFmpeg y FFprobe locales

Se evalúa el código de tools/captia-local-v2 en una instancia temporal. La puntuación mide cobertura demostrada. Los pesos son una propuesta de auditoría. Una función operativa pasó el caso indicado. Parcial significa que falta alcance o validación. Defectuosa requiere un fallo observado. Inexistente se limita a la interfaz de Studio inspeccionada. Cero por falta de prueba no implica que falte un motor externo.

| Área | Puntos | Estado y evidencia | Pendiente |
|---|---:|---|---|
| Multipista | 10/14 | Parcial. selection verificó selección múltiple, recorte, movimiento, duplicado, borrado, teclado y persistencia de identificadores. browser compuso V1 y capas SVG, JPG, PNG y WebP. | Validar dos vídeos simultáneos con audio y proyectos largos. |
| Efectos | 4/14 | Parcial. test_composite midió el fundido por píxeles. browser activó deshake y exportó H.264. | Medir reducción de movimiento, contrastar color y validar máscaras, transiciones entre clips y fotogramas clave visuales. |
| Tiempo | 8/10 | Parcial. speed exportó 0,5×, 1,5× y 2× y comprobó duración y píxeles. test_cache midió tono y duración, incluida una curva inversa para duración. | Comprobar orden de cuadros y sonido invertido en el MP4 final. |
| Imágenes | 6/8 | Parcial. photos produjo diez clips en 10,5 s a 1920×1080 con música audible en el segundo 8. browser midió RGB dominante en tres capas. | Exportación independiente de imagen retocada. |
| Audio | 8/12 | Parcial. music verificó H.264/AAC de 12 s, bucle, fundidos y atenuación RMS a 0,156 y 0,155 del nivel de referencia. browser midió RMS 1021 a 1 kHz con −6 dB. test_composite comprobó cabecera RIFF. | Validar graves y agudos, narración grabada y mejora de señal con afftdn. |
| Subtítulos locales | 0/6 | Parcial. studio_mix admite capa subtitle manual. | No se encontró transcripción en Studio ni whisper o faster_whisper en el Python probado. Falta verificar otros entornos. |
| Fondo y seguimiento | 0/7 | Inexistente en el flujo probado. | OpenCV importable por ruta, rembg ausente. Falta segmentación, seguimiento y reencuadre con pruebas de precisión. |
| Clipping | 0/6 | Parcial. browser importó por clipper-pro/upload. | No se ejecutó selección automática de segmentos sobre vídeo largo. |
| Plantillas | 0/4 | Parcial. studio-layers.js guarda plantillas de capa en el navegador. | Probar reutilización en otro proyecto y empaquetado con medios. |
| Animación generativa | 0/5 | Inexistente en Studio. | Identificar motor y modelos locales compatibles. El movimiento de fotos no acredita generación. |
| Cola y lotes | 6/8 | Parcial. browser verificó tres renderizados secuenciales en segundo plano. | recover marca como error los trabajos interrumpidos. Falta reanudación probada tras caída. |
| Integraciones | 0/6 | Parcial. server.py enlaza MonSEO y acepta clips en setup_post. | Sin prueba integral de MonSEO, ViralCine o publicación. No se hicieron envíos externos. |
| **Total** | **42/100** | | |

## Reproducción desde tools/captia-local-v2

Ejecutar cada orden por separado para iniciar con datos temporales vacíos. Requiere las dependencias locales del proyecto y Playwright con Edge.

```powershell
python studio_audit.py unit
python studio_audit.py selection
python studio_audit.py speed
python studio_audit.py music
python studio_photos_check.py
python studio_audit.py browser
```

La batería unit ejecutó ocho pruebas sin omisiones con servidor temporal. Los archivos sintéticos se eliminan al concluir. El equipo expuso cuatro procesadores lógicos. Se conservó la cola secuencial con dos hilos de codificación por segmento. No se midió GPU ni rendimiento sostenido en 4K.

## Cambios y límites

El lote HD ofrecía tres versiones pero intentaba enviar cuatro con un límite de tres. Se conservaron horizontal, vertical y cuadrado en el lote. 4:5 sigue disponible individualmente. Se corrigió durante las pruebas una regresión de guardado que añadía valores por defecto a clips intactos.

Tras arrancar con el código actualizado, seleccionar un clip V1 y buscar «Solo al exportar» junto a Temperatura. La estabilización y las tres bandas de EQ de −12 a +12 dB afectan al archivo final. No se simulan en el monitor. Con ganancias positivas conviene bajar el volumen para evitar saturación. El servidor anterior oculta estos controles hasta que cargue el código Python nuevo.
