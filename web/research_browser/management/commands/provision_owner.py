from __future__ import annotations

import getpass
import sys
from typing import Any, cast

from django.contrib.auth import get_user_model
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import IntegrityError, connection, transaction
from django.db.models import Q

_PROVISION_LOCK_KEY = 592_615_001
_DUPLICATE_ERROR = (
    "an account with that username or email already exists or would be ambiguous"
)


def _validate_owner_fields(username: str, email: str) -> None:
    if not username or not email:
        raise CommandError("username and email are required")
    try:
        validate_email(email)
        cast(Any, User._meta.get_field("username")).clean(username, None)
    except ValidationError as exc:
        raise CommandError(
            "invalid username or email: " + " ".join(exc.messages)
        ) from exc


def _identity_conflict(username: str, email: str) -> bool:
    user_model = get_user_model()
    return user_model.objects.filter(
        Q(username__iexact=username)
        | Q(email__iexact=username)
        | Q(username__iexact=email)
        | Q(email__iexact=email)
    ).exists()


def provision_owner_account(*, username: str, email: str, password: str) -> None:
    """Create one active owner under a serialized duplicate-identity check."""
    _validate_owner_fields(username, email)
    if not password:
        raise CommandError("password cannot be empty")
    user_model = get_user_model()
    candidate = user_model(username=username, email=email)
    try:
        validate_password(password, user=candidate)
    except ValidationError as exc:
        raise CommandError(
            "password does not meet policy: " + " ".join(exc.messages)
        ) from exc
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(%s)", [_PROVISION_LOCK_KEY]
                )
            if _identity_conflict(username, email):
                raise CommandError(_DUPLICATE_ERROR)
            cast(type[User], user_model).objects.create_user(
                username=username,
                email=email,
                password=password,
                is_active=True,
                is_staff=False,
                is_superuser=False,
            )
    except IntegrityError as exc:
        raise CommandError("account creation conflicted with an existing user") from exc


class Command(BaseCommand):
    help = "Provision one active owner account without a default password."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--username", required=True)
        parser.add_argument("--email", required=True)
        parser.add_argument(
            "--password-stdin",
            action="store_true",
            help="Read the password once from stdin (non-interactive tests/pipes).",
        )

    def _read_password(self, password_stdin: bool) -> str:
        if password_stdin:
            line = sys.stdin.readline()
            if line == "":
                raise CommandError("password input is empty")
            return line.rstrip("\n")
        first = getpass.getpass("Owner password: ")
        second = getpass.getpass("Repeat owner password: ")
        if first != second:
            raise CommandError("passwords do not match")
        return first

    def handle(self, *args: Any, **options: Any) -> None:
        del args
        username = str(options["username"]).strip()
        email = str(options["email"]).strip()
        _validate_owner_fields(username, email)
        if _identity_conflict(username, email):
            raise CommandError(_DUPLICATE_ERROR)
        password = self._read_password(bool(options["password_stdin"]))
        provision_owner_account(username=username, email=email, password=password)
        self.stdout.write(f"Owner provisioned: {username}")
