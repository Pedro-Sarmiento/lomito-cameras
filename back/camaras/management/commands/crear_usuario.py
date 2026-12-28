import os

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Deja el usuario de la página como dice .env"

    def handle(self, **_):
        clave = os.environ["APP_PASSWORD"]
        usuario, _ = User.objects.get_or_create(username=os.environ["APP_USER"])
        # Solo si cambia: volver a guardarla cierra la sesión de la tele.
        if not usuario.check_password(clave):
            usuario.set_password(clave)
        usuario.is_active = True
        usuario.save()
        # Un usuario renombrado en .env no debe seguir entrando.
        User.objects.exclude(pk=usuario.pk).update(is_active=False)
