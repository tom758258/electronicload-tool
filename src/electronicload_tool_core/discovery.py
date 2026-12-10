"""List VISA resources and verify explicitly requested live discovery."""

from time import monotonic

from .errors import LoadError, communication_error
from .identity import Identity, parse_identity
from .visa import (open_asrl_session, open_session, product_serial_options, query,
                   validate_connection)

# Identification happens before a model is known. Preserve the existing USB probe pacing.
DISCOVERY_QUERY_DELAY_S = 0.020


def verify_asrl_identity(session) -> Identity:
    """Verify one explicitly opened ASRL session using its short IDN timeout."""
    return parse_identity(query(session, "*IDN?"))


def _listed_resources() -> tuple[str, ...]:
    import pyvisa

    try:
        manager = pyvisa.ResourceManager("@ivi")
    except Exception as exc:
        raise communication_error("visa_manager_failed", "Cannot load System VISA.", exc) from exc
    primary = None
    try:
        try:
            # The default PyVISA filter can omit non-INSTR resource types.
            return tuple(manager.list_resources("?*"))
        except Exception as exc:
            error = communication_error("visa_list_failed", "Cannot enumerate VISA resources.", exc)
            primary = error
            raise error from exc
    finally:
        try:
            manager.close()
        except Exception as exc:
            cleanup = communication_error("cleanup_failed", "Cannot close VISA resource manager.", exc)
            if primary is not None:
                primary.details["cleanup_errors"] = [cleanup.as_dict()]
            else:
                raise cleanup from exc


def _generic_idn(raw: str) -> bool:
    return len(parts := [field.strip() for field in raw.split(",")]) == 4 and all(parts)


def _transport(resource):
    for transport in ("usb", "asrl"):
        try:
            validate_connection(resource, "system", required=True, asrl=transport == "asrl")
        except LoadError:
            continue
        return transport
    return None


def _resource_metadata(resource, raw=None, identity=None):
    transport = _transport(resource)
    manufacturer, model = (None, None) if raw is None else raw.split(",")[:2]
    return {
        "resource": resource, "transport": transport, "backend": "system",
        "manufacturer": manufacturer.strip() if manufacturer is not None else None,
        "model": model.strip() if model is not None else None,
        "model_id": identity.model_id if identity is not None else None,
        "canonical_model": identity.canonical_model if identity is not None else None,
        "identity_status": "identified" if raw is not None else "not_identified",
        "product_supported": (identity is not None if raw is not None else
                              False if transport is None else None),
    }


def discover_resources(*, live_only: bool = False, include_asrl: bool = False,
                       probe_budget_s: float | None = None) -> dict:
    """List resources or verify responders, optionally stopping new probes at a deadline."""
    deadline = monotonic() + probe_budget_s if probe_budget_s is not None else None
    resources = _listed_resources()
    probe_errors = []
    if not live_only:
        rows = [_resource_metadata(resource) for resource in resources]
    else:
        rows = []
        for resource in resources:
            asrl = product_serial_options(resource, "live") if include_asrl else None
            try:
                validate_connection(resource, "system", required=True, asrl=asrl is not None)
            except LoadError:
                continue
            diagnostic_resource = resource
            if asrl is None:
                # The validated USB address contains a serial number; never add it to failure diagnostics.
                parts = resource.split("::")
                parts[3] = "<redacted>"
                diagnostic_resource = "::".join(parts)
            # Do not interrupt a native session or its cleanup. Retain finished rows
            # and report every eligible candidate skipped after the scan budget.
            if deadline is not None and monotonic() >= deadline:
                probe_errors.append({"resource": diagnostic_resource, "code": "discovery_budget_exhausted"})
                continue
            try:
                connection = (open_asrl_session(resource, asrl.overrides()) if asrl is not None
                              else open_session(resource, query_delay_s=DISCOVERY_QUERY_DELAY_S))
                with connection as (session, _runtime):
                    try:
                        raw = session.query("*IDN?").strip()
                    except LoadError:
                        raise
                    except Exception as exc:
                        # Keep the existing native-probe code if closing also fails.
                        raise communication_error("probe_failed", "Live identity probe failed.", exc) from exc
                    if not _generic_idn(raw):
                        raise LoadError("invalid_identity", "Identification requires four nonempty fields.")
                    try:
                        identity = parse_identity(raw)
                    except LoadError:
                        identity = None
                    row = {**_resource_metadata(resource, raw, identity), "idn": raw}
                # Append only after the VISA session and manager have closed successfully.
                rows.append(row)
            except LoadError as exc:
                # A failed probe is not a live result; do not expose native exception text.
                failure = {"resource": diagnostic_resource, "code": exc.code}
                if exc.details.get("cleanup_errors"):
                    failure["cleanup_errors"] = [{"code": item["code"]} for item in exc.details["cleanup_errors"]]
                probe_errors.append(failure)
            except Exception:
                probe_errors.append({"resource": diagnostic_resource, "code": "probe_failed"})
    return {"backend": "system", "live_only": live_only, "count": len(rows),
            "resources": rows, "probe_errors": probe_errors}


def scan_live_resources() -> dict:
    """Verify USB/ASRL and return display metadata without raw IDN serials."""
    result = discover_resources(live_only=True, include_asrl=True)
    resources = []
    for row in result["resources"]:
        manufacturer, model, _, _ = (field.strip() for field in row["idn"].split(","))
        resources.append({"resource": row["resource"], "manufacturer": manufacturer,
                          "model": model, "model_id": row["model_id"]})
    return {"backend": result["backend"], "live_only": result["live_only"],
            "count": len(resources), "resources": resources}
