"""Explicit USB and ASRL System VISA sessions."""

import re
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from time import monotonic_ns
from types import SimpleNamespace

from pyvisa.constants import ControlFlow, Parity, StopBits

from .errors import LoadError, WorkflowDeadlineExceeded, communication_error
from .model_profiles import usb_query_delay_s

# Normal VISA I/O timeout; the shorter ASRL open/identity budgets below are separate.
TIMEOUT_MS = 5000
TERMINATION = "\n"
# Keep the existing conservative validation estimates independent of USB pacing.
VALIDATION_QUERY_BUDGET_S = 0.150
ASRL_OPEN_TIMEOUT_MS = 1000
ASRL_IDN_TIMEOUT_MS = 1000
_NS_PER_MS = 1_000_000
SERIAL_CHOICES = {
    "parity": {value.name: value for value in Parity},
    "stop_bits": {"1": StopBits.one, "1.5": StopBits.one_and_a_half, "2": StopBits.two},
    "flow_control": dict(ControlFlow.__members__),
    "read_termination": {"CR": "\r", "LF": "\n", "CRLF": "\r\n"},
    "write_termination": {"CR": "\r", "LF": "\n", "CRLF": "\r\n"},
}


@dataclass(frozen=True)
class SerialOptions:
    baud_rate: int | None = None
    data_bits: int | None = None
    parity: str | None = None
    stop_bits: str | None = None
    flow_control: str | None = None
    read_termination: str | None = None
    write_termination: str | None = None

    def overrides(self) -> dict:
        options = {name: value for name, value in asdict(self).items() if value is not None}
        if self.baud_rate is not None and (
            type(self.baud_rate) is not int or not 1 <= self.baud_rate <= 0xFFFFFFFF
        ):
            raise LoadError("argument_error", "Serial baud rate must be a positive 32-bit unsigned integer.")
        if self.data_bits is not None and (type(self.data_bits) is not int or not 5 <= self.data_bits <= 8):
            raise LoadError("argument_error", "Serial data bits must be an integer from 5 through 8.")
        for name, choices in SERIAL_CHOICES.items():
            if name in options:
                value = options[name]
                if not isinstance(value, str) or value not in choices:
                    raise LoadError("argument_error", f"Unsupported serial {name.replace('_', ' ')}.")
                options[name] = choices[value]
        return options


class TraceSessionLost(LoadError):
    """The command/reply stream is no longer trustworthy."""

    def __init__(self, operation, **details):
        super().__init__("trace_session_untrusted",
                         "TRACE lost reliable communication. Feed and Input states are unknown.",
                         3, operation=operation, feed="UNKNOWN", input_state="UNKNOWN", **details)


def mark_session_untrusted(session) -> None:
    session._trace_session_untrusted = True


def require_trusted_session(session) -> None:
    if getattr(session, "_trace_session_untrusted", False):
        raise TraceSessionLost("session")


PRODUCT_BACKEND = "system"
_ASRL_RESOURCE = re.compile(r"ASRL(?P<board>[0-9]+)::INSTR", re.IGNORECASE | re.ASCII)
_USB_RESOURCE = re.compile(
    r"USB(?P<board>[0-9]*)::(?P<vendor>0x[0-9a-f]{1,4}|[0-9]{1,5})"
    r"::(?P<product>0x[0-9a-f]{1,4}|[0-9]{1,5})"
    r"::(?P<serial>[A-Za-z0-9_.-]+)(?:::(?P<interface>[0-9]+))?::INSTR",
    re.IGNORECASE,
)
PRODUCT_TRANSPORTS = ("usb", "asrl")


def _resource_number(value):
    return int(value, 16 if value.lower().startswith("0x") else 10)


def validate_connection(resource: str | None, backend: str, *, required: bool,
                        asrl: bool = False) -> None:
    if backend != PRODUCT_BACKEND:
        raise LoadError("unsupported_backend", "Only --backend system (IVI) is permitted.")
    if resource is None:
        if required:
            raise LoadError("missing_resource", "LIVE requests require an explicit --resource.")
        return
    if asrl:
        if not _ASRL_RESOURCE.fullmatch(resource):
            raise LoadError("invalid_resource", "An explicit ASRL INSTR VISA resource is required.")
        return
    match = _USB_RESOURCE.fullmatch(resource)
    if not match or any(_resource_number(match[field]) > 65535 for field in ("vendor", "product")):
        raise LoadError("invalid_resource", "An explicit USB INSTR VISA resource is required.")


def resource_identity(resource):
    """Identity of a validated explicit VISA address, without probing or opening it."""
    if resource is None:
        return None
    serial = _ASRL_RESOURCE.fullmatch(resource)
    validate_connection(resource, PRODUCT_BACKEND, required=True, asrl=serial is not None)
    if serial:
        return ("asrl", serial["board"].lstrip("0") or "0")
    match = _USB_RESOURCE.fullmatch(resource)
    return ("usb", match["board"].lstrip("0") or "0", _resource_number(match["vendor"]),
            _resource_number(match["product"]), match["serial"],
            (match["interface"] or "0").lstrip("0") or "0")


