# Explainers: problems we hit and how we solved them

Short notes for the professors, one per problem. The figures are in the team Google Drive (link below), not in
this repo: some are built on ROI-1555 photos, which have no licence, and this repo is public.

**Figures:** _Drive link to be added_

## 1. Pieces vs objects (two-layer cage)

Files: `01_two_layers_BEFORE_pieces.jpg`, `02_two_layers_AFTER_objects.jpg`

- **Problem:** ROI-1555 draws every *visible piece* of a bar or stirrup as its own polygon. Converted as they
  were, one cage photo counted **133 bars and 26 stirrups**. The real cage has **24 bars and 5 stirrups**.
  A model trained on pieces would count pieces too.
- **Fix:** pieces with the same ROI label (`hoop-3` twice = one stirrup) are merged into one outline, joined by
  thin bridges across the hidden parts (`team/diego/roi1555_to_yolo.py`, the same rule as our synthetic labels).
- **What the figure shows:** one photo goes into two models at the same time. YOLO says *what* each thing is and
  *where* (outlines); Depth Anything says *how near* each pixel is. Each outline then gets the depth of its own
  pixels, and the bars split into two layers (after the fix: top layer 6 bars, bottom layer 18 bars, 5 stirrups).
  With pieces, the two layers do not separate cleanly; with whole objects they do.
- **Limit:** the photo is very oblique, so one bar runs from near to far. A photo taken from above separates the
  layers better; the app can ask for that.

## 2. v1 vs v2: stirrups on real photos

File: `03_v1_vs_v2_web_photos.jpg`

- **Problem:** v1 learned stirrups only from synthetic renders. On real photos it found almost none (7 on 60 photos)
  and outlined the stirrup sides as bars, which also inflated the bar count.
- **Fix:** v2 adds real photos with stirrup outlines (ROI-1555, pieces merged as in section 1) and fine-tunes from v1.
- **What the figure shows:** the same 4 photos, v1 left and v2 right; blue = bar, green = stirrup. v2 separates
  the stirrups from the bars on workshop cages (72 stirrups on 60 photos). Numbers in `team/diego/RESULTS.md`.
- **Limit:** round hoops come out in pieces, and a cage far away on site is still mostly missed.

## 3. Labels that call a stirrup a bar

File: `04_bar_labels_that_are_stirrups_BEFORE_AFTER.jpg`

- **Problem:** two public datasets (rebar-seg, SiteVision) have only the class `bar`, so stirrups and ties are outlined
  as bars. A third of their photos have them. The model cannot learn "stirrup" while a third of its real photos
  say the opposite, and it gets marked wrong on the test when it is right.
- **Fix:** test photos corrected by hand in Roboflow (25 photos, 154 outlines); train and valid fixed automatically by
  shape (`team/diego/fix_bent_bars.py`: a bent outline is relabelled `stirrup`, a straight one stays `bar`).
- **What the figure shows:** the same 4 training photos before (all blue = bar) and after (green = stirrup).
- **Limit:** a single straight stirrup leg looks like a bar to the shape test, so some stay blue.
