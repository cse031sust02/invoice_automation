"""Create or update the app user from APP_USERNAME / APP_PASSWORD. Does nothing if unset."""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create or update the login user from APP_USERNAME and APP_PASSWORD."

    def handle(self, *args, **options):
        username = os.environ.get("APP_USERNAME", "").strip()
        password = os.environ.get("APP_PASSWORD", "")
        if not username or not password:
            self.stdout.write("APP_USERNAME / APP_PASSWORD not set: no user created.")
            return
        user, created = get_user_model().objects.get_or_create(username=username)
        user.set_password(password)
        user.save()
        self.stdout.write(f"{'Created' if created else 'Updated'} user '{username}'.")
