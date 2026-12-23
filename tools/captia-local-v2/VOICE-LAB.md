# Cinema Recorder · Voice Lab (experimental)

## Uso inmediato
En Cinema Recorder > Voice Shield, activa tu micrófono y pulsa Calibrar ruido ambiente. Guarda silencio durante tres segundos. El umbral se calcula a partir del percentil 90 del nivel RMS + 8 dB, limitado al rango del control. Habla y revisa que no corte sílabas; ajusta manualmente si hace falta. La puerta no distingue voces.

En Voice Lab, el modo Limpieza de voz procesa fragmentos de 1 a 60 segundos en el navegador: paso alto 85 Hz, atenuación de agudos alrededor de 6,6 kHz y compresión 3:1. Compara antes/después y descarga WAV mono 48 kHz. No cambia la toma original ni el mezclador durante la grabación. El audio de comparación es una conversión mono, no el archivo original bit a bit. La limpieza no garantiza quitar ruido continuo ni personas que hablan.

## Extracción de hablante (opcional)
Solo en el servidor local, no en Vercel. No se instala automáticamente. Usa un entorno separado de CAPTIA. El contrato de integración corresponde al CLI de investigación [REAL-TSE/wesep-real-tse](https://github.com/REAL-TSE/wesep-real-tse). Sigue las instrucciones upstream para Python, dependencias y checkpoints; revisa licencias, origen de los pesos y ejecución en CPU antes de uso comercial. No se ha certificado ese motor en Windows, ni su aislamiento acústico, ni que funcione totalmente sin red. No uses material confidencial hasta auditarlo.

Crea `voice-lab.json` en CAPTIA_DATA (por defecto `tools/captia-local-v2/data`), fuera del control de versiones. Ejemplo (ajusta rutas):
```json
{
  "python": "C:/CAPTIA-Voice/.venv/Scripts/python.exe",
  "engine": "C:/CAPTIA-Voice/wesep-real-tse",
  "model": "C:/CAPTIA-Voice/model"
}
```
El directorio del motor debe contener evaluate.py y el del modelo avg_model.pt y config.yaml. El servidor vuelve a leer la configuración en cada solicitud. El estado "archivos presentes" no garantiza compatibilidad ni dependencias instaladas.

Prueba primero con una referencia de 3–30 segundos de tu voz sola y una mezcla de 1–60 segundos con otra persona (con permiso). Se convierte a WAV PCM16 mono de 16 kHz. CAPTIA ejecuta el CLI en un proceso separado, con límite de 180 segundos y una extracción a la vez. Los WAV temporales se eliminan al terminar normalmente o ante errores manejados. No se envía audio a una API externa desde CAPTIA. No se conserva la referencia como perfil; el navegador conserva las preescuchas hasta cambiar archivo/modo o cerrar la página. Descarga manualmente el resultado. No se integra aún en tiempo real.

Evalúa falsos positivos, pérdida de sílabas, interferencia de otras voces y velocidad. Si no hay salida válida, CAPTIA muestra un error, no sustituye silenciosamente el resultado por la mezcla.

## Pruebas
`python -B -m unittest test_voice_lab` verifica entradas, contrato con un ejecutable simulado, errores, concurrencia y timeout. No prueba neuronas, modelo ni fidelidad acústica. Antes de usar en producción, realiza pruebas de audio reales y de rendimiento en tu PC.
