"""VISA resource discovery scope, error handling, and cleanup; fake VISA only."""

from contextlib import contextmanager
from types import SimpleNamespace

import pytest
import pyvisa

from electronicload_tool_core import model_profiles
from electronicload_tool_core.discovery import discover_resources, scan_live_resources
from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.identity import MODEL_ID

USB_GOOD = "USB0::0xFFFF::0x0001::KNOWN::INSTR"
USB_OTHER = "USB0::0xFFFF::0x0002::OTHER::INSTR"
USB_BAD = "USB1::0xFFFF::0x0003::BAD::INSTR"
USB_GOOD_DIAGNOSTIC = "USB0::0xFFFF::0x0001::<redacted>::INSTR"
USB_OTHER_DIAGNOSTIC = "USB0::0xFFFF::0x0002::<redacted>::INSTR"
USB_BAD_DIAGNOSTIC = "USB1::0xFFFF::0x0003::<redacted>::INSTR"
TCP = "TCPIP0::192.0.2.1::INSTR"
ASRL = "ASRL1::INSTR"
USB_RAW = "USB0::0xFFFF::0x0004::RAW::RAW"


@pytest.fixture
def manager(monkeypatch):
    events = []
    resources = [USB_GOOD, TCP, ASRL, USB_OTHER, USB_BAD, USB_RAW]
    issues = {}

    class Manager:
        def list_resources(self, pattern):
            events.append(("list", pattern))
            if "list" in issues:
                raise issues["list"]
            return tuple(resources)

        def close(self):
            events.append("manager_close")
            if "close" in issues:
                raise issues["close"]

    def factory(backend):
        events.append(("backend", backend))
        if "manager" in issues:
            raise issues["manager"]
        return Manager()

    monkeypatch.setattr(pyvisa, "ResourceManager", factory)
    return SimpleNamespace(events=events, resources=resources, issues=issues)


@pytest.fixture
def probe(monkeypatch, manager):
    calls = []
    replies = {
        USB_GOOD: "ITECH Ltd.,IT8812C,PRIVATE-SERIAL,1.0",
        USB_OTHER: "OTHER INC,MODEL2,PRIVATE-SERIAL,1.0",
        USB_BAD: "invalid",
    }
    issues = {}

    @contextmanager
    def open_session(resource, *, query_delay_s):
        assert query_delay_s == 0.020
        calls.append(("open", resource))
        if resource in issues:
            raise issues[resource]

        class Session:
            def query(self, command):
                calls.append(("query", command, resource))
                answer = replies[resource]
                if isinstance(answer, Exception):
                    raise answer
                return answer

        try:
            yield Session(), {"manufacturer": "FAKE"}
        finally:
            calls.append(("close", resource))

    monkeypatch.setattr("electronicload_tool_core.discovery.open_session", open_session)
    return SimpleNamespace(calls=calls, replies=replies, issues=issues)


def test_all_resources_do_not_open_or_query(manager, probe):
    result = discover_resources()
    assert result["backend"] == "system"
    assert result["count"] == len(manager.resources)
    assert [row["resource"] for row in result["resources"]] == manager.resources
    assert manager.events == [("backend", "@ivi"), ("list", "?*"), "manager_close"]
    assert probe.calls == []
    serial = next(row for row in result["resources"] if row["resource"] == ASRL)
    assert serial["transport"] == "asrl" and serial["backend"] == "system"
    assert serial["identity_status"] == "not_identified"
    assert serial["product_supported"] is None and serial["model_id"] is None
    assert "idn" not in serial and result["probe_errors"] == []
    unsupported = next(row for row in result["resources"] if row["resource"] == TCP)
    assert unsupported["product_supported"] is False


def test_empty_discovery(manager, probe):
    manager.resources.clear()
    for live_only in (False, True):
        result = discover_resources(live_only=live_only)
        assert result["resources"] == [] and result["count"] == 0
        assert result["probe_errors"] == []
    assert probe.calls == []


