# Evidencia externa pendiente

external_contracts.py ofrece ocho adaptadores locales de exportaciones. FIELDS define las columnas exactas. Para consumirlos se llama a adapt(id, filas, authorization=referencia, scope=identificador). La referencia es el número de permiso, nunca una clave. Validar la firma, vigencia, cuenta y alcance fuera del adaptador. verified permanece en falso. No hay cliente de red ni operación de publicación. Usar fechas ISO, instantes con zona horaria y datos mínimos sin información personal. El responsable del acceso debe cotejar el original con la exportación antes de acreditar puntos.

| ID | Autorización y alcance de scope | Prueba real para acreditar |
|---|---|---|
| 02 | Titular de CAPTIA, inventario de módulos y acceso de lectura por deployment a configuración, versiones y matriz de roles | Comparar permisos esperados y efectivos por módulo y despliegue, con evidencias de acceso permitido y denegado |
| 04 | Licencia del corpus por corpus, competidores, fechas, formatos y métricas autorizadas | Reproducir comparación con piezas deduplicadas, ventana y unidades comunes, documentar cobertura y sesgos |
| 06 | Derechos sobre piezas y variantes, permiso de lectura de rendimiento por task | Unir huella del audiovisual, recomendación y variante expuesta. Comparar exposición y resultados en una ventana común |
| 12 | Aprobación editorial por huella y destino, titular de cada account y permiso oficial de publicación por plataforma en una sesión futura expresamente autorizada | Cotejar solicitud aprobada, clave de idempotencia, recibo y objeto remoto por destino. Verificar que no haya duplicados. Esta entrega solo admite recibos exportados |
| 13 | Lectura oficial de estado y catálogo por account | Vincular recibo con ID remoto, estado y fecha. Resolver pendientes, retiradas, discrepancias y duplicados con el registro oficial |
| 14 | Lectura oficial de analítica por account, plataformas, fechas, métricas y zona horaria | Importar todas las páginas del intervalo y reconciliar totales y días con el panel oficial. Distinguir métricas ausentes y ceros |
| 15 | Autorización de experimento y medición por study, hipótesis, métrica y ventana fijadas previamente | Usar monseo_ab con 2 a 16 pares, registrar asignación previa a exposición, verificar brazos y cruces, calcular efecto e incertidumbre con datos reales |
| 17 | Autorización de seguimiento por study y cohortes, horizonte y fuente registrados antes del inicio | Usar monseo_studies con cohortes equilibradas de 2 a 50 reservas por brazo. Esperar el horizonte de 1 a 90 días, medir pérdidas y evaluar resultados futuros sin selección retrospectiva |

Para 18 reutilizar recibos y observaciones de 12 a 14. Un resultado importado no acredita por sí solo una ejecución externa. Las notas antiguas ya sobrescritas antes de la migración solo se pueden recuperar de respaldos autorizados.

Para 23 se necesita una sesión interactiva con lector de pantalla real. Recorrer la aplicación con Tab, Mayús+Tab, Enter, Espacio y flechas. Registrar versión del lector, nombres, estados, mensajes de error y éxito, foco tras recarga, navegación en ambos sentidos y ausencia de trampas. Para 26 falta comprobar el servidor integrado, permisos efectivos de archivos, aislamiento de datos entre operadores, límites bajo carga, canales de salida y manejo de credenciales en el entorno autorizado. No repetir verificaciones ya documentadas.
