"""Turns the engineers' review decisions in the app into eval cases: the feedback loop.

    python evals/from_reviews.py                 # writes evals/private/reviews/<check id>.json (gitignored)

Every fault the app reports is confirmed or rejected by a person (D1 table `reviews`). Each reviewed check
becomes one "check" case: the detections the model found (stored with the result), the schedule, and per
fault the answer the engineer gave: confirm -> the rule should fail, reject -> it was a false alarm, the
rule should pass. evals/run.py then replays the check on those detections, so a rejected fault keeps
failing the eval until the check logic is fixed, and a fix that breaks a confirmed fault shows up at once.

Only reads, from the live D1 database through wrangler (log in once with `npx wrangler login`).
The original photo is never stored by the app, so these cases test the check, not the model; to test
the model on the same spot, ask the site for the photo and a tape measurement and make a photo case.
Review cases stay out of git (evals/private/): they come from real sites.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "03_app"
DB = "concrete-evidence-db"


def d1(sql: str) -> list[dict]:
    cmd = ["npx", "wrangler", "d1", "execute", DB, "--remote", "--json", "--command", sql]
    out = subprocess.run(cmd, cwd=APP, capture_output=True, text=True, encoding="utf-8", shell=sys.platform == "win32")
    if out.returncode:
        raise SystemExit(f"wrangler failed (logged in? `npx wrangler login`):\n{out.stderr[-800:]}")
    return json.loads(out.stdout)[0]["results"]


def place_back(schedule: dict, check: dict) -> dict:
    """The app drops the photo's GPS before storing; put back the town the rules came from, so the replay
    picks the same code."""
    place = (check.get("place") or {}).get("place") or ""
    m = re.match(r"(?:near )?(.+), ([A-Z]{2})$", place)
    if m and not schedule.get("city"):
        schedule = {**schedule, "city": m[1], "country": m[2]}
    return schedule


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=ROOT / "evals" / "private" / "reviews")
    a = ap.parse_args(argv)

    reviews = d1("SELECT check_id, fault_index, decision, note, reviewer, created_at FROM reviews ORDER BY created_at")
    if not reviews:
        print("no review decisions in D1 yet: review some faults in the app first")
        return 0
    by_check = defaultdict(list)
    for r in reviews:
        by_check[r["check_id"]].append(r)
    ids = ", ".join("'" + i.replace("'", "") + "'" for i in by_check)
    rows = d1(
        "SELECT c.id, c.created_at, c.element, c.face, c.zone, c.schedule_json, c.check_json, "
        "CAST(f.body AS TEXT) AS result FROM checks c LEFT JOIN files f ON f.key = c.result_key "
        f"WHERE c.id IN ({ids})"
    )
    a.out.mkdir(parents=True, exist_ok=True)
    written = 0
    for row in rows:
        if not row["result"]:
            print(f"skip {row['id']}: its result is in R2, not D1 (download it with wrangler r2 object get)")
            continue
        result, check = json.loads(row["result"]), json.loads(row["check_json"])
        items = []
        for r in by_check[row["id"]]:  # the latest decision on each fault wins
            i = r["fault_index"]
            name = check["checks"][i]["check"] if i < len(check["checks"]) else "?"
            items = [x for x in items if x["index"] != i]
            items.append(
                {
                    "index": i,
                    "check": name,
                    "status": "fail" if r["decision"] == "confirm" else "pass",
                    "decision": r["decision"],
                    "note": r["note"] or "",
                }
            )
        case = {
            "kind": "check",
            "source": f"review of check {row['id']} ({row['created_at'][:10]})",
            "note": f"{row['element'] or 'element'}, face {row['face'] or '?'}: {len(items)} reviewed fault(s)",
            "schedule": place_back(json.loads(row["schedule_json"]), check),
            "zone": row["zone"],
            "face": row["face"],
            "capture": {"mm_per_px": result.get("mm_per_px"), "detections": result.get("detections", [])},
            "expect": {"items": sorted(items, key=lambda x: x["index"])},
        }
        (a.out / f"{row['id']}.json").write_text(json.dumps(case, indent=1) + "\n", encoding="utf-8")
        written += 1
    rejected = sum(r["decision"] == "reject" for r in reviews)
    print(f"{written} review case(s) in {a.out}: {len(reviews)} decisions, {rejected} rejected (false alarms to fix)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
