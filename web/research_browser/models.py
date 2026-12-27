from __future__ import annotations

from django.db import models


class LoginAttempt(models.Model):
    """Hashed login throttle marker; raw identifiers and passwords are never stored."""

    key_hash = models.CharField(max_length=64, db_index=True)
    failed_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["key_hash", "failed_at"]),
        ]
