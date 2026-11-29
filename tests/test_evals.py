import json

from evals import from_reviews
from evals import run as evals_run
from tests.conftest import ROOT


def test_synthetic_cases_all_pass(tmp_path):
    """The synthetic cases (perfect outlines, exact truth) must all agree: CI fails on a measuring regression."""
    code = evals_run.main(
        [
            "--cases",
            str(ROOT / "evals" / "cases" / "synthetic"),
            "--out",
            str(tmp_path / "r.json"),
            "--fail-under",
            "100",
        ]
    )
    report = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert code == 0, [c for c in report["cases"] if not c["ok"]]
    assert report["totals"]["false_alarms"] == 0 and report["totals"]["misses"] == 0


def test_a_fault_the_check_misses_is_reported(tmp_path):
    case = json.loads((ROOT / "evals" / "cases" / "synthetic" / "as_scheduled.json").read_text(encoding="utf-8"))
    case["expect"] = {"checks": {"spacing": "fail"}}  # pretend the truth says there is a fault
    (tmp_path / "c.json").write_text(json.dumps(case), encoding="utf-8")
    assert (
        evals_run.main(["--cases", str(tmp_path / "c.json"), "--out", str(tmp_path / "r.json"), "--fail-under", "100"])
        == 1
    )
    rule = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["cases"][0]["rules"][0]
    assert rule["kind"] == "miss"


def test_reviews_become_cases(tmp_path, monkeypatch):
    """A confirmed fault should keep failing, a rejected one should pass: both come out of D1 as one case."""
    good = json.loads((ROOT / "evals" / "cases" / "synthetic" / "missing_bar.json").read_text(encoding="utf-8"))
    check = evals_run.run_checks(good["capture"], good["schedule"], zone="middle")
    names = [c["check"] for c in check["checks"]]
    i_count, i_gap = names.index("bar_count"), names.index("spacing")
    check["place"] = {"place": "near Girona, ES"}
    rows = {
        "reviews": [
            {
                "check_id": "abc",
                "fault_index": i_count,
                "decision": "confirm",
                "note": "",
                "reviewer": "x",
                "created_at": "2026-11-29T10:00:00Z",
            },
            {
                "check_id": "abc",
                "fault_index": i_gap,
                "decision": "reject",
                "note": "bar hidden behind tie",
                "reviewer": "x",
                "created_at": "2026-11-29T10:01:00Z",
            },
        ],
        "checks": [
            {
                "id": "abc",
                "created_at": "2026-11-29T09:00:00Z",
                "element": "C1",
                "face": "A",
                "zone": "middle",
                "schedule_json": json.dumps(good["schedule"]),
                "check_json": json.dumps(check),
                "result": json.dumps({"mm_per_px": 1.0, "detections": good["capture"]["detections"]}),
            }
        ],
    }
    monkeypatch.setattr(from_reviews, "d1", lambda sql: rows["reviews"] if "FROM reviews" in sql else rows["checks"])
    assert from_reviews.main(["--out", str(tmp_path)]) == 0
    case = json.loads((tmp_path / "abc.json").read_text(encoding="utf-8"))
    assert case["schedule"]["city"] == "Girona" and case["schedule"]["country"] == "ES"
    assert {(x["check"], x["status"]) for x in case["expect"]["items"]} == {("bar_count", "fail"), ("spacing", "pass")}

    evals_run.main(["--cases", str(tmp_path / "abc.json"), "--out", str(tmp_path / "r.json")])
    rules = {
        r["rule"].split()[0]: r
        for r in json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["cases"][0]["rules"]
    }
    assert rules["bar_count"]["ok"]  # confirmed fault: the check still finds it
    assert rules["spacing"]["kind"] == "false alarm"  # rejected fault: open until the check is fixed
