"""Inserting many rows in one statement, with the signals a save() sends."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from django.db import router
from django.db.models import Model
from django.db.models.signals import post_save, pre_save


def insert_rows(model: type[Model], rows: Sequence[Any]) -> None:
    """Insert new ``rows`` of ``model``, a few statements for all of them.

    ``bulk_create`` sends no signals, but an application that embeds the engine
    may follow its models through them (to record a project's history, say), so
    each row sends ``pre_save`` and ``post_save`` as ``save()`` would. It doesn't
    run a model's own ``save()``: the caller sets what that would have filled in.
    """
    if not rows:
        return
    using = router.db_for_write(model)
    signal = {"sender": model, "raw": False, "using": using, "update_fields": None}
    for row in rows:
        pre_save.send(instance=row, **signal)
    model._default_manager.using(using).bulk_create(rows)
    for row in rows:
        post_save.send(instance=row, created=True, **signal)
