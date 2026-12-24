from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from students.models import Student


class Command(BaseCommand):
    help = "The last step of setup.bat: asks for the Admin login and offers the demo data. Safe to run again."

    def handle(self, *args, **options):
        admins = User.objects.filter(user_type=User.Type.ADMIN, is_active=True)
        if admins.exists():
            self.stdout.write("There is an Admin already.")
        else:
            self.stdout.write("Choose the login of the Admin. The password stays invisible while you type it.")
            call_command("createsuperuser")
            if not admins.exists():
                raise CommandError("There is no Admin yet. Run setup.bat again in a normal window.")

        if not settings.DEMO_MODE or Student.objects.exists():
            return
        self.stdout.write("\nDemo data is made up: 60 students with attendance, fees, questions and results.")
        if input("Add it? Type y for yes, or press Enter for no: ").strip().lower() in ("y", "yes"):
            call_command("seed_demo")
