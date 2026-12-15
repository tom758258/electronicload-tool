"""Exercise evidence selection without real GitHub API requests."""

import pytest

from scripts.release_test_evidence import (
    CiFailure, FULL_JOB, FULL_STEP, PROFILE, ci_evidence, select_evidence,
)

COMMIT = "a" * 40
REPOSITORY = "owner/repo"


def fixture_api(*, conclusion="success", sha=COMMIT, step="success", job=True,
                status="completed", previous_failure=False, jobs_unavailable=False, job_id=33):
    def get(path):
        if "workflows/tests.yml/runs" in path:
            run = {
                "head_sha": sha, "head_branch": "main", "event": "push",
                "head_repository": {"full_name": REPOSITORY}, "status": status,
                "conclusion": conclusion, "id": 12, "run_number": 5, "run_attempt": 2,
            }
            runs = [run]
            if previous_failure:
                runs.append(dict(run, id=11, run_number=4, status="completed",
                                 conclusion="failure"))
            return {"workflow_runs": runs, "total_count": len(runs)}
        assert "/runs/12/attempts/2/jobs" in path
        if jobs_unavailable:
            raise OSError("fixture API unavailable")
        jobs = [{
            "name": FULL_JOB, "id": job_id, "status": "completed", "conclusion": "success",
            "steps": [{"name": FULL_STEP, "status": "completed", "conclusion": step}],
        }] if job else []
        return {"total_count": len(jobs), "jobs": jobs}
    return get


def test_exact_commit_complete_ci_evidence_only():
    candidate = ci_evidence(COMMIT, fixture_api(), REPOSITORY)
    assert candidate == {
        "commit": COMMIT, "source": "github", "profile": PROFILE, "status": "passed",
        "repository": REPOSITORY, "run_id": 12, "run_attempt": 2, "job_id": 33,
    }
    assert ci_evidence(COMMIT, fixture_api(sha="b" * 40), REPOSITORY) is None
    assert ci_evidence(COMMIT, fixture_api(step="skipped"), REPOSITORY) is None
    assert ci_evidence(COMMIT, fixture_api(job=False), REPOSITORY) is None
    with pytest.raises(CiFailure):
        ci_evidence(COMMIT, fixture_api(conclusion="failure"), REPOSITORY)
    for options in (
        {"status": "in_progress", "conclusion": None},
        {"conclusion": "cancelled"},
        {"step": "skipped"},
        {"jobs_unavailable": True},
        {"job_id": None},
    ):
        with pytest.raises(CiFailure):
            ci_evidence(COMMIT, fixture_api(previous_failure=True, **options), REPOSITORY)
    assert ci_evidence(COMMIT, fixture_api(previous_failure=True), REPOSITORY) == candidate
    assert ci_evidence(COMMIT, fixture_api(jobs_unavailable=True), REPOSITORY) is None
    assert ci_evidence(COMMIT, fixture_api(job_id=None), REPOSITORY) is None


def test_local_cache_commit_environment_and_full(tmp_path):
    cache = tmp_path / "evidence.json"
    calls = []
    state = {"environment": "1" * 64}

    def select(commit=COMMIT, mode="Auto"):
        return select_evidence(commit, mode, cache, lambda: calls.append("tests"),
                               actions=False, fingerprint=lambda: state["environment"])

    assert select()["source"] == "local"
    select()
    assert len(calls) == 1
    select(mode="Full")
    assert len(calls) == 2
    state["environment"] = "2" * 64
    select()
    select(commit="b" * 40)
    assert len(calls) == 4
    with pytest.raises(RuntimeError):
        select_evidence(COMMIT, "Full", cache, lambda: (_ for _ in ()).throw(RuntimeError()),
                        actions=False, fingerprint=lambda: "2" * 64)
    assert not cache.exists()


def test_actions_reuses_complete_ci_or_runs_tests_without_local_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", REPOSITORY)
    cache = tmp_path / "evidence.json"
    calls = []
    select_evidence(COMMIT, "Auto", cache, lambda: calls.append("local"),
                    actions=False, fingerprint=lambda: "3" * 64)
    candidate = ci_evidence(COMMIT, fixture_api(), REPOSITORY)

    def select(mode, get_ci):
        return select_evidence(COMMIT, mode, cache, lambda: calls.append("actions"),
                               actions=True, get_ci=get_ci, fingerprint=lambda: "3" * 64)

    assert select("Auto", lambda commit: candidate)["source"] == "github"
    assert calls == ["local"]
    assert select("Auto", lambda commit: None)["source"] == "local"
    assert select("Full", lambda commit: pytest.fail("Full must not query CI"))["source"] == "local"
    assert calls == ["local", "actions", "actions"]

    def failed(commit):
        raise CiFailure("CI failed")

    with pytest.raises(CiFailure):
        select("Auto", failed)
    assert calls == ["local", "actions", "actions"]


def test_environment_change_during_fresh_tests_invalidates_cache(tmp_path):
    cache = tmp_path / "evidence.json"
    values = iter(["1" * 64, "2" * 64])
    with pytest.raises(RuntimeError, match="environment changed"):
        select_evidence(COMMIT, "Auto", cache, lambda: None, actions=False,
                        fingerprint=lambda: next(values))
    assert not cache.exists()


def test_incomplete_ci_list_does_not_hide_failure():
    get = fixture_api(previous_failure=True)
    def partial(path):
        value = get(path)
        if "workflow_runs" in value:
            value["total_count"] += 1
        return value
    with pytest.raises(CiFailure):
        ci_evidence(COMMIT, partial, REPOSITORY)


def test_malformed_newer_run_cannot_hide_known_failure():
    get = fixture_api(previous_failure=True)
    def malformed(path):
        value = get(path)
        if "workflow_runs" in value:
            del value["workflow_runs"][0]["run_number"]
        return value
    with pytest.raises(CiFailure):
        ci_evidence(COMMIT, malformed, REPOSITORY)
