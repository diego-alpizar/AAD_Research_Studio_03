"""Writes the synthetic eval cases in evals/cases/synthetic/: bar outlines drawn in code, so the truth is exact.

    python evals/make_synthetic.py

They test the measuring and the check without a model or a photo (perfect outlines in, so any error is
ours, not the model's), and they run in CI. Real site photos with tape measurements are the other half:
see evals/README.md.
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from concrete_evidence.capture import record  # noqa: E402

OUT = ROOT / "evals" / "cases" / "synthetic"
SCHEDULE = {
    "element": "Synthetic wall",
    "bar_diameter_mm": 16,
    "bar_count": 6,
    "bar_spacing_mm": 150,
    "spacing_tol_mm": 25,
    "diameter_tol_mm": 5,
}


def bar_poly(x, width, length=700, y0=100, jitter=0.0, rng=None):
    """A vertical bar outline centred at x, with points every 20 px along both edges (like a model's mask)."""
    left, right = [], []
    for y in range(int(y0), int(y0 + length) + 1, 20):
        jl = rng.uniform(-jitter, jitter) if rng else 0.0
        jr = rng.uniform(-jitter, jitter) if rng else 0.0
        left.append([x - width / 2 + jl, y])
        right.append([x + width / 2 + jr, y])
    return left + right[::-1]


def rotate(poly, deg, cx=500, cy=450):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c] for x, y in poly]


def capture(polys, mm_per_px):
    dets = []
    for i, p in enumerate(polys, 1):
        xs, ys = [q[0] for q in p], [q[1] for q in p]
        dets.append(record(i, "bar", 0.9, (min(xs), min(ys), max(xs), max(ys)), mm_per_px, p))
    return {"mm_per_px": mm_per_px, "detections": dets}


def case(name, note, polys, mm_per_px, checks, measured, schedule=None):
    return name, {
        "kind": "check",
        "source": "synthetic (evals/make_synthetic.py)",
        "note": note,
        "schedule": schedule or SCHEDULE,
        "zone": "middle",
        "capture": capture(polys, mm_per_px),
        "expect": {"checks": checks, "measured": measured},
    }


def cases():
    xs = [100 + 150 * i for i in range(6)]  # 1 mm per px: 150 mm apart
    ok = {"bar_count": "pass", "spacing": "pass", "bar_size": "pass"}
    rng = random.Random(7)
    yield case(
        "as_scheduled",
        "6 bars, 16 mm, 150 mm apart, markers in view: no faults",
        [bar_poly(x, 16) for x in xs],
        1.0,
        ok,
        {"bar_count": 6, "spacing_mm": 150, "diameter_mm": 16},
    )
    yield case(
        "missing_bar",
        "the 4th bar is missing: count and spacing fail",
        [bar_poly(x, 16) for i, x in enumerate(xs) if i != 3],
        1.0,
        {"bar_count": "fail", "spacing": "fail", "bar_size": "pass"},
        {"bar_count": 5, "spacing_mm": [150, 150, 300, 150]},
    )
    yield case(
        "shifted_bar",
        "the 3rd bar is 40 mm off: spacing fails, count passes",
        [bar_poly(x + (40 if i == 2 else 0), 16) for i, x in enumerate(xs)],
        1.0,
        {"bar_count": "pass", "spacing": "fail", "bar_size": "pass"},
        {"bar_count": 6, "spacing_mm": [150, 190, 110, 150, 150]},
    )
    yield case(
        "wrong_bar_size",
        "10 mm bars where 16 mm are scheduled, markers in view: bar size fails",
        [bar_poly(x, 10) for x in xs],
        1.0,
        {"bar_count": "pass", "spacing": "pass", "bar_size": "fail"},
        {"diameter_mm": 10},
    )
    yield case(
        "rotated_80deg",
        "the same good cage, photographed turned 80 degrees: no faults",
        [rotate(bar_poly(x, 16), 80) for x in xs],
        1.0,
        ok,
        {"bar_count": 6, "spacing_mm": 150, "diameter_mm": 16},
    )
    yield case(
        "no_markers",
        "no markers: scale from the bar size (20 px = 16 mm); spacing still right, size unknown",
        [bar_poly(80 + 187.5 * i, 20) for i in range(6)],
        None,
        {"bar_count": "pass", "spacing": "pass", "bar_size": "unknown"},
        {"bar_count": 6, "spacing_mm": 150},
    )
    yield case(
        "ragged_outlines",
        "the good cage with outlines wobbling 3 px, as a model draws them: no faults",
        [bar_poly(x, 16, jitter=3, rng=rng) for x in xs],
        1.0,
        ok,
        {"bar_count": 6, "spacing_mm": 150, "diameter_mm": 16},
    )


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, c in cases():
        (OUT / f"{name}.json").write_text(json.dumps(c, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {OUT / name}.json")


if __name__ == "__main__":
    main()
