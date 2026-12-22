# Música local de SUPRA Studio

En **Biblioteca multimedia → Música**, usa **Importar recursos** o suelta archivos MP3, WAV, AAC, OGG o FLAC. Se aceptan hasta 150 MB por archivo. El selector admite varios archivos y abre una ficha por pista.

## Catálogo y derechos

El directorio de Studio está bajo CAPTIA_CLIPPER_HOME. En la configuración habitual es `E:\CAPTIA\Clipper\Studio`.

- **Music\Inbox** tiene seis subcarpetas, una por categoría. Con la pestaña Música abierta se revisan al entrar y cada 12 segundos. La lista de pendientes muestra archivos detectados directamente en cada subcarpeta.
- **Music\Library** guarda una copia por pista admitida. Los archivos originales se conservan. Para AAC, OGG y FLAC se genera un MP3 de escucha. FFmpeg usa el archivo de calidad original al exportar.
- **studio_assets** en el archivo de estado de CAPTIA conserva categoría, ánimo, duración, autor, procedencia, licencia, atribución, declaración de permisos, favorito, archivo y huella SHA-256. Para respaldar el catálogo hay que conservar tanto el estado como la carpeta de Studio.

Antes de incorporar una pista, completa su ficha y verifica los derechos de la composición y de la grabación. Conserva la evidencia y registra su referencia en la ficha. El programa registra la declaración del usuario. No valida licencias externas ni publica créditos automáticamente. Copia la atribución exigida en la publicación.

**Archivar** retira una pista del catálogo activo sin borrar el archivo ni afectar a los montajes existentes. El filtro **Archivadas** permite restaurarla. Para corregir datos abre **Ficha**.

## Mezcla

1. Usa **Escuchar** para previsualizar y **+ Música** para insertar en el cabezal. También puedes arrastrar la tarjeta hasta la pista Música.
2. Selecciona el clip musical para cambiar volumen, posición, duración, punto de entrada y fundidos en segundos. La entrada de fuente indica desde dónde empieza la lectura del archivo.
3. **Repetir hasta el final del video** ajusta la duración al montaje. Desactívalo para fijar una duración manual.
4. Para atenuar la música al exportar, activa **Ducking**. El compresor usa la energía de la banda de voz de los videos, la narración y el audio original. Otros sonidos en esa banda también pueden activarlo. Los efectos y otras pistas musicales no disparan el compresor.
5. En **Exportación y cola de renderizado**, confirma los derechos del montaje y exporta el MP4. Revisa la mezcla final antes de publicarla.

## Pruebas

Ejecuta `python -m unittest test_studio_music` para comprobar las categorías, los formatos y los permisos. Para la prueba de interfaz configura STUDIO_TEST_URL con la URL base de un servidor de pruebas aislado y ejecuta `python studio_music_check.py`. Requiere Playwright, Edge, FFprobe y FFmpeg con flite. Genera la composición desde cero y compara dos MP4, uno con ducking y otro sin él.
