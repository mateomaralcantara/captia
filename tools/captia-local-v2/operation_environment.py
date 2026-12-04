"""Environment policy shared by both local publishing paths."""

import os


def require_live_publication():
    # Preserve existing installations. Explicit development/staging modes fail closed.
    if os.environ.get("CAPTIA_ENVIRONMENT", "production") != "production":
        raise ValueError("La publicación remota está deshabilitada en este entorno")
