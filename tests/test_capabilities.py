"""Offline planning capabilities and standalone CLI contract."""

import json

import pytest

from electronicload_tool_cli.cli import main
from electronicload_tool_core import control, protection, readonly
from electronicload_tool_core.capabilities import capabilities
from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.identity import MODEL_ID
from electronicload_tool_core.visa import PRODUCT_BACKEND, PRODUCT_TRANSPORTS


def test_capability_profile_uses_core_limits_and_policy(fake_visa):
    profile = capabilities()
    assert profile["model"] == {
        "manufacturer": "ITECH", "canonical_model": "IT8812C", "model_id": MODEL_ID,
    }
    assert profile["selection"] == {"requested_model": None, "source": "default_policy"}
    assert profile["runtime_identity"] == {"detection_performed": False, "model_id": None}
    assert profile["connection"]["transports"] == list(PRODUCT_TRANSPORTS)
    assert profile["connection"]["backend"] == PRODUCT_BACKEND
    fixed = profile["fixed_modes"]
    assert set(fixed) == {"CC", "CV", "CR", "CW", "CR-LED"}
    for name in ("low", "high"):
        cc = fixed["CC"]["ranges"][name]
        assert cc == {"minimum": 0, "maximum": control.RANGE_LIMITS[name],
                      "resolution": float(control.RANGE_RESOLUTION[name])}
        cv = fixed["CV"]["ranges"][name]
        assert cv["minimum"] == float(control.CV_MIN_VOLTAGE)
        assert cv["maximum"] == float(control.CV_RANGE_LIMITS[name])
        assert cv["resolution"] == float(control.CV_RESOLUTION[name])
        cr = fixed["CR"]["ranges"][name]
        assert (cr["minimum"], cr["maximum"]) == tuple(map(float, control.CR_RANGE_LIMITS[name]))
        assert cr["resolution"] is None
        assert fixed["CR-LED"]["ranges"][name] == cr
        slew = fixed["CC"]["slew"]
        for field, limits in (("ranges", control.SLEW_LIMITS),
                              ("readback_ranges", control.SLEW_READBACK_LIMITS)):
            assert (slew[field][name]["minimum"], slew[field][name]["maximum"]) == tuple(map(float, limits[name]))
    assert fixed["CC"]["slew"]["paired"]
    for mode in ("CC", "CV", "CR", "CR-LED"):
        assert fixed[mode]["range_options"] == list(control.FIXED_RANGE_CHOICES)
    assert fixed["CW"]["range_options"] == []
    assert fixed["CW"]["limits"]["maximum"] == float(control.CW_MAX_POWER)
    assert fixed["CW"]["limits"]["resolution"] == float(control.CW_RESOLUTION)
    assert fixed["CR-LED"]["vdrop"]["maximum"] is None
    assert fixed["CR-LED"]["vdrop"]["maximum_source"] == "instrument"
    units = {"software_current_limit": "A", "software_current_delay": "s",
             "software_power_limit": "W", "software_power_delay": "s", "hardware_power_limit": "W"}
    assert set(profile["protection"]["parameters"]) == set(units)
    for name, maximum in protection.LIMITS.items():
        assert profile["protection"]["parameters"][name]["maximum"] == float(maximum)
        assert profile["protection"]["parameters"][name]["unit"] == units[name]
    assert profile["protection"]["hardware_power_readback_maximum"] == float(protection.HARDWARE_POWER_READBACK_MAX)
    assert profile["average"]["count"]["maximum"] == control.AVERAGE_LIMITS[1]
    assert profile["input_timer"]["seconds"]["maximum"] == control.INPUT_TIMER_LIMITS[1]
    assert profile["input_timer"]["live_setup_modes"] == ["CC"]
    assert profile["input_timer"]["live_auto_off"] and not profile["input_timer"]["simulate_auto_off"]
    assert profile["von"]["voltage"]["maximum"] == float(control.VON_MAX_VOLTAGE)
    assert profile["error_queue"]["max_reads"] == readonly.MAX_ERROR_READS
    for command in ("set-cc", "set-cv", "set-cr", "set-cw", "set-cr-led",
                    "input-on", "input-off", "measure", "input-state", "readback",
                    "protection-status", "protection-set", "protection-clear",
                    "set-average", "average-status", "set-von", "von-status", "error"):
        assert profile["support"][command] == {"simulate": True, "dry_run": True, "product_live": True}
    assert not {"set-load", "safe-off", "sequence", "trace-start"} & profile["support"].keys()
    assert not fake_visa.calls


@pytest.mark.parametrize("arguments,source", [
    ([], "default_policy"), (["--model", MODEL_ID], "requested_model"),
])
def test_capability_cli_json_without_visa(capsys, fake_visa, arguments, source):
    assert main(["capabilities", *arguments, "--json"]) == 0
    output = capsys.readouterr()
    payload = json.loads(output.out)
    assert payload["event"] == "capabilities" and payload["schema_version"] == 2
    assert payload["selection"]["source"] == source
    assert payload["model"]["model_id"] == MODEL_ID
    assert not payload["runtime_identity"]["detection_performed"]
    assert not output.err and not fake_visa.calls
    assert main(["manifest", "--json"]) == 0
    manifest = json.loads(capsys.readouterr().out)
    assert manifest["schema_version"] == 2 and "capabilities" not in manifest["commands"]
    assert set(payload["support"]) <= manifest["commands"].keys()


def test_capability_unknown_model_refused(capsys, fake_visa):
    with pytest.raises(LoadError) as exc:
        capabilities("unregistered-model")
    assert exc.value.code == "unsupported_model"
    assert main(["capabilities", "--model", "unregistered-model", "--json"]) == 2
    output = capsys.readouterr()
    payload = json.loads(output.out)
    assert payload["ok"] is False and payload["error"]["code"] == "unsupported_model"
    assert main(["capabilities", "--resource", "invalid", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "argument_error"
    assert not output.err and not fake_visa.calls
