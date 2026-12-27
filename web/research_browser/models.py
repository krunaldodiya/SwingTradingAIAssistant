from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class LoginAttempt(models.Model):
    """Hashed login throttle marker; raw identifiers and passwords are never stored."""

    key_hash = models.CharField(max_length=64, db_index=True)
    failed_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["key_hash", "failed_at"]),
        ]


class Watchlist(models.Model):
    """Owner-scoped research watchlist; isolated from scan inputs and eligibility."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="watchlists",
    )
    name = models.CharField(max_length=80)
    notes = models.TextField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                "owner",
                name="uniq_watchlist_owner_lower_name",
            ),
        ]


class WatchlistItem(models.Model):
    """Symbol tracked inside an owner's personal watchlist."""

    watchlist = models.ForeignKey(
        Watchlist,
        on_delete=models.CASCADE,
        related_name="items",
    )
    symbol = models.CharField(max_length=32)
    note = models.CharField(max_length=240, blank=True, default="")
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["symbol", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["watchlist", "symbol"],
                name="uniq_watchlist_item_symbol",
            ),
        ]
