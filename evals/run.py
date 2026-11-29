"""Evals: is the check right? Runs every eval case and reports how often it agrees with the truth.

    python evals/run.py                                    # evals/cases (in git) + evals/private (site, not in git)
    python evals/run.py --cases evals/private/photos       # only the site photo cases
    python evals/run.py --fail-under 100                   # CI: exit 1 if any case disagrees

Two kinds of case (evals/README.md has the format):
  check   stored detections + schedule + the right answer per rule. Tests the check logic alone, no model.
          Every engineer review becomes one of these (evals/from_reviews.py).
  photo   a site photo + schedule + what a tape measure says (bar count, spacing, bar size).
          Tests the whole chain: model -> outlines -> measuring -> check.

The report says, per case, which rules agree and how far each measurement is off, then the totals:
rules agreed, false alarms (a fault where there is none), misses (no fault where there is one),
bar count right, spacing error in mm. It is written to runs/evals/latest.json (gitignored).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from concrete_evidence.check import BAR, DEFAULTS, gaps  # noqa: E402
from concrete_evidence.check import run as run_checks  # noqa: E402

TOLERANCE = {"spacing_mm": 10.0, "diameter_mm": 2.0, "bar_count": 0}  # how far a measurement may be off the tape
PHOTO_TYPES = (".jpg", ".jpeg", ".png")


def find_cases(paths: list[Path]) -> list[tuple[Path, dict]]:
    """Every case under the given folders: a case.json (photo cases, with the photo beside it) or any other .json."""
    out = []
    for base in paths:
        files = [base] if base.is_file() else sorted(base.rglob("*.json"))
        for f in files:
            case = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(case, dict) and "expect" in case:
                case.setdefault("id", f.parent.name if f.name == "case.json" else f.stem)
                out.append((f, case))
    return out


def rule_status(check: dict, name: str) -> str:
    """One rule's status over all its items: fail if any item fails, else pass if any passes, else unknown."""
    got = [c["status"] for c in check["checks"] if c["check"] == name]
    if not got:
        return "missing"
    return "fail" if "fail" in got else "pass" if "pass" in got else got[0]


def measurements(check: dict, capture: dict, schedule: dict) -> dict:
    """What the system measured, in the same terms as a tape measure."""
    s = {**DEFAULTS, **schedule}
    mm = check["scale"]["mm_per_px"]
    bars = [d for d in capture.get("detections", []) if d.get("class") == BAR]
    count = next((c["measured"] for c in check["checks"] if c["check"] == "bar_count"), None)
    out = {"bar_count": count, "scale_source": check["scale"]["source"]}
    if mm:
        laps = frozenset(tuple(c["track_ids"]) for c in check["checks"] if c["check"] == "lap")
        g = gaps(bars, s, mm, laps)
        out["spacing_mm"] = [x[0] for x in g] if g else []
        widths = [
            d.get("thickness_px") or d.get("width_px") for d in bars if d.get("thickness_px") or d.get("width_px")
        ]
        if widths and check["scale"]["source"] == "markers":  # with bar-size scale the size is assumed, not measured
            out["diameter_mm"] = round(median(widths) * mm, 1)
    return out


def compare_measured(want: dict, got: dict, tol: dict) -> list[dict]:
    rows = []
    if "bar_count" in want:
        err = None if got.get("bar_count") is None else got["bar_count"] - want["bar_count"]
        rows.append(
            {
                "what": "bar_count",
                "truth": want["bar_count"],
                "measured": got.get("bar_count"),
                "error": err,
                "ok": err is not None and abs(err) <= tol["bar_count"],
            }
        )
    if "spacing_mm" in want:
        truth, meas = want["spacing_mm"], got.get("spacing_mm") or []
        if isinstance(truth, list) and len(truth) == len(meas):
            errs = [m - t for m, t in zip(meas, truth, strict=True)]
        else:  # one scheduled value, or the gaps don't line up one to one: compare each gap with the mean truth
            t = mean(truth) if isinstance(truth, list) else truth
            errs = [m - t for m in meas]
        worst = max(errs, key=abs) if errs else None
        rows.append(
            {
                "what": "spacing_mm",
                "truth": truth,
                "measured": meas,
                "error": worst and round(worst, 1),
                "abs_errors": [round(abs(e), 1) for e in errs],
                "ok": bool(errs) and abs(worst) <= tol["spacing_mm"],
            }
        )
    if "diameter_mm" in want:
        if "diameter_mm" not in got:
            rows.append(
                {
                    "what": "diameter_mm",
                    "truth": want["diameter_mm"],
                    "measured": None,
                    "error": None,
                    "ok": None,
                    "note": f"not measured: scale came from {got.get('scale_source')}",
                }
            )
        else:
            err = round(got["diameter_mm"] - want["diameter_mm"], 1)
            rows.append(
                {
                    "what": "diameter_mm",
                    "truth": want["diameter_mm"],
                    "measured": got["diameter_mm"],
                    "error": err,
                    "ok": abs(err) <= tol["diameter_mm"],
                }
            )
    return rows


class Model:
    """The same model the server runs (02_model_server/app.py), loaded only when a photo case needs it."""

    def __init__(self, path: str | None, repo: str, file: str, rename: str):
        self.path, self.repo, self.file = path, repo, file
        self.rename = dict(kv.split("=", 1) for kv in rename.split(",") if "=" in kv)
        self._m = None

    def get(self):
        if self._m is None:
            path = self.path
            if not path:
                from huggingface_hub import hf_hub_download

                path = hf_hub_download(self.repo, self.file)
            if path.endswith(".onnx"):
                from concrete_evidence.onnx_seg import OnnxSeg

                self._m = OnnxSeg(path)
            else:
                from ultralytics import YOLO

                self._m = YOLO(path)
            self.name = Path(path).name
        return self._m


