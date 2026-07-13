"""Configuración para desarrollo local. Prioriza una buena DX sobre la seguridad."""

from .base import *  # noqa: F401,F403

DEBUG = True

ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
