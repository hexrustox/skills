"""Tool-local evaluation errors and OpenCode adapter error translation."""

from __future__ import annotations

import opencode_adapter


class EvaluationError(Exception):
    """Raised when an evaluation agent cannot be prepared or launched."""


def translate_adapter_error(error: opencode_adapter.OpenCodeError) -> EvaluationError:
    """Translate an adapter failure into the tool's evaluation error."""
    return EvaluationError(str(error))
