"""List VISA resources and verify explicitly requested live discovery."""

from .errors import LoadError, communication_error
from .identity import MODEL_ID, Identity, parse_identity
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


def discover_resources(*, live_only: bool = False, include_asrl: bool = False) -> dict:
    """List all resources, or verify USB and explicitly opted-in ASRL responders."""
    resources = _listed_resources()
    if not live_only:
        rows = [{"resource": resource} for resource in resources]
    else:
        rows = []
        for resource in resources:
            asrl = product_serial_options(resource, "live") if include_asrl else None
            try:
                validate_connection(resource, "system", required=True, asrl=asrl is not None)
            except LoadError:
                continue
            try:
                connection = (open_asrl_session(resource, asrl.overrides()) if asrl is not None
                              else open_session(resource, query_delay_s=DISCOVERY_QUERY_DELAY_S))
                with connection as (session, _runtime):
                    raw = session.query("*IDN?").strip()
                    if not _generic_idn(raw):
                        continue
                    try:
                        parse_identity(raw)
                        model_id = MODEL_ID
                    except LoadError:
                        model_id = None
                    row = {"resource": resource, "idn": raw, "model_id": model_id}
                # Append only after the VISA session and manager have closed successfully.
                rows.append(row)
            except LoadError:
                # A failed probe is not a live result; keep probing other candidates.
                continue
            except Exception:
                # Native VISA exceptions can contain resource details; never expose them.
                continue
    return {"backend": "system", "live_only": live_only, "count": len(rows), "resources": rows}


def scan_live_resources() -> dict:
    """Verify USB/ASRL and return display metadata without raw IDN serials."""
    result = discover_resources(live_only=True, include_asrl=True)
    resources = []
    for row in result["resources"]:
        manufacturer, model, _, _ = (field.strip() for field in row["idn"].split(","))
        resources.append({"resource": row["resource"], "manufacturer": manufacturer,
                          "model": model, "model_id": row["model_id"]})
    return {**result, "resources": resources}
