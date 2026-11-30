#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""orientation.py — EmbodiData orientation normalization (reproducible step).

Why this exists
---------------
The capture app writes every movie as a landscape 1280x720 stream with a
-90 display-matrix rotation.  Depending on how the phone was mounted on the
head, the *content* ends up in one of three states once the movie is rotated
to its display orientation:

    up        already upright
    rot90cw   needs another  90 deg clockwise
    rot90ccw  needs another  90 deg counter-clockwise (270 deg clockwise)

A single metadata-driven rotation therefore cannot make every episode upright.
This tool applies a per-episode angle recorded in a CSV, and keeps every
orientation-dependent artefact consistent:

    keyframes (JPEG)         rotated in place / to an output tree
    merged 2D annotations    coordinates transformed, frame size recorded
    camera intrinsics        checked (and optionally rewritten) against the
                             size of the frame the coordinates live in
    overlay video            re-rendered by the HandTraj pipeline itself

Angles
------
`--angles` points at a CSV with a header and at least two columns:

    session_id,orientation
    S20260722_171241,up
    S20261109_170042,rot90ccw

Accepted values: up | 0 | rot90cw | 90cw | rot90ccw | 90ccw | rot180 | 180.

Usage
-----
    # 1. rotate the keyframes of every episode
    python orientation.py rotate-keyframes --angles orientation.csv \
        --src-keyframes F:/db --dst-keyframes F:/out/keyframes

    # 2. transform the merged 2D annotation file
    python orientation.py transform-2d --angles orientation.csv \
        --input annotations_2d_merged.json --output annotations_2d_2.json

    # 3. check that intrinsics match the frame size actually used
    python orientation.py verify --angles orientation.csv --keyframes F:/out/keyframes \
        --report orientation_report.csv

    # 4. (optional) rewrite the intrinsics of one episode to the frame size
    python orientation.py fix-intrinsics --episode F:/out/S20261109_170042
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
from typing import Dict, Iterable, List, Sequence, Tuple

# --------------------------------------------------------------------------- #
# angle handling
# --------------------------------------------------------------------------- #

_ANGLE_ALIASES = {
    'up': 0, '0': 0, 'none': 0,
    'rot90cw': 90, '90cw': 90, 'cw': 90,
    'rot90ccw': 270, '90ccw': 270, 'ccw': 270,
    'rot180': 180, '180': 180, 'flip180': 180,
}


def parse_angle(value: str) -> int:
    """Map a label from the orientation CSV to clockwise degrees (0/90/180/270)."""
    key = str(value).strip().lower()
    if key not in _ANGLE_ALIASES:
        raise ValueError('unknown orientation %r (expected one of %s)'
                         % (value, ', '.join(sorted(set(_ANGLE_ALIASES)))))
    return _ANGLE_ALIASES[key]


def load_angles(path: str) -> Dict[str, int]:
    """Read the per-episode orientation table."""
    out: Dict[str, int] = {}
    with io.open(path, encoding='utf-8-sig', newline='') as fh:
        for row in csv.DictReader(fh):
            sid = (row.get('session_id') or row.get('episode_id') or '').strip()
            if not sid:
                continue
            out[sid] = parse_angle(row.get('orientation', 'up'))
    return out


# --------------------------------------------------------------------------- #
# coordinate transform
# --------------------------------------------------------------------------- #

def rotate_size(w: int, h: int, cw: int) -> Tuple[int, int]:
    """Size of a w x h frame after rotating it `cw` degrees clockwise."""
    return (h, w) if cw % 180 == 90 else (w, h)


def rotate_points(points: Sequence[Sequence[float]], cw: int,
                  w: int, h: int) -> List[List[float]]:
    """Rotate pixel coordinates clockwise by `cw` degrees.

    `points` are (x, y) pairs in a w x h frame; the result lives in the rotated
    frame of size rotate_size(w, h, cw).
    """
    out = []
    for p in points:
        x, y = float(p[0]), float(p[1])
        if cw % 360 == 0:
            out.append([x, y])
        elif cw % 360 == 90:
            out.append([h - 1.0 - y, x])
        elif cw % 360 == 180:
            out.append([w - 1.0 - x, h - 1.0 - y])
        elif cw % 360 == 270:
            out.append([y, w - 1.0 - x])
        else:                                   # pragma: no cover
            raise ValueError(cw)
    return out


