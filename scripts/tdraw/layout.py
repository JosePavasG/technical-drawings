"""Layout helpers: place things where they collide with nothing, and plan a sheet.

Everything here works on the bookkeeping a ``Sheet`` keeps of what is already
drawn (texts, lines, hatches, renders), so a placement is tested *before* it is
drawn. Use these instead of fixed coordinates:

* ``callout`` / ``hdim_free`` / ``vdim_free`` / ``place_tag``: annotations at the
  nearest free spot (rules 14 and 24a).
* ``plan_part_sheet``: scale and position of FRONT / LEFT (or section) / TOP and
  the isometric, as large as the sheet allows and centred in the free area
  (rules 4a-4c, 7a, 11a).
* ``pick_sheet_size``: one sheet size for the whole set (rule 1a).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import drawing as sd
from .drawing import _in_region, _seg_hits_box, _text_on_image

STD_SCALES = [10, 5, 3, 2, 1, 0.5, 0.2, 0.1, 0.05]
SIZE_ORDER = ["A3", "A2", "A1", "A0"]
ISO_VIEW = (1.0, -1.25, 0.8)


def scale_label(s: float) -> str:
    return f"{s:g}:1" if s >= 1 else f"1:{1 / s:g}"


def overlap(a, b, pad: float = 0.0) -> bool:
    return a[0] - pad < b[2] and b[0] - pad < a[2] and a[1] - pad < b[3] and b[1] - pad < a[3]


# ---------------------------------------------------------------------------
# Free-spot tests
# ---------------------------------------------------------------------------
def text_box(sh, x, y, s, size=sd.TXT_DIM, anchor="middle"):
    w = sh.text_width(s, size)
    x0 = {"middle": x - w / 2, "end": x - w}.get(anchor, x)
    return (x0, y - 0.12 * size, x0 + w, y + 0.72 * size)


def is_free(sh, box, segs=(), pad: float = 0.6) -> bool:
    """True when a text box (plus optional new leader segments) would touch nothing
    already on the sheet and stays inside the frame and out of the title block."""
    x0, y0, x1, y1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
    if x0 < sh.x0 + 1 or y0 < sh.y0 + 1 or x1 > sh.x1 - 1 or y1 > sh.y1 - 1:
        return False
    if x0 < sh.x1 and x1 > sh.tb_x and y0 < sh.stack_top + 8:
        return False
    for t in sh._texts:
        if x0 < t[2] and t[0] < x1 and y0 < t[3] and t[1] < y1:
            return False
    for a, b in sh._segs:
        if _seg_hits_box((a[0], a[1], b[0], b[1]), (x0, y0, x1, y1)):
            return False
    for reg in sh._areas:
        if any(_in_region(p, reg) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))):
            return False
    if any(_text_on_image((x0, y0, x1, y1), im) for im in sh._images):
        return False
    for a, b in segs:   # a new leader must not run through existing text
        for t in sh._texts:
            if _seg_hits_box((a[0], a[1], b[0], b[1]),
                             (t[0] - 0.3, t[1] - 0.3, t[2] + 0.3, t[3] + 0.3)):
                return False
    return True


# ---------------------------------------------------------------------------
# Annotations at the nearest free spot
# ---------------------------------------------------------------------------
_ANGLES = (45, -45, 135, -135, 30, -30, 150, -150, 60, -60, 120, -120, 90, -90)


def callout(sh, centre, r, text, prefer=_ANGLES) -> bool:
    """Diameter/note leader on a circle: shortest leader and first angle that is free."""
    for length in (8, 13, 19, 26, 34, 42, 52, 64):
        for a in prefer:
            ra = math.radians(a)
            tip = (centre[0] + r * math.cos(ra), centre[1] + r * math.sin(ra))
            knee = (centre[0] + (r + length) * math.cos(ra),
                    centre[1] + (r + length) * math.sin(ra))
            sgn = 1 if knee[0] >= tip[0] else -1
            w = sh.text_width(text)
            box = text_box(sh, knee[0] + sgn * (2.5 + w / 2), knee[1] + 0.9, text)
            end = (knee[0] + sgn * (3.0 + w), knee[1])
            if is_free(sh, box, [(tip, knee), (knee, end)]):
                sh.leader(tip, knee, text, shoulder=2.0)
                return True
    return False


def hdim_free(sh, a, b, y0, step, text, max_tries=8, **kw):
    """Horizontal dimension on the first row (y0, y0+step, ...) whose text is free.
    A dimension narrower than its text is written outside, on the free left side."""
    w = sh.text_width(text)
    for i in range(max_tries):
        y = y0 + i * step
        if abs(b[0] - a[0]) < w + 5:
            xl = min(a[0], b[0])
            if is_free(sh, (xl - w - 4, y - 0.5, xl - 1.5, y + 3.2), pad=0.3):
                sh.hdim(a, b, y=y, text=text, text_at="left", **kw)
                return y
            continue
        if is_free(sh, text_box(sh, (a[0] + b[0]) / 2, y + 0.9, text), pad=0.4):
            sh.hdim(a, b, y=y, text=text, **kw)
            return y
    sh.hdim(a, b, y=y0, text=text, **kw)
    return y0


def vdim_free(sh, a, b, x0, step, text, max_tries=8, **kw):
    """Vertical dimension on the first column (x0, x0+step, ...) whose text is free."""
    w = sh.text_width(text)
    mid = (a[1] + b[1]) / 2
    for i in range(max_tries):
        x = x0 + i * step
        if abs(b[1] - a[1]) < w + 5:
            yl = min(a[1], b[1])
            if is_free(sh, (x - 3.2, yl - w - 4, x + 0.5, yl - 1.5), pad=0.3):
                sh.vdim(a, b, x=x, text=text, text_at="bottom", **kw)
                return x
            continue
        box = (x - 0.9 - 0.72 * sd.TXT_DIM, mid - w / 2, x - 0.9 + 0.12 * sd.TXT_DIM, mid + w / 2)
        if is_free(sh, box, pad=0.4):
            sh.vdim(a, b, x=x, text=text, **kw)
            return x
    sh.vdim(a, b, x=x0, text=text, **kw)
    return x0


def place_tag(sh, target, text, sides=("right", "left"), balloon=True, r=5.0) -> bool:
    """Balloon (``balloon=True``) or name label beside ``target``: the nearest spot,
    with an orthogonal leader, where it collides with nothing (rule 14)."""
    spots = sorted(((reach + abs(dy), reach, dy) for reach in (8, 12, 16, 22, 30, 38, 48, 60)
                    for dy in (0, 6, -6, 12, -12, 18, -18, 26, -26)), key=lambda s: s[0])
    for _, reach, dy in spots:
        for side in sides:
            sgn = 1 if side == "right" else -1
            knee = (target[0] + sgn * reach, target[1] + dy)
            elbow = (target[0], knee[1])
            if balloon:
                c = (knee[0] + sgn * r, knee[1])
                box = (c[0] - r, c[1] - r, c[0] + r, c[1] + r)
                segs = [(target, elbow), (elbow, (c[0] - sgn * r, c[1]))]
            else:
                w = sh.text_width(text)
                box = text_box(sh, knee[0] + sgn * (4.0 + w / 2), knee[1] + 0.9, text)
                segs = [(target, elbow), (elbow, (knee[0] + sgn * (4.5 + w), knee[1]))]
            if is_free(sh, box, segs, pad=0.8):
                if balloon:
                    sh.balloon(target, c, text, r=r)
                else:
                    sh.label(target, knee, text)
                return True
    return False


# ---------------------------------------------------------------------------
# Sheet planning
# ---------------------------------------------------------------------------
def iso_extent(lo, hi, view_vector=ISO_VIEW) -> tuple[float, float]:
    """Width and height (mm, model scale) of a bounding box seen in the isometric."""
    vv = np.array(view_vector, dtype=float)
    vv /= np.linalg.norm(vv)
    ex = np.cross((0, 0, 1), vv)
    ex /= np.linalg.norm(ex)
    ey = np.cross(vv, ex)
    cs = np.array([(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1])
                   for z in (lo[2], hi[2])], dtype=float)
    return float(np.ptp(cs @ ex)), float(np.ptp(cs @ ey))


@dataclass
class Plan:
    size: str
    scale: float
    front: tuple            # sheet position of the view's model origin
    side: tuple
    top: tuple | None
    iso: tuple              # (x, y, w, h) for iso_panel
    notes: tuple            # (x, y) for note_block
    side_aligned: bool      # False: the section sits in a free area, not beside FRONT


def plan_part_sheet(size, e_front, e_side, e_top, iso_wh, *, n_top=0, n_right=0,
                    dims_on_top=False, section=False, n_notes=5, stack_rows=1,
                    scales=STD_SCALES) -> Plan | None:
    """Largest standard scale at which FRONT, the side view (to its right) and TOP
    (below FRONT) fit the sheet with room for their dimensions, the isometric and the
    notes; the block of views is then centred in the free area.

    ``e_*`` are model-view extents (xmin, ymin, xmax, ymax); ``e_top=None`` drops the
    top view. ``n_top`` / ``n_right`` are how many baseline dimensions stack above /
    right of the dimensioned view (TOP when ``dims_on_top``, else FRONT). A section
    view may leave the row of FRONT when that lets the views be larger.
    """
    W, H = sd.SHEET_SIZES[size]
    x_min, y_min, x_max, y_max = 36.0, 12.0, W - 12.0, H - 12.0
    w_f, h_f = e_front[2] - e_front[0], e_front[3] - e_front[1]
    w_s, h_s = e_side[2] - e_side[0], e_side[3] - e_side[1]
    h_t = (e_top[3] - e_top[1]) if e_top else 0.0
    top_m = (14 + 7 * n_top) if n_top else 4
    side_m = (13 + 7 * (n_right - 1)) if n_right else 0
    notes_top = 10 + 60 + 6 * stack_rows + 6 + 5 * n_notes + 12
    notes_box = (W - 10 - 180 - 5, 0, W, notes_top)
    for s, kf in [(s, kf) for s in scales for kf in (1.0, 0.8, 0.65, 0.5)]:
        k = kf * min(1.0, 0.36 * W / (s * iso_wh[0] * 1.08), 0.58 * H / (s * iso_wh[1] * 1.08))
        iw, ih = s * iso_wh[0] * 1.08 * k, s * iso_wh[1] * 1.08 * k
        iso = (W - 16 - iw, H - 16 - ih, iw, ih)
        iso_box = (iso[0] - 8, iso[1] - 14, W, H)
        f_top = y_max - 12 - (top_m if not dims_on_top else 0) - (12 if section else 0)
        f = (x_min, f_top - s * h_f, x_min + s * w_f, f_top)
        f_r = f[2] + (0 if dims_on_top else side_m)
        if e_top:
            t_top = f[1] - 36 - (top_m if dims_on_top else 3)
            t = (x_min, t_top - s * h_t, x_min + s * w_f, t_top)
            if t[1] - 20 < y_min:
                continue
            t_r = t[2] + (side_m if dims_on_top else 0)
        else:
            t, t_r = None, f_r
            if f[1] - 30 < y_min:
                continue
        cands = [(max(f_r, t_r) + 45, f[1], 22, True)]
        if section and t:
            cands.append((t_r + 45, (t[1] + t[3]) / 2 - s * h_s / 2, 22, False))
            cands.append((W - 18 - s * w_s, (notes_box[3] + iso_box[1]) / 2 + 12 - s * h_s / 2,
                          3, False))
        for cx, cy, pad_l, aligned in cands:
            sv = (cx, cy, cx + s * w_s, cy + s * h_s)

            def blocks(dx, dy):
                out = [(f[0] - 22 + dx, f[1] - 30 + dy, f_r + dx,
                        f[3] + (12 if dims_on_top else top_m) + dy)]
                if t:
                    out.append((t[0] - 22 + dx, t[1] - 20 + dy, t_r + dx,
                                t[3] + (top_m if dims_on_top else 3) + dy))
                sdx, sdy = (dx, dy) if aligned else (0.0, 0.0)
                out.append((sv[0] - pad_l + sdx, sv[1] - 30 + sdy, sv[2] + 6 + sdx, sv[3] + 3 + sdy))
                return out

            def ok(bs):
                if any(b[0] < 14 or b[1] < y_min or b[2] > x_max or b[3] > y_max
                       or overlap(b, iso_box) or overlap(b, notes_box) for b in bs):
                    return False
                return not any(overlap(bs[i], bs[j], 2) for i in range(len(bs))
                               for j in range(i + 1, len(bs)))

            if not ok(blocks(0, 0)):
                continue
            g = blocks(0, 0) if aligned else blocks(0, 0)[:-1]
            gx0, gy0 = min(b[0] for b in g), min(b[1] for b in g)
            gx1, gy1 = max(b[2] for b in g), max(b[3] for b in g)
            x_lim = iso_box[0] - 6 if aligned else sv[0] - 26
            want = (((14 + x_lim) - (gx0 + gx1)) / 2, ((y_min + y_max) - (gy0 + gy1)) / 2)
            dx = dy = 0.0
            for q in (1.0, 0.75, 0.5, 0.25):
                if ok(blocks(want[0] * q, want[1] * q)):
                    dx, dy = want[0] * q, want[1] * q
                    break
                if ok(blocks(0, want[1] * q)):
                    dy = want[1] * q
                    break
            if dx == 0.0 and dy == 0.0:
                for q in (1.0, 0.75, 0.5, 0.25):
                    if ok(blocks(want[0] * q, 0)):
                        dx = want[0] * q
                        break
            sdx, sdy = (dx, dy) if aligned else (0.0, 0.0)
            return Plan(
                size=size, scale=s,
                front=(f[0] + dx - s * e_front[0], f[1] + dy - s * e_front[1]),
                side=(sv[0] + sdx - s * e_side[0], sv[1] + sdy - s * e_side[1]),
                top=(t[0] + dx - s * e_top[0], t[1] + dy - s * e_top[1]) if t else None,
                iso=iso, notes=(W - 10 - 180, notes_top - 10), side_aligned=aligned)
    return None


def pick_sheet_size(plans_for_size, min_paper: float = 90.0) -> str:
    """One size for the whole set: the smallest on which every sheet plans well.

    ``plans_for_size(size)`` returns, for each sheet, ``(plan_or_None, largest view
    side in model mm)``. A sheet plans well when its largest view is at least
    ``min_paper`` mm on paper or it is drawn at 1:1 or larger."""
    for size in SIZE_ORDER:
        res = plans_for_size(size)
        if all(p is not None and (p.scale >= 1 or p.scale * side >= min_paper) for p, side in res):
            return size
    return SIZE_ORDER[-1]
