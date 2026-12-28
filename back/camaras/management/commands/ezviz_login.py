from getpass import getpass

from django.core.management.base import BaseCommand, CommandError
from pyezvizapi.exceptions import EzvizAuthVerificationCode, PyEzvizError

from camaras import ezviz


class Command(BaseCommand):
    help = "Entra en EZVIZ y guarda la sesión (no la contraseña)"

    def handle(self, **_):
        c = ezviz.cliente(input("Correo o teléfono de EZVIZ: ").strip(), getpass("Contraseña: "))
        try:
            try:
                c.login()
            except EzvizAuthVerificationCode:
                c.login(sms_code=input("Código que te ha enviado EZVIZ: ").strip())
        except PyEzvizError as error:
            raise CommandError(f"EZVIZ no deja entrar: {error}") from error
        self.stdout.write("Listo. Recarga la página.")
