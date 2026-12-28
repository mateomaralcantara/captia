# Evidencias de Fase 1
Entorno Linux desechable, Python 3.12.16, FFmpeg 7.1.6-0+deb13u1.
- python3 -B -m unittest -v test_broadcast: 3 pruebas correctas (guardas, RTMP, watchdog sin datos).
- Salida FFprobe del receptor: H.264/AAC, 1280x720, 4.030999 s, 100 frames del codificador.
- python3 -B test_broadcast_http.py: servidor CAPTIA real HTTP 200 en salud, HTML de recorder, sesión, fragmentos y finalizar; POST sin token 403. Receptor H.264/AAC, 100 frames, 4.030999 s.
- python3 -B -m py_compile server.py captia_broadcast.py: correcto. Node --check de scripts inline: correcto.
- Los ocho SHA-256 de MonSEO estable coinciden.
- test_broadcast_browser.py: se intentó; Chromium del entorno no tiene binario ejecutable subyacente. No se verificó canvas real con navegador, cámara/micrófono, ni la PC Windows de Martín.
- No se ejecutó validación completa cloud, emisión remota, 1080p, multistream, pérdida de red real, grabación simultánea, 1/4/8/24h ni medición en el i5.
Resultados sintéticos son mediciones reales de un flujo de ensayo, no producción. No se declara certificación de fase 1 hasta validar el navegador.

El workflow de la rama ejecuta también el smoke real de Chromium con navegador instalado; resultado remoto pendiente. Playwright 1.62.0 solo en CI de prueba.
