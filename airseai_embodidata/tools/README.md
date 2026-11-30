# Orientation normalisation toolkit

Head-mounted iPhone capture writes every movie as a landscape **1280x720** stream that carries a
**-90° display-matrix rotation**. After the movie is rotated to its nominal display orientation,
the *content* still lands in one of three states, depending on how the phone sat on the head:

| label | meaning |
|---|---|
| `up` | already upright |
| `rot90cw` | needs another 90° clockwise |
| `rot90ccw` | needs another 90° counter-clockwise (= 270° clockwise) |
| `rot180` | needs 180° |

Metadata alone cannot tell these apart — two episodes with identical rotation metadata can come
out upright and upside-down. This toolkit keeps the per-episode angle in a CSV and applies it
consistently to every orientation-dependent artefact.

## Files

| file | role |
|---|---|
| `build_page.py` | scans a folder of review frames and writes the judging page with the picture list embedded |
| `orientation_tool.html` | the judging page it produces (one frame per episode, four rotation choices, live preview) |
| `orientation.py` | applies the CSV: rotates keyframes, transforms 2D annotations, checks and optionally fixes intrinsics |
| `example_orientation.csv` | the CSV format, five rows |

**No image data ships with this folder.** The page references the frames you generate yourself.

## Workflow

### 1. One review frame per episode

Any frame works; a mid-episode frame is more informative than the first. With ffmpeg:

```bash
for f in /data/*/raw/session_video.mov; do
  ffmpeg -y -ss 2 -i "$f" -frames:v 1 "./frames/$(basename "$(dirname "$(dirname "$f")")").jpg"
done
```

Keep the session id inside the file name (`S20260722_171241.jpg`). `build_page.py` reads it from
there; anything before or after it is ignored, so `001_S20260722_171241_w720.jpg` also works.

### 2. Build the page and judge

```bash
python build_page.py --images ./frames --out ./orientation_tool.html
```

Open `orientation_tool.html` in a browser. It works from `file://` — no server needed. Pick one of
four rotations per frame; the preview applies your choice so you can confirm it before moving on.
Progress is kept in the browser, `Export CSV` writes `session_id,orientation`.

The four options mean **"apply this rotation to make the frame upright"**:

| key | exported value | what it means |
|---|---|---|
| 1 | `up` | already upright |
| 2 | `rot90cw` | rotate 90° clockwise to make it upright |
| 3 | `rot90ccw` | rotate 90° counter-clockwise |
| 4 | `rot180` | rotate 180° |

Gravity cues are the reliable ones: floor plane, table edges, printed text. A frame whose text
reads left-to-right is upright; text that reads bottom-to-top needs `rot90cw`.

### 3. Apply the angles

```bash
python orientation.py rotate-keyframes --angles orientation.csv --src-keyframes /data --dst-keyframes /out/keyframes
python orientation.py transform-2d      --angles orientation.csv --input annotations_2d_merged.json --output annotations_2d_2.json
python orientation.py verify            --angles orientation.csv --keyframes /out/keyframes --report orientation_report.csv
```

`verify` writes one row per episode (`session_id, angle_cw, intrinsics_width, intrinsics_height, …`)
so you can see where the recorded intrinsics disagree with the frame size that the coordinates now
live in. `fix-intrinsics` rewrites a single episode if you need it.

## Rule of thumb from this dataset

Rotating the frames changed wrist coverage by **less than 1 percentage point** in every participant
(median per-episode change < 1 pp, largest single-episode change 15.7 pp). In other words:
**orientation normalisation fixes coordinate consistency, it does not improve or degrade tracking
accuracy.** Report it as a reproducibility step, not as an accuracy gain.
