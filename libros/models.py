
from django.db import models
from django.conf import settings


class Libro(models.Model):
    titulo = models.CharField(max_length=200)
    autor = models.CharField(max_length=150)
    isbn = models.CharField(max_length=20, unique=True)
    fecha_publicacion = models.DateField()
    disponible = models.BooleanField(default=True)

    def __str__(self):
        return self.titulo


class SesionUsuario(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sesiones_jwt"
    )
    token_jti = models.CharField(max_length=255, unique=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_expiracion = models.DateTimeField()
    fecha_revocacion = models.DateTimeField(null=True, blank=True)
    agente_usuario = models.TextField(blank=True, null=True)
    direccion_ip = models.GenericIPAddressField(blank=True, null=True)

    @property
    def activa(self):
        from django.utils import timezone
        return (
            self.fecha_revocacion is None
            and self.fecha_expiracion > timezone.now()
        )

    def __str__(self):
        return f"Sesión de {self.usuario.username}"