def run_case(f: Path, case: dict, model: Model, tol: dict) -> dict:
    schedule = case["schedule"]
    zone, face = case.get("zone"), case.get("face")
    if case.get("kind", "check") == "photo":
        import cv2

        from concrete_evidence.infer import analyse

        photo = f.parent / case["photo"]
        img = cv2.imread(str(photo))
        if img is None:
            return {"id": case["id"], "kind": "photo", "error": f"could not read {photo}"}
        out = analyse(img, schedule, model.get(), zone=zone, face=face, rename=model.rename)
        check, capture = out["check"], {"mm_per_px": out["mm_per_px"], "detections": out["detections"]}
    else:
        capture = case["capture"]
        check = run_checks(capture, schedule, zone=zone, face=face)
    exp = case["expect"]
    rules = [
        {"rule": name, "truth": want, "got": rule_status(check, name)} for name, want in exp.get("checks", {}).items()
    ]
    for it in exp.get("items", []):  # from a review: one fault, by its position in the stored check
        c = check["checks"][it["index"]] if it["index"] < len(check["checks"]) else None
        got = c["status"] if c and c["check"] == it["check"] else "missing"
        rules.append(
            {
                "rule": f"{it['check']} #{it['index']}",
                "truth": it["status"],
                "got": got,
                "reviewer_note": it.get("note", ""),
            }
        )
    for r in rules:
        r["ok"] = r["truth"] == r["got"]
        r["kind"] = (
            "agree"
            if r["ok"]
            else "false alarm"
            if r["got"] == "fail" and r["truth"] == "pass"
            else "miss"
            if r["truth"] == "fail"
            else "disagree"
        )
    measured = compare_measured(
        exp.get("measured", {}), measurements(check, capture, schedule), {**tol, **case.get("tolerance", {})}
    )
    ok = all(r["ok"] for r in rules) and all(m["ok"] is not False for m in measured)
    return {
        "id": case["id"],
        "kind": case.get("kind", "check"),
        "source": case.get("source", ""),
        "ok": ok,
        "rules": rules,
        "measured": measured,
        "faults": check["faults"],
    }


def totals(results: list[dict]) -> dict:
    done = [r for r in results if "error" not in r]
    rules = [x for r in done for x in r["rules"]]
    meas = [m for r in done for m in r["measured"]]
    spacing = [e for m in meas if m["what"] == "spacing_mm" for e in m["abs_errors"]]
    counts = [m for m in meas if m["what"] == "bar_count"]
    diam = [abs(m["error"]) for m in meas if m["what"] == "diameter_mm" and m["error"] is not None]
    return {
        "cases": len(results),
        "cases_ok": sum(r["ok"] for r in done),
        "errors": len(results) - len(done),
        "rules": len(rules),
        "rules_agreed": sum(x["ok"] for x in rules),
        "false_alarms": sum(x["kind"] == "false alarm" for x in rules),
        "misses": sum(x["kind"] == "miss" for x in rules),
        "bar_count_right": f"{sum(bool(m['ok']) for m in counts)}/{len(counts)}",
        "spacing_mae_mm": round(mean(spacing), 1) if spacing else None,
        "spacing_max_mm": max(spacing) if spacing else None,
        "diameter_mae_mm": round(mean(diam), 1) if diam else None,
    }


def print_report(results: list[dict], t: dict) -> None:
    for r in results:
        if "error" in r:
            print(f"ERROR {r['id']}: {r['error']}")
            continue
        print(f"{'ok  ' if r['ok'] else 'FAIL'} {r['id']} ({r['kind']})")
        for x in r["rules"]:
            if not x["ok"]:
                print(f"       {x['kind']}: {x['rule']} should be {x['truth']}, got {x['got']}")
        for m in r["measured"]:
            if m["ok"] is False:
                print(f"       {m['what']}: tape {m['truth']}, measured {m['measured']} (off by {m['error']})")
    print(
        f"\n{t['cases_ok']}/{t['cases']} cases right · rules {t['rules_agreed']}/{t['rules']} "
        f"· {t['false_alarms']} false alarms · {t['misses']} misses · bar count {t['bar_count_right']} "
        f"· spacing error {t['spacing_mae_mm']} mm average, {t['spacing_max_mm']} mm worst"
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    private = ROOT / "evals" / "private"  # site photos and review cases, kept out of git
    ap.add_argument(
        "--cases", nargs="+", type=Path, default=[ROOT / "evals" / "cases"] + ([private] if private.exists() else [])
    )
    ap.add_argument("--model", help="local .onnx or .pt; default: download --model-repo")
    ap.add_argument("--model-repo", default="iaac-maai/concrete-evidence-rebar")
    ap.add_argument("--model-file", default="best.onnx")
    ap.add_argument("--rename", default="stirrup=tie", help="model class=our class, as CLASS_RENAME on the server")
    ap.add_argument("--out", type=Path, default=ROOT / "runs" / "evals" / "latest.json")
    ap.add_argument("--fail-under", type=float, help="exit 1 if fewer than this %% of cases are right")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    cases = find_cases(a.cases)
    if not cases:
        print(f"no eval cases in {', '.join(map(str, a.cases))}")
        return 1
    model = Model(a.model, a.model_repo, a.model_file, a.rename)
    results = [run_case(f, c, model, TOLERANCE) for f, c in cases]
    t = totals(results)
    print_report(results, t)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(
        json.dumps(
            {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "totals": t, "cases": results}, indent=2
        ),
        encoding="utf-8",
    )
    print(f"wrote {a.out}")
    if a.fail_under is not None and 100 * t["cases_ok"] / t["cases"] < a.fail_under:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
