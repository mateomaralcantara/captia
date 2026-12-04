# Política de MFA de CAPTIA

`CAPTIA_MFA_REQUIRED` se configura exclusivamente en el servidor NestJS de `apps/api`. Admite `true` y `false`. Si falta, el valor efectivo es `true`. Un valor distinto produce un error de configuración.

- `false` permite usar sesiones `aal1` para operaciones autorizadas de organizaciones, membresías y CONNECT. El usuario puede inscribir y verificar TOTP desde **Seguridad**.
- `true` exige `aal2` en esas operaciones. Si la cuenta ya tiene un factor verificado, el inicio con contraseña abre el desafío MFA. Una cuenta sin factor puede inscribirlo desde **Seguridad** o **Equipos**.
- **Cancelar TOTP** elimina únicamente inscripciones TOTP sin verificar de la cuenta actual, desde una sesión `aal1`. Los factores verificados conservan la protección de Supabase Auth, que requiere `aal2` para retirarlos.

## Despliegue

1. Desde `captia-connect`, aplica las migraciones pendientes en orden al proyecto Supabase que usa la API. Para una base que ya tiene el núcleo, son `20261203000100_connect.sql`, `20261203000200_production_workspace.sql` y `20261203000300_server_mfa_policy.sql`, aplicando solo las que falten en el historial. Usa el mismo rol propietario de `core.flag_enabled(text)` que utiliza `DATABASE_URL` en la API. En el despliegue actual se usa el rol lógico `postgres` de Supabase. La última migración sustituye funciones y conserva las filas existentes.
2. Define `CAPTIA_MFA_REQUIRED=false` en el entorno del **servidor API** correspondiente a la fase privada. Para una ejecución local, agrégalo al archivo `.env` del repositorio. Reinicia o vuelve a desplegar la API con el código de la rama.
3. Despliega la aplicación web desde la misma rama apuntando a esa API mediante su `CAPTIA_API_URL` existente. La web consulta `GET /v1/me` para obtener la política efectiva. En modo opcional, un inicio por contraseña debe dar `aal: "aal1"` y `mfaRequiredForAdmins: false`.
4. Con una cuenta que tenga los permisos correspondientes, crea una organización con membresía, administra un miembro, registra un equipo propio y abre un módulo de producción. Una cuenta de otra organización debe seguir sin acceso a sus equipos. Comprueba en auditoría que los eventos de la sesión por contraseña conservan `aal1`.
5. Para volver a exigir MFA, establece `CAPTIA_MFA_REQUIRED=true` o elimina la variable del servidor API y reinícialo. Las operaciones protegidas vuelven a exigir `aal2` sin una migración adicional.

La variable se transmite con alcance de transacción únicamente por la conexión de la API. Fuera de esa conexión de confianza, PostgreSQL exige MFA. La confirmación de correo continúa dependiendo de la configuración existente de Supabase Auth. El valor histórico de `core.feature_flags` para MFA se conserva como dato, y la función devuelve la política efectiva del servidor.
