"""
title: Validate Arx docstrings against the Douki YAML schema.
"""

from __future__ import annotations

import json
import textwrap

from collections.abc import Callable, Iterable
from functools import lru_cache
from importlib.resources import files
from typing import Any, cast

import yaml

from irx.typecheck import typechecked
from jsonschema.exceptions import ValidationError, best_match
from jsonschema.validators import validator_for
from public import private


@private
@lru_cache(maxsize=1)
@typechecked
def docstring_error_iterator() -> Callable[
    [dict[str, Any]], Iterable[ValidationError]
]:
    """
    title: Check the bundled Douki schema once per compiler process.
    returns: Bound method yielding validation errors for one Douki mapping.
    """
    with (
        files("arx.schema").joinpath("douki.json").open(encoding="utf-8") as fh
    ):
        schema = json.load(fh)
    validator = validator_for(schema)
    validator.check_schema(schema)
    return validator(schema).iter_errors


def validate_docstring(raw: str) -> dict[str, Any]:
    """
    title: Validate docstring content as Douki YAML.
    parameters:
      raw: Raw text found inside the docstring block.
    returns: 'Result of this operation: validate docstring content as Douki
      YAML.'
    """
    normalized = textwrap.dedent(raw).strip()
    if not normalized:
        raise ValueError("Docstring block cannot be empty.")

    try:
        data = yaml.safe_load(normalized)
    except yaml.YAMLError as err:
        raise ValueError("Docstring content must be valid YAML.") from err

    if not isinstance(data, dict):
        raise ValueError("Docstring YAML must define an object mapping.")

    iter_errors = docstring_error_iterator()
    error = best_match(iter_errors(data))
    if error is not None:
        raise ValueError(
            f"Docstring YAML does not follow douki schema: {error.message}"
        ) from error

    return cast(dict[str, Any], data)
