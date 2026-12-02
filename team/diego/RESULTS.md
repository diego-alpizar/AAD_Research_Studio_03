# Results: rebar segmentation models

Diego. **Current model: v4 (2 Dec 2026)**, replacing v2 in the app. The v1 baseline (23 Nov) is kept at the end for
comparison.
Model numbers (v1-v4) count training runs; Roboflow dataset versions are numbered separately (model v4 was trained
on dataset version 3).

## 2 Dec: label fix, corrected test, v3 and v4

**Problem found:** rebar-seg and SiteVision have a single class, so their authors outlined stirrups and ties as
`bar`. 254 of their 737 photos have bent `bar` outlines (L, U or loop shapes), 25 of them in the test set. The model
was taught that a stirrup is a bar, and was marked wrong on test photos when it called a stirrup a stirrup.

**Fix:**
- **Test (by hand):** the 25 test photos (Roboflow tag `bent_bar_check_test`) were corrected in Roboflow: 154 `bar` outlines
  became `stirrup` and 6 missing stirrups were drawn (test now 2,823 bars, 678 stirrups). Saved as Roboflow **version 3**
  (same 2,760 photos and splits as version 2).
- **Train and valid (automatic):** `fix_bent_bars.py` relabels bent `bar` outlines to `stirrup` in the export before
  training: 933 bent outlines, 562 relabelled in 169 photos (about 3 in 4 right by visual check). Roboflow itself is
  not changed.

**Scores on the corrected test set** (407 photos; mask mAP50 unless stated):

| Model | All | Bar | Stirrup | Stirrup box mAP50 | Note |
|---|---|---|---|---|---|
| v1 | 0.297 | 0.578 | 0.016 | 0.033 | |
| v2 | 0.450 | 0.670 | **0.231** | 0.498 | previous model |
| v3 (first run) | 0.425 | 0.628 | 0.223 | 0.569 | best epoch was epoch 1 |
| **v4** | **0.455** | **0.679** | **0.231** | **0.578** | **current model** |

v2 on the old test was 0.477 / 0.654 / 0.300: on the corrected test bars score higher and stirrups lower, because
the test now asks for stirrups in rebar-seg-style scenes that v2 learned as bars.

**First v3 run (Kaggle, T4):** fine-tuned from v2 on version 3 with the fixed labels, default schedule (AdamW, warm-up
to lr 0.0012), stopped by patience after 21 epochs. Validation mask mAP50 was best at epoch 1 (0.517) and dropped
as the learning rate rose: the high learning rate pulled a trained model away from what it knew. v3 finds stirrup
boxes better (0.57 vs 0.50) but its outlines are worse.

**v4 (Kaggle, T4, `train_kaggle.ipynb`):** same data and fixed labels, fine-tuned from v2 with a low learning rate
(AdamW, lr0 0.0002 down to 0.0001 on a cosine, no warm-up), 60 epochs, about 1 min each. Validation mask mAP50
rose steadily from 0.526 (epoch 1) to 0.563 (best, epoch 50): with a gentle learning rate the model kept what it
knew and learned the corrected stirrups. On the corrected test it beats v2 on every number except stirrup masks,
which stay at 0.231:

| Test, all classes | Box mAP50 | Mask P | Mask R | Mask mAP50 | Mask mAP50-95 |
|---|---|---|---|---|---|
| v2 | 0.634 | 0.630 | 0.453 | 0.450 | 0.189 |
| **v4** | **0.678** | 0.626 | **0.460** | **0.455** | 0.189 |

| Test, stirrups | Box P | Box R | Box mAP50 | Mask P | Mask R | Mask mAP50 |
|---|---|---|---|---|---|---|
| v2 | 0.716 | 0.487 | 0.498 | 0.483 | 0.305 | 0.231 |
| **v4** | 0.715 | **0.532** | **0.578** | 0.459 | 0.296 | 0.231 |

Reading: v4 **finds** more stirrups (box recall 0.49 -> 0.53, box mAP50 0.50 -> 0.58) but **draws** them no better.
The stirrup outline is now the bottleneck: thin, partly hidden steel where a 2 px shift fails the overlap test.
v4 weights: Kaggle output and Diego's Research Studio folder (not in git).