def rotate_image(img, cw: int):
    """Rotate a PIL image clockwise by `cw` degrees."""
    from PIL import Image
    if cw % 360 == 90:
        return img.transpose(Image.ROTATE_270)      # PIL rotates counter-clockwise
    if cw % 360 == 180:
        return img.transpose(Image.ROTATE_180)
    if cw % 360 == 270:
        return img.transpose(Image.ROTATE_90)
    return img


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #

def cmd_rotate_keyframes(args) -> int:
    from PIL import Image

    angles = load_angles(args.angles)
    done = skipped = 0
    for sid, cw in sorted(angles.items()):
        src = os.path.join(args.src_keyframes, sid)
        if not os.path.isdir(src):
            skipped += 1
            continue
        dst = os.path.join(args.dst_keyframes or args.src_keyframes, sid)
        os.makedirs(dst, exist_ok=True)
        for name in sorted(os.listdir(src)):
            if not name.lower().endswith(('.jpg', '.jpeg', '.png')):
                continue
            img = Image.open(os.path.join(src, name))
            rotate_image(img, cw).save(os.path.join(dst, name),
                                       quality=args.quality)
        done += 1
    print('rotate-keyframes: %d episodes rotated, %d skipped' % (done, skipped))
    return 0


def cmd_transform_2d(args) -> int:
    angles = load_angles(args.angles)
    with io.open(args.input, encoding='utf-8') as fh:
        data = json.load(fh)
    records = data.get('records') or []
    w0 = int(args.width)
    h0 = int(args.height)
    touched = 0
    for rec in records:
        cw = angles.get(rec.get('session') or rec.get('session_id'), 0)
        rec['orientation_extra_cw'] = cw
        rec['frame_width'], rec['frame_height'] = rotate_size(w0, h0, cw)
        for hand in rec.get('hands') or []:
            if hand.get('wrist'):
                hand['wrist'] = rotate_points([hand['wrist']], cw, w0, h0)[0]
            kps = hand.get('keypoints')
            if kps:
                idx = [i for i, p in enumerate(kps) if p]
                moved = rotate_points([kps[i] for i in idx], cw, w0, h0)
                for j, i in enumerate(idx):
                    kps[i] = moved[j]
        touched += 1
    data['coordinate_convention'] = {
        'source': 'encoded/display frame rotated per episode',
        'angles': 'orientation_extra_cw (clockwise degrees)',
        'source_size': [w0, h0],
    }
    with io.open(args.output, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False)
    print('transform-2d: %d records written to %s' % (touched, args.output))
    return 0


def _intrinsics_of(episode: str):
    path = os.path.join(episode, 'hand_annotation', 'camera_baseline.json')
    if not os.path.exists(path):
        return None, path
    with io.open(path, encoding='utf-8') as fh:
        obj = json.load(fh)
    return obj.get('intrinsics') or {}, path