def product_serial_options(resource, mode):
    """Choose the validated ASRL defaults only for an explicit ASRL INSTR resource."""
    if mode != "simulate" and isinstance(resource, str) and _ASRL_RESOURCE.fullmatch(resource):
        return SerialOptions()
    return None


def validate_request_connection(resource, backend, *, mode, asrl, allowed):
    """Validate explicit transport; callers own command and execution authorization."""
    if asrl is not None:
        if not allowed or mode == "simulate":
            raise LoadError("unsupported_live_scope",
                            "ASRL requires an authorized LIVE or dry-run command.")
        asrl.overrides()
    validate_connection(resource, backend, required=mode == "live" or asrl is not None,
                        asrl=asrl is not None)


def open_request_session(resource, asrl, open_usb, *, model_id):
    if asrl is None:
        return open_usb(resource, query_delay_s=usb_query_delay_s(model_id))
    return open_asrl_session(resource, asrl.overrides(), contributor=True)


@contextmanager
def open_session(resource: str, *, query_delay_s: float):
    import pyvisa

    class USBSession(pyvisa.resources.USBInstrument):
        def open(self, access_mode=pyvisa.constants.AccessModes.no_lock, open_timeout=TIMEOUT_MS):
            # Resource.open() retries viClear on success_device_not_present.
            # Retain the handle for cleanup, but never run that recovery loop.
            self.session, self.open_status = self._resource_manager.open_bare_resource(
                self._resource_name, access_mode, open_timeout
            )

        def close(self):
            try:
                handle = self.session
            except pyvisa.errors.InvalidSession:
                return
            try:
                # This session registers no events; close only its native handle.
                self.visalib.close(handle)
            finally:
                # Manager.close and destruction must not retry a failed close.
                self.session = None

    manager = session = None
    primary = None
    try:
        try:
            manager = pyvisa.ResourceManager("@ivi")
        except Exception as exc:
            raise communication_error("visa_manager_failed", "Cannot load System VISA.", exc) from exc
        try:
            session = manager.open_resource(
                resource, open_timeout=TIMEOUT_MS, resource_pyclass=USBSession
            )
        except Exception as exc:
            raise communication_error("visa_open_failed", "Cannot open the USB session.", exc) from exc
        if session.open_status != pyvisa.constants.StatusCode.success:
            raise LoadError(
                "visa_open_failed", "VISA did not report a ready session; no recovery was attempted.",
                3, visa_status=int(session.open_status),
            )
        try:
            session.timeout = TIMEOUT_MS
            session.read_termination = TERMINATION
            session.write_termination = TERMINATION
            session.query_delay = query_delay_s
        except Exception as exc:
            raise communication_error(
                "visa_configure_failed", "Cannot configure the VISA session.", exc
            ) from exc
        # VISA metadata is evidence for operator review, not automatic vendor approval.
        try:
            manufacturer = session.get_visa_attribute(
                pyvisa.constants.ResourceAttribute.resource_manufacturer_name
            )
        except Exception:
            manufacturer = None
        runtime = {"library": str(manager.visalib.library_path), "manufacturer": manufacturer}
        yield session, runtime
    except BaseException as exc:
        primary = exc
        raise
    finally:
        failures = []
        for name, handle in (("session", session), ("resource_manager", manager)):
            if handle is not None:
                try:
                    handle.close()
                except Exception as exc:
                    failures.append(communication_error(
                        "cleanup_failed", f"Could not close {name}.", exc
                    ).as_dict())
                    if name == "resource_manager":
                        # Report the failure; destruction must not retry viClose.
                        handle.session = None
                        handle.visalib.resource_manager = None
        if failures:
            if isinstance(primary, LoadError):
                primary.details["cleanup_errors"] = failures
                primary.exit_code = 3
            else:
                raise LoadError(
                    "cleanup_failed", "VISA cleanup failed.", 3,
                    cleanup_errors=failures,
                    **({"primary_error": type(primary).__name__} if primary else {}),
                ) from primary


def query(session, command: str) -> str:
    try:
        return session.query(command)
    except WorkflowDeadlineExceeded:
        raise
    except Exception as exc:
        error = communication_error("query_failed", f"Query {command} failed.", exc)
        error.details["query"] = command
        raise error from exc


