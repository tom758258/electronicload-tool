"""VISA discovery CLI arguments, output, and errors; no real VISA access."""

import json

import pytest

from electronicload_tool_cli import cli
from electronicload_tool_core.errors import LoadError


def test_list_resources_json(monkeypatch, capsys):
    monkeypatch.setattr(cli, "discover_resources", lambda **kw: {
        "backend": "system", "live_only": False, "count": 2,
        "resources": [{"resource": "USB0::...::INSTR"}, {"resource": "ASRL1::INSTR"}],
    })
    assert cli.main(["list-resources", "--json"]) == 0
    output = capsys.readouterr()
    payload = json.loads(output.out)
    assert payload["ok"] is True
    assert payload["command"] == "list-resources" and payload["mode"] == "live"
    assert payload["result"]["count"] == 2
    assert "model_id" not in payload and output.err == ""


@pytest.mark.parametrize("include_asrl", [False, True])
def test_live_resources_json(monkeypatch, capsys, include_asrl):
    def discover(**kwargs):
        assert kwargs == ({"live_only": True, "include_asrl": True, "probe_budget_s": 35.0} if include_asrl
                          else {"live_only": True})
        result = {
            "backend": "system", "live_only": True, "count": 1,
            "resources": [{
                "resource": "USB0::...::INSTR", "idn": "OTHER,M,SECRET,1", "model_id": None,
                "manufacturer": "OTHER", "model": "M", "transport": "usb",
                "backend": "system", "product_supported": False,
            }],
            "probe_errors": [{"resource": "USB0::0xFFFF::0x0003::<redacted>::INSTR", "code": "probe_failed"}],
        }

        if include_asrl:
            result["resources"].append({
                "resource": "ASRL1::INSTR", "idn": "ITECH,IT8812C,SECRET,1",
                "manufacturer": "ITECH", "model": "IT8812C", "model_id": "itech-it8812c",
                "transport": "asrl", "backend": "system", "product_supported": True,
                "identity_status": "identified",
            })
            result["count"] += 1
            result["probe_errors"].append({"resource": "ASRL2::INSTR", "code": "discovery_budget_exhausted"})
        return result

    monkeypatch.setattr(cli, "discover_resources", discover)
    args = ["list-resources", "--live-only", "--json"]
    if include_asrl:
        args.append("--include-asrl")
    assert cli.main(args) == 0
    output = capsys.readouterr()
    payload = json.loads(output.out)
    assert payload["result"]["resources"][0]["model_id"] is None and output.err == ""
    assert payload["result"]["resources"][0]["product_supported"] is False
    assert payload["result"]["count"] == (2 if include_asrl else 1)
    if include_asrl:
        assert payload["result"]["resources"][1]["resource"] == "ASRL1::INSTR"
        assert payload["result"]["resources"][1]["product_supported"] is True
    expected_errors = [{"resource": "USB0::0xFFFF::0x0003::<redacted>::INSTR", "code": "probe_failed"}]
    if include_asrl:
        expected_errors.append({"resource": "ASRL2::INSTR", "code": "discovery_budget_exhausted"})
    assert payload["result"]["probe_errors"] == expected_errors


def test_discovery_text_empty(monkeypatch, capsys):
    monkeypatch.setattr(cli, "discover_resources", lambda **kw: {
        "backend": "system", "live_only": kw["live_only"], "count": 0, "resources": [],
    })
    assert cli.main(["list-resources"]) == 0
    assert "<none>" in capsys.readouterr().out
    assert cli.main(["list-resources", "--live-only"]) == 0
    assert "No live resources found" in capsys.readouterr().out


def test_combined_discovery_text_distinguishes_incomplete_scan(monkeypatch, capsys):
    monkeypatch.setattr(cli, "discover_resources", lambda **kw: {
        "backend": "system", "live_only": True, "count": 0, "resources": [],
        "probe_errors": [{"resource": "ASRL1::INSTR", "code": "discovery_budget_exhausted"}],
    })
    assert cli.main(["list-resources", "--live-only", "--include-asrl"]) == 0
    output = capsys.readouterr().out
    assert "Scan incomplete" in output
    assert "No live resources found" not in output


def test_discovery_manager_failure_json(monkeypatch, capsys):
    def fail(**kwargs):
        raise LoadError("visa_list_failed", "Cannot enumerate VISA resources.", 3)

    monkeypatch.setattr(cli, "discover_resources", fail)
    assert cli.main(["list-resources", "--json"]) == 3
    output = capsys.readouterr()
    payload = json.loads(output.out)
    assert payload["error"]["code"] == "visa_list_failed" and output.err == ""


@pytest.mark.parametrize("args", [
    ["--dry-run"], ["--simulate"], ["--resource", "ABC"], ["--backend", "@py"],
    ["--include-asrl"],
])
def test_discovery_rejects_unapproved_flags(monkeypatch, capsys, args):
    def unexpected(**kwargs):
        pytest.fail("Invalid discovery flags must not access VISA.")

    monkeypatch.setattr(cli, "discover_resources", unexpected)
    assert cli.main(["list-resources", *args, "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "argument_error"


def test_discovery_help_has_no_visa(monkeypatch, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["list-resources", "--help"])
    assert exc.value.code == 0
    help_text = capsys.readouterr().out
    assert "--live-only" in help_text and "--include-asrl" in help_text