def test_live_only_selects_usb_and_any_valid_idn(manager, probe, monkeypatch):
    monkeypatch.setitem(model_profiles.MODEL_USB_QUERY_DELAYS_S, MODEL_ID, 0.100)
    result = discover_resources(live_only=True)
    assert result["count"] == 2
    assert result["resources"][0]["model_id"] == "itech-it8812c"
    assert result["resources"][1]["model_id"] is None
    assert result["resources"][0]["canonical_model"] == "IT8812C"
    assert result["resources"][0]["manufacturer"] == "ITECH Ltd."
    assert result["resources"][0]["model"] == "IT8812C"
    assert result["resources"][0]["transport"] == "usb"
    assert result["resources"][0]["product_supported"] is True
    assert result["resources"][1]["product_supported"] is False
    assert result["probe_errors"] == [{"resource": USB_BAD_DIAGNOSTIC, "code": "invalid_identity"}]
    assert "PRIVATE-SERIAL" in result["resources"][1]["idn"]  # local-only output
    assert [call[1] for call in probe.calls if call[0] == "open"] == [
        USB_GOOD, USB_OTHER, USB_BAD,
    ]
    assert len([call for call in probe.calls if call[0] == "close"]) == 3
    assert [call[1] for call in probe.calls if call[0] == "query"] == ["*IDN?"] * 3


def test_live_scan_includes_usb_and_asrl_responders(manager, probe, monkeypatch):
    stale, other, invalid, cleanup = ("ASRL999::INSTR", "ASRL998::INSTR",
                                      "ASRL997::INSTR", "ASRL996::INSTR")
    manager.resources[:] = [stale, ASRL, other, invalid, cleanup, USB_GOOD, TCP,
                            USB_OTHER, USB_BAD, USB_RAW]
    replies = {stale: TimeoutError(), ASRL: "ITECH Ltd.,IT8812C,PRIVATE-SERIAL,1.0",
               other: "OTHER INC,MODEL2,PRIVATE-SERIAL,1.0", invalid: "invalid",
               cleanup: "ITECH Ltd.,IT8812C,PRIVATE-SERIAL,1.0"}
    opened, closed, queries = [], [], []

    @contextmanager
    def open_serial(resource, overrides):
        assert overrides == {}
        opened.append(resource)

        def query_idn(command):
            queries.append(command)
            answer = replies[resource]
            if isinstance(answer, Exception):
                raise answer
            return answer

        try:
            yield SimpleNamespace(query=query_idn), None
        finally:
            closed.append(resource)
            if resource == cleanup:
                raise LoadError("cleanup_failed", "synthetic", 3)

    monkeypatch.setattr("electronicload_tool_core.discovery.open_asrl_session", open_serial)
    result = scan_live_resources()
    assert result["live_only"] is True and result["backend"] == "system"
    assert result["count"] == 4
    assert result["resources"] == [
        {"resource": ASRL, "manufacturer": "ITECH Ltd.", "model": "IT8812C", "model_id": MODEL_ID},
        {"resource": other, "manufacturer": "OTHER INC", "model": "MODEL2", "model_id": None},
        {"resource": USB_GOOD, "manufacturer": "ITECH Ltd.", "model": "IT8812C", "model_id": MODEL_ID},
        {"resource": USB_OTHER, "manufacturer": "OTHER INC", "model": "MODEL2", "model_id": None},
    ]
    assert opened == closed == [stale, ASRL, other, invalid, cleanup]
    assert queries == ["*IDN?"] * 5
    assert [call[1] for call in probe.calls if call[0] == "open"] == [USB_GOOD, USB_OTHER, USB_BAD]
    assert "PRIVATE-SERIAL" not in str(result)
    manager.resources.clear()
    assert scan_live_resources()["resources"] == []


def test_combined_discovery_budget_retains_results_and_reports_unprobed_resources(manager, probe, monkeypatch):
    serials = [f"ASRL{index}::INSTR" for index in range(1, 33)]
    manager.resources[:] = [USB_GOOD, *serials, USB_OTHER, TCP]
    clock = [0.0]
    opened, closed = [], []
    monkeypatch.setattr("electronicload_tool_core.discovery.monotonic", lambda: clock[0])

    @contextmanager
    def slow_serial(resource, overrides):
        opened.append(resource)
        clock[0] += 0.95

        def query_idn(command):
            assert command == "*IDN?"
            clock[0] += 0.95
            raise TimeoutError()

        try:
            yield SimpleNamespace(query=query_idn), None
        finally:
            closed.append(resource)

    monkeypatch.setattr("electronicload_tool_core.discovery.open_asrl_session", slow_serial)
    result = discover_resources(live_only=True, include_asrl=True, probe_budget_s=35.0)
    assert result["count"] == 1
    assert result["resources"][0]["resource"] == USB_GOOD
    assert 0 < len(opened) < len(serials) and opened == closed
    assert 35.0 <= clock[0] < 37.0
    assert result["probe_errors"] == [
        *({"resource": resource, "code": "probe_failed"} for resource in opened),
        *({"resource": resource, "code": "discovery_budget_exhausted"} for resource in serials[len(opened):]),
        {"resource": USB_OTHER_DIAGNOSTIC, "code": "discovery_budget_exhausted"},
    ]
    assert [call[1] for call in probe.calls if call[0] == "open"] == [USB_GOOD]