**Next:** hooks labelled on the ROI photos tagged `hooks_todo` (10 done, tag `hooks_done`), fab-lab photos of the
new mock-up as the demo test, then a new dataset version and model v5.


## v2: what changed

| | |
|---|---|
| Weights | Drive: `MyDrive/ConcreteEvidence/runs/ours_v2/weights/best.pt` (not in git) |
| Architecture | YOLOv8n-seg, fine-tuned **from the v1 weights** (it already knew bars) |
| Classes | `bar · stirrup · hook_90 · hook_135` (unchanged) |
| Data | Roboflow **version 2**: 2,760 images, split 2,138 train / 215 valid / 407 test. Adds ROI-1555 (real photos with stirrup outlines, pieces merged, see `ROI1555.md`) and the 60 Wikimedia photos |
| Training | Colab T4, imgsz 640, batch 8, 60 epochs, patience 15, seed 0 |

## v1 vs v2 on the same test photos

**v2 test set** (407 real photos; 160 of them contain stirrups):

| Model | Class | Instances | Box mAP50 | **Mask P** | **Mask R** | **Mask mAP50** | Mask mAP50-95 |
|---|---|---|---|---|---|---|---|
| v1 | all | 3,495 | 0.366 | 0.468 | 0.310 | 0.293 | 0.127 |
| v1 | bar | 2,977 | 0.688 | 0.587 | 0.600 | 0.564 | 0.251 |
| v1 | stirrup | 518 | 0.044 | 0.349 | 0.021 | 0.021 | 0.004 |
| **v2** | all | 3,495 | 0.708 | 0.635 | 0.487 | **0.477** | 0.194 |
| **v2** | bar | 2,977 | 0.766 | 0.785 | 0.575 | **0.654** | 0.307 |
| **v2** | stirrup | 518 | 0.651 | 0.486 | 0.398 | **0.300** | 0.081 |

**v1 test set** (63 real photos, bars only), to check v2 did not forget bars:

| Model | Box mAP50 | Mask P | Mask R | Mask mAP50 | Mask mAP50-95 |
|---|---|---|---|---|---|
| v1 | 0.889 | 0.816 | 0.704 | 0.748 | 0.396 |
| **v2** | 0.892 | 0.838 | 0.711 | **0.767** | 0.417 |

**Headline: v2 finds stirrups on real photos (mask mAP50 0.02 -> 0.30, box mAP50 0.04 -> 0.65) and is slightly
better on bars too.**

## v2 on the 60 Wikimedia photos (conf 0.25)

| Model | Bars | Stirrups | Photos with a stirrup |
|---|---|---|---|
| v1 | 467 | 7 | 5 |
| v2 | 375 | **72** | **25** |

Fewer bars is expected: v1 outlined many stirrup sides as `bar`, v2 labels them `stirrup`. Side-by-side figure in
the team Drive (`explainers/03_v1_vs_v2_web_photos.jpg`, see `explainers/README.md`).

## What v2 does and does not show

- **Stirrups now work on workshop cages** (rectangular cages on a board, close up). Round hoops are found in pieces.
- **Stirrup outlines are still rough** (mask mAP50-95 0.08): good enough to count stirrups, not to measure them.
- **Far site cages stay weak:** a cage a few metres away gets few or no outlines.
- **Hooks are still not measured:** the test set has no `hook_90` or `hook_135` labels. The hook check stays a demo.
- **Not converged:** validation curves were still rising at epoch 60. A longer run (100+ epochs) should gain more.

## For the app (Akshat)

- Swap to the v2 weights. Same settings: `conf=0.25`, `max_det=500`, and `CLASS_RENAME=stirrup=tie` if the app still
  expects `tie`.

## Next steps (v2)

1. Fab-lab mock-up photos (team session): the demo test set, with real hooks and planted faults.
2. Label hooks on the 183 ROI photos tagged `hooks_todo`, so hooks get a real score.
3. Train v3 for 100+ epochs from v2 with both added.

---

# v1: first rebar segmentation model (baseline)

