"""Fix 'bar' labels that are really stirrups, in a YOLOv8-seg export (train and valid only).

Diego, Tue 1 Dec 2026.

Why: rebar-seg and SiteVision have one class, so their authors outlined stirrups and ties as 'bar'. About a
third of those photos (254 of 737) have bent 'bar' outlines. That teaches the model that a stirrup is a bar,
the opposite of what ROI-1555 teaches it.

How: every 'bar' outline from those two sources is checked.
  1. bent?  a straight bar is a thin strip that fills its tightest rectangle; a bent piece (L, U, loop)
            leaves that rectangle mostly empty.
  2. kind?  from the centre line of the outline:
            stirrup  closed loop, or 2+ corners (U, square)       -> relabelled 'stirrup'
            hooked   1 corner (L): in these photos mostly a stirrup seen in part -> relabelled 'stirrup'
            cross    branches: two pieces in one outline (mostly stirrup legs) -> relabelled 'stirrup'
            unclear  a gentle kink, e.g. a cranked bar in a slab   -> left as 'bar' (it is a bar)
  A visual check of 32 samples put this at roughly 3 in 4 right, against 0 in 4 before.

The test split is never changed here: the test photos are fixed by hand in Roboflow (tag bent_bar_check_test),
so the score stays honest. Roboflow itself is not changed by this script; run it on the export before training.

Usage (Colab, after downloading the version into data/ours):
  python team/diego/fix_bent_bars.py data/ours            # rewrites labels, writes data/ours/bent_fix.csv
  python team/diego/fix_bent_bars.py data/ours --dry-run  # only counts
"""
import argparse
import csv
import glob
import os

import cv2
import numpy as np
import yaml
from skimage.morphology import skeletonize

SKIP = ("roi_", "syn_", "mock_", "wm_")  # sources with correct stirrup labels (or ours)
RELABEL = {"stirrup", "hooked", "cross"}


def bent(pts):
    area = cv2.contourArea(pts)
    if area < 150:
        return False
    (_, _), (rw, rh), _ = cv2.minAreaRect(pts)
    thick = 2 * area / max(cv2.arcLength(pts, True), 1)
    return min(rw, rh) > 4 * thick and area / (rw * rh) < 0.45


def kind(pts):
    x, y, w, h = cv2.boundingRect(pts)
    pad = 4
    m = np.zeros((h + 2 * pad, w + 2 * pad), np.uint8)
    cv2.fillPoly(m, [pts - [x - pad, y - pad]], 1)
    sk = skeletonize(m > 0).astype(np.uint8)
    nb = cv2.filter2D(sk, -1, np.ones((3, 3), np.float32)) * sk - sk
    ends, junc = int((nb == 1).sum()), int((nb >= 3).sum())
    area = cv2.contourArea(pts)
    thick = 2 * area / max(cv2.arcLength(pts, True), 1)
    cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if any(hier[0][i][3] >= 0 and cv2.contourArea(cs[i]) > 20 * thick ** 2 for i in range(len(cs))):
        return "stirrup"  # closed loop
    if ends > 3 or junc > 6:
        return "cross"
    sc, _ = cv2.findContours(cv2.dilate(sk, np.ones((3, 3), np.uint8)), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(sc, key=len)
    p = cv2.approxPolyDP(c, 0.04 * cv2.arcLength(c, True), True)[:, 0, :].astype(float)
    corners = 0
    for i in range(len(p)):
        a, b = p[i - 1] - p[i], p[(i + 1) % len(p)] - p[i]
        if min(np.linalg.norm(a), np.linalg.norm(b)) < 4 * thick:
            continue
        ang = np.degrees(np.arccos(np.clip(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)), -1, 1)))
        if 30 < ang < 150:
            corners += 1
    corners //= 2  # an open centre line is traced on both sides
    return "stirrup" if corners >= 2 else "hooked" if corners == 1 else "unclear"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", help="YOLOv8 export folder with data.yaml, train/, valid/")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    names = yaml.safe_load(open(os.path.join(a.root, "data.yaml")))["names"]
    bar, st = names.index("bar"), names.index("stirrup")
    rows, changed = [], 0
    for split in ("train", "valid"):
        for f in sorted(glob.glob(os.path.join(a.root, split, "images", "*"))):
            if os.path.basename(f).startswith(SKIP):
                continue
            lab = f.replace(os.sep + "images" + os.sep, os.sep + "labels" + os.sep).rsplit(".", 1)[0] + ".txt"
            if not os.path.exists(lab):
                continue
            h, w = cv2.imread(f).shape[:2]
            lines, dirty = open(lab).read().splitlines(), False
            for i, line in enumerate(lines):
                v = line.split()
                if len(v) < 7 or int(v[0]) != bar:
                    continue
                pts = (np.array(v[1:], float).reshape(-1, 2) * [w, h]).astype(np.int32)
                if not bent(pts):
                    continue
                k = kind(pts)
                rows.append([split, os.path.basename(f), i, k])
                if k in RELABEL:
                    lines[i] = " ".join([str(st)] + v[1:])
                    dirty = True
                    changed += 1
            if dirty and not a.dry_run:
                open(lab, "w").write("\n".join(lines) + "\n")
    with open(os.path.join(a.root, "bent_fix.csv"), "w", newline="") as fh:
        csv.writer(fh).writerows([["split", "file", "line", "kind"], *rows])
    imgs = len({(r[0], r[1]) for r in rows if r[3] in RELABEL})
    print(f"{len(rows)} bent 'bar' outlines; {changed} relabelled to 'stirrup' in {imgs} images"
          + (" (dry run, nothing written)" if a.dry_run else ""))


if __name__ == "__main__":
    main()
