"""
title: Resolve the physical values of temporal literals and storage casts.
"""

import re

from datetime import date, datetime, time, timezone

import astx

from public import private

from irx.analysis.validation import (
    validate_literal_datetime,
    validate_literal_time,
    validate_literal_timestamp,
)
from irx.typecheck import typechecked

EPOCH = date(1970, 1, 1)
MICROS_PER_SECOND = 1_000_000
SECONDS_PER_DAY = 86_400
ISO_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
ISO_TIME = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](?:\.[0-9]{1,6})?"
ISO_DATETIME = rf"{ISO_DATE}T{ISO_TIME}"
ISO_TIMESTAMP = rf"{ISO_DATETIME}(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"


@private
@typechecked
def literal_temporal_value(
    node: astx.LiteralDate
    | astx.LiteralTime
    | astx.LiteralDateTime
    | astx.LiteralTimestamp,
) -> int:
    """
    title: Validate a temporal literal and produce its fixed-width value.
    parameters:
      node: Temporal literal to validate.
    returns: Epoch days, microseconds since midnight or epoch microseconds.
    """
    value = node.value
    if isinstance(node, astx.LiteralDate):
        if not re.fullmatch(ISO_DATE, value):
            raise ValueError("date literals require YYYY-MM-DD")
        return (date.fromisoformat(value) - EPOCH).days
    if isinstance(node, astx.LiteralTime):
        parsed_time = (
            time.fromisoformat(value)
            if re.fullmatch(ISO_TIME, value)
            else validate_literal_time(value)
        )
        seconds = (
            parsed_time.hour * 3600
            + parsed_time.minute * 60
            + parsed_time.second
        )
        return seconds * MICROS_PER_SECOND + parsed_time.microsecond

    if isinstance(node, astx.LiteralDateTime):
        parsed = (
            datetime.fromisoformat(value)
            if re.fullmatch(ISO_DATETIME, value)
            else validate_literal_datetime(value)
        )
    elif re.fullmatch(ISO_TIMESTAMP, value):
        if value.endswith("-00:00"):
            raise ValueError("unknown UTC offset is unsupported")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
        except OverflowError as error:
            raise ValueError("timestamp is outside calendar range") from error
    elif re.fullmatch(ISO_DATETIME, value):
        parsed = datetime.fromisoformat(value)
    else:
        parsed = validate_literal_timestamp(value)
        if parsed.tzinfo is not None:
            raise ValueError("invalid timestamp offset")
        if re.search(r"[T ]24(?=[0-9:]|$)", value):
            raise ValueError("hour out of range")
    delta = parsed - datetime(1970, 1, 1)
    seconds = delta.days * SECONDS_PER_DAY + delta.seconds
    return seconds * MICROS_PER_SECOND + delta.microseconds


@private
@typechecked
def matches_temporal_storage(
    temporal: astx.DataType | None, storage: astx.DataType | None
) -> bool:
    """
    title: Match a temporal type to its exact signed scalar representation.
    parameters:
      temporal: Nominal temporal type.
      storage: Proposed physical integer type.
    returns: Whether both representations have the same signed width.
    """
    if isinstance(temporal, astx.Date):
        return type(storage) is astx.Int32
    return (
        isinstance(temporal, (astx.Time, astx.DateTime, astx.Timestamp))
        and type(storage) is astx.Int64
    )
