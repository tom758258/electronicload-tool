"""Communication settings owned by registered electronic load models."""

from .errors import LoadError
from .identity import MODEL_ID

MODEL_USB_QUERY_DELAYS_S = {MODEL_ID: 0.020}


def usb_query_delay_s(model_id: str) -> float:
    """Resolve USB pacing without a fallback to another model's settings."""
    try:
        return MODEL_USB_QUERY_DELAYS_S[model_id]
    except KeyError:
        raise LoadError("unsupported_model", "The requested model profile is not registered.") from None
