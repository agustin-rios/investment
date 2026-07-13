"""
Exception handler estilo HackSoft Django-Styleguide.

Normaliza todas las respuestas de error de la API a la forma:

    {"message": "...", "extra": {...}}

en lugar de dejar pasar tracebacks (500) o el formato por defecto de DRF.
"""

from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.serializers import as_serializer_error
from rest_framework.views import exception_handler


class ApplicationError(Exception):
    """Error de negocio esperado, pensado para ser mostrado al cliente de la API."""

    def __init__(self, message: str, extra: dict | None = None):
        super().__init__(message)
        self.message = message
        self.extra = extra or {}


def custom_exception_handler(exc, ctx):
    if isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError(as_serializer_error(exc))

    if isinstance(exc, Http404):
        exc = exceptions.NotFound()

    if isinstance(exc, PermissionDenied):
        exc = exceptions.PermissionDenied()

    response = exception_handler(exc, ctx)

    if response is None:
        if isinstance(exc, ApplicationError):
            return Response(
                {"message": exc.message, "extra": exc.extra},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return response

    if isinstance(exc, exceptions.ValidationError):
        # Acá response.data YA es el dict {campo: [errores]} (o
        # {"non_field_errors": [...]}): DRF solo envuelve en "detail" las
        # excepciones cuyo .detail es un string simple (404, 403, etc.), no
        # las que traen una lista/dict de errores como ValidationError. Hay
        # que guardar esos errores antes de reemplazar response.data, o se
        # pierden (bug: antes `response.data.get("detail", "")` siempre daba
        # "" acá, porque nunca hubo una key "detail").
        fields = response.data
        response.data = {"message": "Validation error", "extra": {"fields": fields}}
        return response

    if isinstance(response.data, list):
        response.data = {"detail": response.data}

    response.data = {"message": response.data.get("detail", ""), "extra": {}}
    return response
