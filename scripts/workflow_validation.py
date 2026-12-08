"""The powered Maintain check uses the normal read-only measurement path."""

from electronicload_tool_cli.cli import main as cli_main
from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.readonly import read_measurement
from electronicload_tool_core.support_policy import CONTRIBUTOR_TIMED_SECONDS
from electronicload_tool_core.workflows import _BoundedCCSession, _run, _run_cc


def observe_powered_maintain(session, command, settings, stop, result, quantities, record_row, *,
                            on_write_started, execution_evidence, check_output):
    bounded = _BoundedCCSession(session, trial=True)

    def observe_maintain():
        # The inner call is the real Maintain read-only path. The
        # outer validation fixture owns the only ON/OFF writes.
        inner = {"stop_reason": None, "sample_count": 0, "last_measurement": None}
        bounded.sample_deadline = result["on_write_started_ns"] / 1e9 + CONTRIBUTOR_TIMED_SECONDS
        try:
            _run(bounded, command, settings, stop, inner, quantities, record_row,
                 require_input_off=True, allow_existing_on=True, trial=True, check_output=check_output)
            before = inner["input_state"]
            after = read_measurement(bounded, "input-state")["input_state"]
            result["maintain_evidence"] = {"initial_input_state": before, "final_input_state": after}
            if before != "ON" or after != "ON":
                raise LoadError("workflow_load_unconfirmed", "Maintain trial did not retain Input ON.", 3)
            return inner["stop_reason"]
        finally:
            result.update(sample_count=inner["sample_count"], last_measurement=inner["last_measurement"])
            if "condition_evaluation" in inner:
                result["condition_evaluation"] = inner["condition_evaluation"]
            bounded.sample_deadline = None

    _run_cc(bounded, {**settings, "input_control": "automatic"}, stop, result,
            observe_maintain, on_write_started=on_write_started,
            execution_evidence=execution_evidence)


def main(argv=None, **callbacks):
    return cli_main(argv, workflow_powered_observation=observe_powered_maintain, **callbacks)
