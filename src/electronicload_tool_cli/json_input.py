"""Strict decimal-preserving JSON decoding for domain requests."""

from decimal import Decimal, InvalidOperation
import json


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field.")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("Nonfinite JSON number.")


def decode_unique_json(text):
    """Decode JSON rejecting duplicate fields at every level.

    Numbers keep their ordinary int/float types; callers that need exact
    decimal tokens re-decode with decode_decimal_json afterwards.
    """
    return json.loads(text, object_pairs_hook=_unique_fields)


def decode_decimal_json(text):
    try:
        return json.loads(text, parse_float=Decimal, parse_constant=_reject_constant,
                          object_pairs_hook=_unique_fields)
    except InvalidOperation as exc:
        raise ValueError("Invalid decimal JSON number.") from exc