@contextmanager
def open_asrl_session(resource: str, overrides: dict, *, contributor: bool = False):
    import pyvisa

    class ASRLLibrary:
        idn_deadline_ns: int | None = None

        def __getattr__(self, name):
            return getattr(library, name)

        def remaining_idn_ms(self, deadline_ns: int) -> int:
            remaining_ns = deadline_ns - monotonic_ns()
            if remaining_ns <= 0:
                raise pyvisa.errors.VisaIOError(pyvisa.constants.StatusCode.error_timeout)
            return remaining_ns // _NS_PER_MS

        def read(self, handle, count):
            deadline_ns = self.idn_deadline_ns
            if deadline_ns is None:
                return library.read(handle, count)
            # PyVISA can issue multiple native reads for one response. Keep
            # its framing and chunk handling, with a timeout for each read.
            library.set_attribute(handle, pyvisa.constants.ResourceAttribute.timeout_value,
                                  self.remaining_idn_ms(deadline_ns))
            self.remaining_idn_ms(deadline_ns)
            response = library.read(handle, count)
            self.remaining_idn_ms(deadline_ns)
            return response

    class ASRLSession(pyvisa.resources.SerialInstrument):
        def set_io_timeout(self, timeout: int) -> None:
            try:
                self.timeout = timeout
            except Exception as exc:
                raise communication_error("visa_configure_failed", "Cannot set ASRL I/O timeout.", exc) from exc

        identity_pending = True

        def query(self, command, delay=None):
            if not self.identity_pending:
                return super().query(command, delay)
            if command != "*IDN?":
                raise LoadError("invalid_identity", "ASRL requires identity before command queries.", 3)
            self.visalib.idn_deadline_ns = monotonic_ns() + ASRL_IDN_TIMEOUT_MS * _NS_PER_MS
            try:
                reply = super().query(command, delay)
            finally:
                self.visalib.idn_deadline_ns = None
            self.identity_pending = False
            if contributor:
                self.set_io_timeout(TIMEOUT_MS)
            return reply

    validate_connection(resource, "system", required=True, asrl=True)
    manager_handle = session_handle = None
    primary = None
    try:
        try:
            library = pyvisa.highlevel.open_visa_library("@ivi")
            # PyVISA's ResourceManager caches a session on the library. Own an
            # independent native manager handle so ASRL cleanup cannot close USB.
            manager_handle, _ = library.open_default_resource_manager()
        except Exception as exc:
            raise communication_error("visa_manager_failed", "Cannot load System VISA for ASRL.", exc) from exc
        try:
            manager = SimpleNamespace(visalib=ASRLLibrary(), session=manager_handle)
            session = ASRLSession(manager, resource)
            # Bypass Resource.open and its viClear recovery loop.
            deadline_ns = monotonic_ns() + ASRL_OPEN_TIMEOUT_MS * _NS_PER_MS
            session_handle, status = library.open(manager_handle, resource,
                                                  pyvisa.constants.AccessModes.no_lock,
                                                  ASRL_OPEN_TIMEOUT_MS)
            session.session = session_handle
            # viOpen is synchronous and may ignore the lock wait argument.
            # Retain any late handle for cleanup, without using the session.
            if monotonic_ns() >= deadline_ns:
                raise pyvisa.errors.VisaIOError(pyvisa.constants.StatusCode.error_timeout)
        except Exception as exc:
            raise communication_error("visa_open_failed", "Cannot open the ASRL session.", exc) from exc
        if status != pyvisa.constants.StatusCode.success:
            raise LoadError("visa_open_failed", "VISA did not report a ready ASRL session.",
                            3, visa_status=int(status))
        try:
            for name, value in overrides.items():
                setattr(session, name, value)
        except Exception as exc:
            raise communication_error("visa_configure_failed", "Cannot configure the ASRL session.", exc) from exc
        session.set_io_timeout(ASRL_IDN_TIMEOUT_MS)
        try:
            manufacturer = session.get_visa_attribute(
                pyvisa.constants.ResourceAttribute.resource_manufacturer_name
            )
        except Exception:
            manufacturer = None
        yield session, {"library": str(library.library_path), "manufacturer": manufacturer}
    except BaseException as exc:
        primary = exc
        raise
    finally:
        failures = []
        if session_handle is not None:
            # Prevent PyVISA destruction from retrying a failed native close.
            session.session = None
        for name, handle in (("session", session_handle), ("resource_manager", manager_handle)):
            if handle is not None:
                try:
                    library.close(handle)
                except Exception as exc:
                    failures.append(communication_error(
                        "cleanup_failed", f"Could not close ASRL {name}.", exc
                    ).as_dict())
        if failures:
            if isinstance(primary, LoadError):
                primary.details["cleanup_errors"] = failures
                primary.exit_code = 3
            elif primary is None:
                raise LoadError("cleanup_failed", "ASRL VISA cleanup failed.", 3, cleanup_errors=failures)
            else:
                primary.__context__ = LoadError(
                    "cleanup_failed", "ASRL VISA cleanup failed.", 3, cleanup_errors=failures
                )