def test_probe_failures_do_not_block_other_resources(manager, probe):
    probe.issues[USB_GOOD] = LoadError("visa_open_failed", "synthetic", 3)
    probe.replies[USB_BAD] = RuntimeError("private resource")
    result = discover_resources(live_only=True)
    assert [row["resource"] for row in result["resources"]] == [USB_OTHER]
    assert ("open", USB_BAD) in probe.calls
    assert result["probe_errors"] == [
        {"resource": USB_GOOD_DIAGNOSTIC, "code": "visa_open_failed"},
        {"resource": USB_BAD_DIAGNOSTIC, "code": "probe_failed"},
    ]
    assert "private resource" not in str(result["probe_errors"])


def test_closed_session_must_not_be_presented_as_live(manager, probe, monkeypatch):
    @contextmanager
    def unsafe_session(resource, *, query_delay_s):
        yield SimpleNamespace(query=lambda _: "ITECH Ltd,IT8812C,S,1"), None
        raise LoadError("cleanup_failed", "synthetic", 3)

    monkeypatch.setattr("electronicload_tool_core.discovery.open_session", unsafe_session)
    result = discover_resources(live_only=True)
    assert result["resources"] == [] and result["count"] == 0
    assert result["probe_errors"] == [
        {"resource": USB_GOOD_DIAGNOSTIC, "code": "cleanup_failed"},
        {"resource": USB_OTHER_DIAGNOSTIC, "code": "cleanup_failed"},
        {"resource": USB_BAD_DIAGNOSTIC, "code": "cleanup_failed"},
    ]


@pytest.mark.parametrize("issue,code", [
    ("manager", "visa_manager_failed"),
    ("list", "visa_list_failed"),
    ("close", "cleanup_failed"),
])
def test_manager_errors_are_explicit_and_redacted(manager, issue, code):
    manager.issues[issue] = RuntimeError("PRIVATE-RESOURCE")
    with pytest.raises(LoadError) as exc:
        discover_resources()
    assert exc.value.code == code and exc.value.exit_code == 3
    assert "PRIVATE-RESOURCE" not in str(exc.value.as_dict())


def test_list_failure_retains_cleanup_failure(manager):
    manager.issues.update(list=OSError(), close=OSError())
    with pytest.raises(LoadError) as exc:
        discover_resources()
    assert exc.value.code == "visa_list_failed"
    assert exc.value.details["cleanup_errors"][0]["code"] == "cleanup_failed"

@pytest.mark.parametrize("reply,code", [("invalid", "invalid_identity"),
                                        (TimeoutError("PRIVATE-RESOURCE"), "probe_failed")])
@pytest.mark.parametrize("resource,diagnostic", [
    (USB_BAD, USB_BAD_DIAGNOSTIC),
    ("USB1::0xFFFF::0x0003::PRIVATE-SERIAL::2::INSTR", "USB1::0xFFFF::0x0003::<redacted>::2::INSTR"),
])
def test_probe_preserves_simultaneous_cleanup_failure(fake_visa, monkeypatch, reply, code, resource, diagnostic):
    monkeypatch.setattr("electronicload_tool_core.discovery._listed_resources", lambda: (resource,))
    fake_visa.responses["*IDN?"] = reply
    fake_visa.failures["session_close"] = OSError("PRIVATE-RESOURCE")
    result = discover_resources(live_only=True)
    assert result["resources"] == [] and result["count"] == 0
    assert result["probe_errors"] == [
        {"resource": diagnostic, "code": code, "cleanup_errors": [{"code": "cleanup_failed"}]},
    ]
    assert fake_visa.calls.count("*IDN?") == 1
    assert fake_visa.calls[-2:] == ["session_close", "manager_close"]
    assert "PRIVATE-RESOURCE" not in str(result)