Diego, Mon 23 Nov 2026. This is the model for Akshat's swap at 12:00.

## The model

| | |
|---|---|
| Weights | `best.pt`, in Drive: `MyDrive/ConcreteEvidence/runs/ours_baseline/weights/best.pt` (not in git) |
| Architecture | YOLOv8n-seg (3.4 M parameters), started from the standard `yolov8n-seg.pt` |
| Classes | `bar · stirrup · hook_90 · hook_135` |
| Data | Roboflow `diegos-workspace-puwbt/concrete-evidence-column-cages-ft8gc`, **version 1**: 1,157 images, split 1,005 train / 89 valid / 63 test |
| Sources | rebar-seg 701 + SiteVision 36 (real photos, CC BY 4.0), synthetic cages 300 + synthetic mock-up 120 (train only, see `SYNTHETIC.md`) |
| Training | `training/train_rebar_yolov8seg.ipynb` Part A, Colab T4, imgsz 640, batch 8, up to 100 epochs, patience 20, seed 0, about 2.3 h |
| Speed | 8.6 ms per image on a T4 (inference only) |

## Score on the test photos (63 real photos, never seen in training)

| Class | Instances | Box P | Box R | Box mAP50 | Box mAP50-95 | **Mask P** | **Mask R** | **Mask mAP50** | Mask mAP50-95 |
|---|---|---|---|---|---|---|---|---|---|
| bar | 1,321 | 0.910 | 0.792 | 0.889 | 0.703 | **0.816** | **0.704** | **0.748** | 0.396 |

**Headline for the board: mask mAP50 0.748, precision 0.816, recall 0.704 (bars, real photos).**

## What this does and does not show

- **Bars work on real photos.** On the test photos the model finds about 7 out of 10 bars, and about 8 out of 10 of its outlines are real bars.
- **The outlines are rough at the edges.** Mask mAP50-95 is 0.396, against 0.703 for the boxes. Bars are thin, so an outline a few pixels too wide already scores low at the strict thresholds. This is enough to count bars and find crossings, but not to measure bar diameter from the mask.
- **Stirrups and hooks are not measured yet.** All 63 test photos come from the real-photo sets, and those only have bars. In this version the stirrup and hook labels come only from the synthetic renders, and those are all in training. So this test cannot say whether the model tells a 90° hook from a 135° hook on a real cage. That number needs real labelled photos (next steps 1 and 2).
- **Dense site cages are harder.** On a close-up of a dense column cage the confidences drop to 0.27–0.5 and some bars are missed, while clean mesh photos score 0.7–0.95.

## First look at stirrups and hooks on real photos

`prelabel_web_photos.py` ran `best.pt` (conf 0.25) over the 60 Wikimedia cage photos. It found **453 bars, 5 stirrups and 0 hooks**. Straight bars come out well, also in round pile cages. Round hoops and rectangular stirrups are mostly **not outlined at all**, and on one small cage the stirrup sides are outlined as `bar`.

So what the model learned about stirrups and hooks from the synthetic renders does not carry over to real photos yet (the synthetic-to-real gap). It needs real photos with stirrup and hook labels. The 60 photos are now in Roboflow (batch `web_photos_prelabel`, split **test**, tags `web_photos` + `prelabel_unreviewed`): 54 with the model's bar outlines, 6 with none. Before version 2, someone has to add the stirrups and hooks by hand and remove the `prelabel_unreviewed` tag.

## For the app (Akshat)

- The model's class is called `stirrup`. If the app still expects `tie`, set `CLASS_RENAME=stirrup=tie` (as in `render.yaml`).
- Start with `conf=0.25` and `max_det=500`, the same as the evaluation.
- Until stirrups and hooks have a real test score, treat the hook-type check as a demo, not a measured result.

## Next steps

1. **60 Wikimedia photos** (`sources.csv`): pre-labelled and uploaded (see above). Fix the bar outlines, add stirrups and hooks by hand, and use them as a real test for stirrups and hooks.
2. **Fab-lab mock-up** (after Akanksha's session): about 15 photos of the one cage, all in the test set. This is the honest score for the demo.
3. Then train version 2 with both added, and compare it with this baseline on the same test photos.