def cmd_verify(args) -> int:
    from PIL import Image

    angles = load_angles(args.angles)
    rows = []
    bad = 0
    for sid, cw in sorted(angles.items()):
        episode = os.path.join(args.episodes_root, sid) if args.episodes_root else None
        intr = {}
        if episode:
            intr, _ = _intrinsics_of(episode)
            intr = intr or {}
        kf_dir = os.path.join(args.keyframes, sid) if args.keyframes else None
        kf_size = None
        if kf_dir and os.path.isdir(kf_dir):
            names = sorted(n for n in os.listdir(kf_dir)
                           if n.lower().endswith(('.jpg', '.jpeg', '.png')))
            if names:
                with Image.open(os.path.join(kf_dir, names[0])) as im:
                    kf_size = im.size
        iw, ih = intr.get('width'), intr.get('height')
        ok = None
        if kf_size and iw and ih:
            ok = (int(iw), int(ih)) == (int(kf_size[0]), int(kf_size[1]))
            if not ok:
                bad += 1
        rows.append([sid, cw, iw, ih, kf_size[0] if kf_size else '',
                     kf_size[1] if kf_size else '', '' if ok is None else int(ok)])
    header = ['session_id', 'angle_cw', 'intrinsics_width', 'intrinsics_height',
              'keyframe_width', 'keyframe_height', 'match']
    if args.report:
        with io.open(args.report, 'w', encoding='utf-8-sig', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(header)
            w.writerows(rows)
        print('verify: %d episodes, %d mismatches -> %s' % (len(rows), bad, args.report))
    else:
        w = csv.writer(sys.stdout)
        w.writerow(header)
        w.writerows(rows)
        print('# %d episodes, %d mismatches' % (len(rows), bad), file=sys.stderr)
    return 0 if bad == 0 else 1


def cmd_fix_intrinsics(args) -> int:
    from PIL import Image

    intr, path = _intrinsics_of(args.episode)
    if intr is None:
        print('no camera_baseline.json under %s' % args.episode, file=sys.stderr)
        return 2
    kf_dir = os.path.join(args.episode, 'processed', 'keyframes')
    size = (int(intr.get('width') or 0), int(intr.get('height') or 0))
    if os.path.isdir(kf_dir) and not args.from_intrinsics:
        names = sorted(n for n in os.listdir(kf_dir)
                       if n.lower().endswith(('.jpg', '.jpeg', '.png')))
        if names:
            with Image.open(os.path.join(kf_dir, names[0])) as im:
                size = im.size
    w, h = size
    if not w or not h:
        print('cannot determine frame size for %s' % args.episode, file=sys.stderr)
        return 2
    with io.open(path, encoding='utf-8') as fh:
        obj = json.load(fh)
    new = dict(obj.get('intrinsics') or {})
    fx = new.get('fx') or 0.73 * max(w, h)
    new.update({'fx': fx, 'fy': new.get('fy') or fx,
                'cx': w / 2.0, 'cy': h / 2.0, 'width': w, 'height': h})
    obj['intrinsics'] = new
    with io.open(path, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    print('fix-intrinsics: %s -> %dx%d cx=%.1f cy=%.1f' % (path, w, h, w / 2.0, h / 2.0))
    return 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='command', required=True)

    k = sub.add_parser('rotate-keyframes', help='rotate per-episode keyframes')
    k.add_argument('--angles', required=True)
    k.add_argument('--src-keyframes', required=True)
    k.add_argument('--dst-keyframes', default=None)
    k.add_argument('--quality', type=int, default=95)
    k.set_defaults(func=cmd_rotate_keyframes)

    t = sub.add_parser('transform-2d', help='rotate 2D annotation coordinates')
    t.add_argument('--angles', required=True)
    t.add_argument('--input', required=True)
    t.add_argument('--output', required=True)
    t.add_argument('--width', type=int, default=720)
    t.add_argument('--height', type=int, default=1280)
    t.set_defaults(func=cmd_transform_2d)

    v = sub.add_parser('verify', help='check intrinsics against the frame size')
    v.add_argument('--angles', required=True)
    v.add_argument('--episodes-root', default=None)
    v.add_argument('--keyframes', default=None)
    v.add_argument('--report', default=None)
    v.set_defaults(func=cmd_verify)

    f = sub.add_parser('fix-intrinsics', help='rewrite one episode intrinsics')
    f.add_argument('--episode', required=True)
    f.add_argument('--from-intrinsics', action='store_true',
                   help='keep the recorded size instead of reading a keyframe')
    f.set_defaults(func=cmd_fix_intrinsics)
    return p


def main(argv: Iterable[str] | None = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    return args.func(args)


if __name__ == '__main__':
    raise SystemExit(main())
