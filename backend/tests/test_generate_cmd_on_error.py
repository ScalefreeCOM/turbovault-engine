"""`turbovault generate --on-error`: best-effort unless asked to fail fast.

The same option and values as `turbovault import`. The deprecated `--mode`
(strict / lenient) still works for now, with a note to use --on-error.
"""

from __future__ import annotations

import pytest
import typer

from engine.cli.commands.generate_cmd import _error_strategy, generate


def test_best_effort_is_the_default():
    import inspect

    default = inspect.signature(generate).parameters["on_error"].default
    assert default == "best-effort"
    assert _error_strategy(default, None) == "best_effort"


@pytest.mark.parametrize(
    ("value", "strategy"),
    [
        ("best-effort", "best_effort"),
        ("fail-fast", "fail_fast"),
        ("FAIL_FAST", "fail_fast"),
    ],
)
def test_on_error_takes_the_import_commands_values(value, strategy):
    assert _error_strategy(value, None) == strategy


def test_an_unknown_value_names_the_ones_it_takes():
    with pytest.raises(typer.BadParameter, match="Use best-effort or fail-fast"):
        _error_strategy("strict", None)


@pytest.mark.parametrize(
    ("mode", "strategy"), [("strict", "fail_fast"), ("lenient", "best_effort")]
)
def test_the_deprecated_mode_still_works(mode, strategy, capsys):
    assert _error_strategy("best-effort", mode) == strategy
