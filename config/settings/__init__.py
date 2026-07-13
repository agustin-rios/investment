"""Elige el módulo de settings según DJANGO_ENV (por defecto, 'local')."""

import os

if os.environ.get("DJANGO_ENV") == "production":
    from .production import *  # noqa: F401,F403
else:
    from .local import *  # noqa: F401,F403
