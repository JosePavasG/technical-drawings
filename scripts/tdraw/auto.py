"""Automatic drawing generation: STEP files in, multi-sheet PDF out.

For every unique part a detail sheet (first-angle views, automatic section
when the part has internal features, overall dimensions, detected diameters,
colour isometric). When a STEP file holds an assembly, an assembly sheet and
an exploded-view sheet (parts list, balloons, trail line) are added.

Usage (CLI):
    python -m step2drawing.auto part_or_assembly.step [more.step] -o drawings.pdf --lang es
"""

from __future__ import annotations

import argparse
import copy
import math
import os
import tempfile
from collections import OrderedDict
from dataclasses import dataclass, field

import cadquery as cq
import numpy as np

from . import drawing as sd
from . import layout as lay
from .stepio import Part, read_step

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
MATERIALS = {  # name: density g/cm3
    "ASA": 1.07, "ABS": 1.04, "PLA": 1.24, "PETG": 1.27, "Nylon PA12": 1.01,
    "Aluminium 6061": 2.70, "Steel": 7.85, "Stainless steel 304": 8.00,
}
METAL = "#C3C9CF"  # purchased / reference parts
PALETTE = ["#1E9FC6", "#FF5A00", "#8CCFE3", "#6C5CE7", "#2ECC71", "#F1C40F", "#E84393"]
METAL = "#C3C9CF"
SCALES = [10, 5, 3, 2, 1, 0.5, 0.2, 0.1, 0.05]
ISO_VIEW = (1.0, 1.25, 0.9)


@dataclass
class Branding:
    company: str = "COMPANY S.A.S."
    dept: str = "Engineering"
    logo: str = ""
    primary: str = "#1D2F3E"
    accent: str = "#FF5A00"


@dataclass
class PartSpec:
    """Editable per-part data (one row per unique part name)."""
    name: str                        # name in the STEP file (key)
    part_number: str = ""
    names: dict = field(default_factory=dict)   # display name per language {"en":..,"es":..}
    material: str = "ASA or ABS (FDM)"
    density: float = 1.07
    color: str = "#1E9FC6"
    reference: bool = False          # purchased / reference part: phantom, no detail sheet
    detail: bool = True              # generate a detail sheet
    qty: int = 1

    def title(self, lang: str) -> str:
        return self.names.get(lang) or self.name


@dataclass
class JobConfig:
    project: str = "Project"
    drawn_by: str = ""
    checked_by: str = ""
    approved_by: str = ""
    date: str = ""
    rev: str = "A"
    rev_desc: str = ""
    tolerance: str = "±0.2 mm (FDM)"
    lang: str = "en"
    assembly_number: str = ""
    assembly_name: str = ""
    assembly_names: dict = field(default_factory=dict)  # per language
    notes: list[str] = field(default_factory=list)
    branding: Branding = field(default_factory=Branding)


TXT = {
    "en": {
        "front": "FRONT VIEW", "top": "TOP VIEW", "left": "LEFT VIEW",
        "section": "SECTION A-A", "exploded": "EXPLODED VIEW", "assembled": "ASSEMBLED",
        "notes": "NOTES", "detail": "Detail drawing", "asm": "Assembly drawing",
        "exp": "Exploded view", "assembly": "assembly", "exp_title": "exploded view",
        "rev_desc": "Initial release", "solid": "solid", "ref": "Reference only",
        "note_mat": "MATERIAL: {m}.", "note_dims": "ALL DIMENSIONS IN MILLIMETRES (mm).",
        "note_tol": "GENERAL TOLERANCE {t} UNLESS OTHERWISE SPECIFIED.",
        "note_edges": "BREAK SHARP EDGES.",
        "note_ref": "REFERENCE PARTS SHOWN IN PHANTOM LINES; NOT SECTIONED.",
        "note_auto": "DIMENSIONS GENERATED AUTOMATICALLY - VERIFY BEFORE RELEASE.",
        "thru": "", "items": "excl. REF parts",
    },
    "es": {
        "front": "VISTA FRONTAL", "top": "VISTA SUPERIOR", "left": "VISTA LATERAL",
        "section": "CORTE A-A", "exploded": "VISTA EXPLOSIONADA", "assembled": "ENSAMBLADO",
        "notes": "NOTAS", "detail": "Plano de pieza", "asm": "Plano de ensamble",
        "exp": "Vista explosionada", "assembly": "ensamble", "exp_title": "despiece",
        "rev_desc": "Emisión inicial", "solid": "sólido", "ref": "Solo referencia",
        "note_mat": "MATERIAL: {m}.", "note_dims": "TODAS LAS COTAS EN MILÍMETROS (mm).",
        "note_tol": "TOLERANCIA GENERAL {t} SALVO INDICACIÓN.",
        "note_edges": "MATAR ARISTAS VIVAS.",
        "note_ref": "PIEZAS DE REFERENCIA EN LÍNEA FANTASMA; NO SE CORTAN.",
        "note_auto": "COTAS GENERADAS AUTOMÁTICAMENTE - VERIFICAR ANTES DE EMITIR.",
        "thru": "", "items": "sin piezas REF",
    },
}


# ---------------------------------------------------------------------------
# Model analysis
# ---------------------------------------------------------------------------
def fmt(v: float) -> str:
    """Dimension text: up to 2 decimals, no trailing zeros."""
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s if s != "-0" else "0"


def bbox3(shape) -> tuple[np.ndarray, np.ndarray]:
    return sd.exact_bbox(shape)


def view_bbox(shape, view_def) -> tuple[float, float, float, float]:
    lo, hi = bbox3(shape)
    corners = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    pts = [sd.project_point(c, *view_def) for c in corners]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def circles(shape) -> list[dict]:
    """Full circular edges: centre, radius and axis direction."""
    out = []
    for e in shape.Edges():
        if e.geomType() != "CIRCLE" or not e.IsClosed():
            continue
        try:
            c = e.Center()
            r = e.radius()
            n = e.normal()
        except Exception:  # noqa: BLE001 - degenerate edge
            continue
        out.append({"c": np.array(c.toTuple()), "r": r, "n": np.array(n.toTuple())})
    return out


def circles_for_view(circs, view_def, tol=1e-3):
    """Circles whose axis is parallel to the view normal, deduplicated."""
    normal, xdir = view_def
    n = np.array(normal, float)
    seen = OrderedDict()
    for c in circs:
        if abs(abs(c["n"] @ n) - 1) > tol:
            continue
        p2 = sd.project_point(c["c"], normal, xdir)
        key = (round(c["r"], 3), round(p2[0], 2), round(p2[1], 2))
        seen[key] = (p2, c["r"])
    groups: dict[float, list] = OrderedDict()
    for (r, _, _), (p2, rr) in seen.items():
        groups.setdefault(r, []).append(p2)
    return sorted(groups.items(), key=lambda kv: -kv[0])


def axis_z(shape, tol=0.02):
    """(x, y) of a vertical revolution axis if the outer outline is a circle
    about it, else None. Returns (x, y, r_outer)."""
    lo, hi = bbox3(shape)
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    w, d = hi[0] - lo[0], hi[1] - lo[1]
    for c in circles(shape):
        if abs(abs(c["n"][2]) - 1) < 1e-3 and abs(c["c"][0] - cx) < tol \
                and abs(c["c"][1] - cy) < tol and abs(2 * c["r"] - min(w, d)) < tol:
            return float(cx), float(cy), float(c["r"])
    return None


def coaxial_bores(shape, ax, r_outer, tol=0.02):
    """Inner cylindrical faces about the vertical axis ``ax``: [(r, z0, z1)],
    one per radius (tallest kept), sorted by radius."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    best: dict[float, tuple] = {}
    for f in shape.Faces():
        a = BRepAdaptor_Surface(f.wrapped)
        if a.GetType() != GeomAbs_Cylinder:
            continue
        cyl = a.Cylinder()
        d, loc, r = cyl.Axis().Direction(), cyl.Location(), cyl.Radius()
        if abs(abs(d.Z()) - 1) > 1e-3 or abs(loc.X() - ax[0]) > tol or abs(loc.Y() - ax[1]) > tol:
            continue
        if r > r_outer - tol:
            continue
        bb = f.BoundingBox()
        key = round(r, 3)
        if key not in best or bb.zlen > best[key][2] - best[key][1]:
            best[key] = (r, bb.zmin, bb.zmax)
    return sorted(best.values())


def pick_scale(w_need: float, h_need: float, w_av: float, h_av: float) -> float:
    for s in SCALES:
        if s * w_need <= w_av and s * h_need <= h_av:
            return s
    return SCALES[-1]


def scale_label(s: float) -> str:
    return lay.scale_label(s)


def extreme_points(polylines):
    pts = [p for l in polylines for p in l]
    xs = np.array([p[0] for p in pts])
    ys = np.array([p[1] for p in pts])
    left = pts[int(np.lexsort((ys, xs))[0])]
    right = pts[int(np.lexsort((ys, -xs))[0])]
    bottom = pts[int(np.lexsort((xs, ys))[0])]
    top = pts[int(np.lexsort((xs, -ys))[0])]
    return left, right, bottom, top


def interior_point(loops, prefer="left"):
    """A point inside a (possibly holed) planar region, near its left side."""
    xs = [p[0] for l in loops for p in l]
    ys = [p[1] for l in loops for p in l]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)

    def inside(x, y):
        hit = False
        for loop in loops:
            for (ax, ay), (bx, by) in zip(loop, loop[1:] + loop[:1]):
                if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                    hit = not hit
        return hit

    best = None
    for fy in np.linspace(0.3, 0.7, 9):
        y = y0 + (y1 - y0) * fy
        for fx in np.linspace(0.02, 0.98, 60):
            x = x0 + (x1 - x0) * fx
            if inside(x, y):
                if best is None or (x < best[0] if prefer == "left" else x > best[0]):
                    best = (x, y)
                break
    return best or ((x0 + x1) / 2, (y0 + y1) / 2)


# ---------------------------------------------------------------------------
# Sheets
# ---------------------------------------------------------------------------
class Builder:
    def __init__(self, cfg: JobConfig, specs: dict[str, PartSpec], work: str):
        self.cfg = cfg
        self.specs = specs
        self.work = work
        self.t = TXT[cfg.lang]
        self.size = "A3"        # one size for the whole set (rule 1a); set by generate()
        self._pre: dict = {}
        self.skipped: list[str] = []   # annotations that found no free place
        sd.set_language(cfg.lang)
        sd.set_theme(cfg.branding.primary, cfg.branding.accent)

    # -- common ----------------------------------------------------------
    def title(self, title, dwg, scale, sheet, mass, doc_type, material):
        c = self.cfg
        return sd.TitleBlockData(
            title=title, dwg_no=dwg or "-", project=c.project, company=c.branding.company,
            dept=c.branding.dept, rev=c.rev, date=c.date, drawn_by=c.drawn_by,
            checked_by=c.checked_by, approved_by=c.approved_by, scale=scale, sheet=sheet,
            units="mm", material=material, mass=mass, size=self.size, tolerance=c.tolerance,
            doc_type=doc_type,
            revisions=[(c.rev, c.rev_desc or self.t["rev_desc"], c.date, c.drawn_by)])

    def notes(self, sheet, x, y, material, extra=()):
        t = self.t
        items = [t["note_mat"].format(m=material.upper()), t["note_dims"],
                 t["note_tol"].format(t=self.cfg.tolerance), t["note_edges"]]
        items += [n.upper() for n in self.cfg.notes] + list(extra)
        sheet.note_block(x, y, t["notes"], [f"{i + 1}. {s}" for i, s in enumerate(items)])

    def png(self, name):
        return os.path.join(self.work, f"{abs(hash(name))}.png")

    # -- planning --------------------------------------------------------
    def n_notes(self):
        return 4 + len(self.cfg.notes)

    def pre(self, part: Part) -> dict:
        """Extents and section decision of a part, computed once."""
        if part.name not in self._pre:
            shape = part.shape
            F, T_, L = sd.VIEW_FRONT, sd.VIEW_TOP, sd.VIEW_LEFT
            vis, hid = sd.hlr_project(shape, *F)
            ln = lambda ls: sum(math.dist(a, b) for l in ls for a, b in zip(l, l[1:]))  # noqa: E731
            lo, hi = bbox3(shape)
            self._pre[part.name] = dict(
                fb=view_bbox(shape, F), tb=view_bbox(shape, T_), lb=view_bbox(shape, L),
                sectioned=ln(hid) > 0.05 * ln(vis), iso=lay.iso_extent(lo, hi, ISO_VIEW))
        return self._pre[part.name]

    def plan_detail(self, part: Part, size: str):
        d = self.pre(part)
        kw = dict(n_right=1, dims_on_top=True, section=d["sectioned"], n_notes=self.n_notes())
        plan = lay.plan_part_sheet(size, d["fb"], d["lb"], d["tb"], d["iso"], **kw)
        side = max(d["fb"][2] - d["fb"][0], d["fb"][3] - d["fb"][1],
                   d["tb"][3] - d["tb"][1])
        return plan, side

    def plan_assembly(self, parts: list[Part], size: str):
        allc = cq.Compound.makeCompound([p.shape for p in parts])
        F, T_, L = sd.VIEW_FRONT, sd.VIEW_TOP, sd.VIEW_LEFT
        fb, tb, lb = view_bbox(allc, F), view_bbox(allc, T_), view_bbox(allc, L)
        lo, hi = bbox3(allc)
        rows = len({p.name for p in parts}) + 3
        n = 1 + (1 if any(self.specs[p.name].reference for p in parts) else 0) + len(self.cfg.notes)
        plan = lay.plan_part_sheet(size, fb, lb, tb, lay.iso_extent(lo, hi, ISO_VIEW),
                                   section=True, n_notes=n, stack_rows=rows)
        return plan, max(fb[2] - fb[0], fb[3] - fb[1], tb[3] - tb[1])

    # -- detail sheet ----------------------------------------------------
    def detail(self, doc, part: Part, sheet_no: str):
        spec = self.specs[part.name]
        shape = part.shape
        t = self.t
        F, T_, L = sd.VIEW_FRONT, sd.VIEW_TOP, sd.VIEW_LEFT
        d = self.pre(part)
        fb, tb, lb, sectioned = d["fb"], d["tb"], d["lb"], d["sectioned"]
        fw, fh = fb[2] - fb[0], fb[3] - fb[1]
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        plan, _ = self.plan_detail(part, self.size)
        if plan is None:
            raise RuntimeError(f"{part.name}: no layout fits sheet {self.size}; use a larger sheet")
        s = plan.scale
        mass = spec.density * shape.Volume() / 1000.0
        pname = spec.title(self.cfg.lang)
        data = self.title(pname, spec.part_number, scale_label(s), sheet_no,
                          f"{mass:.1f} g ({t['solid']})", t["detail"], spec.material)
        sh = doc.new_sheet(data)
        sh.header(pname)

        fv = sh.add_view(shape, F, centre=plan.front, scale=s, label=t["front"], label_gap=22)
        tv = sh.add_view(shape, T_, centre=plan.top, scale=s, label=t["top"],
                         label_gap=22 if sectioned else 14, hidden=not sectioned)
        if sectioned:
            lo, hi = bbox3(shape)
            centre3 = (lo + hi) / 2
            lv = sh.add_section_view([shape], L, tuple(centre3), centre=plan.side, scale=s,
                                     label=t["section"], label_gap=22)
            x_cut = sd.project_point(centre3, *T_)[0]
            sh.section_line(tv.pt(x_cut, tb[3]), tv.pt(x_cut, tb[1]), view_dir=(1, 0))
        else:
            lv = sh.add_view(shape, L, centre=plan.side, scale=s, label=t["left"],
                             label_gap=22, hidden=True)

        # Overall dimensions (Ø for parts of revolution), each on the first free row.
        ax = axis_z(shape)
        fl, fr, fbm, ft = extreme_points(fv.visible)
        wtxt = f"Ø{fmt(2 * ax[2])}" if ax and abs(2 * ax[2] - fw) < 0.02 else fmt(fw)
        lay.hdim_free(sh, fv.pt(fl[0], fb[1]), fv.pt(fr[0], fb[1]), fv.bottom - 9, -7, wtxt)
        lay.vdim_free(sh, fv.pt(fb[0], fbm[1]), fv.pt(fb[0], ft[1]), fv.left - 9, -7, fmt(fh))
        # Diameters per view (circles seen as circles)
        circs = circles(shape)
        top_groups = circles_for_view(circs, T_)
        top_d = [2 * r for r, _ in top_groups]
        if not any(abs(dd - th) < 0.02 and abs(dd - tw) < 0.02 for dd in top_d):
            lay.vdim_free(sh, tv.pt(tb[2], tb[1]), tv.pt(tb[2], tb[3]), tv.right + 9, 7, fmt(th))
        if ax:
            a2 = sd.project_point((ax[0], ax[1], 0), *T_)
            on_axis = lambda c: math.dist(c, a2) < 0.02   # noqa: E731
            # outer Ø is on the front view; inner bores go to the section
            top_groups = [(r, cs) for r, cs in top_groups
                          if abs(r - ax[2]) > 0.02 and not (sectioned and all(map(on_axis, cs)))]
            self._centrelines(sh, fv, tv, lv if sectioned else None, shape, ax)
            if sectioned:
                self._bore_dims(sh, lv, shape, ax)
        self._diameters(sh, tv, top_groups, tb)
        self._diameters(sh, fv, circles_for_view(circs, F), fb, max_n=3)
        if not sectioned:
            self._diameters(sh, lv, circles_for_view(circs, L), lb, max_n=3)

        png = self.png(spec.name + self.cfg.lang)
        sd.render_iso([sd.RenderPart(shape, spec.color, metallic=spec.reference)], png,
                      view_vector=ISO_VIEW)
        sh.iso_panel(png, *plan.iso)
        self.notes(sh, sh.tb_x, sh.stack_top + 10 + 5 * self.n_notes(), spec.material)

    def _centrelines(self, sh, fv, tv, sv, shape, ax):
        """Axis lines in front/section views, centre lines across the top view
        and centre marks on off-axis holes."""
        lo, hi = bbox3(shape)
        for v in (fv, sv):
            if v is None:
                continue
            p = v.p3((ax[0], ax[1], lo[2]))
            q = v.p3((ax[0], ax[1], hi[2]))
            sh.centerline(p, q, overshoot=3)
        c = tv.p3((ax[0], ax[1], hi[2]))
        rr = ax[2] * tv.scale
        sh.centerline((c[0] - rr, c[1]), (c[0] + rr, c[1]), overshoot=3)
        for r, cs in circles_for_view(circles(shape), sd.VIEW_TOP):
            for c2 in cs:
                p = tv.pt(*c2)
                if math.dist(p, c) > 0.5 and r * tv.scale < 6:
                    sh.center_mark(p, r * tv.scale + 1.5)

    def _bore_dims(self, sh, sv, shape, ax):
        """Inner diameters across the section at mid-height of each bore, with the text
        beside the axis (never on the centreline). Bores too small to hold their text
        are dimensioned below the view."""
        used: list[float] = []
        below = sv.bottom - 9
        for r, z0, z1 in coaxial_bores(shape, ax, ax[2]):
            text = f"Ø{fmt(2 * r)}"
            w = sh.text_width(text)
            a = sv.p3((ax[0], ax[1] - r, z0))
            b = sv.p3((ax[0], ax[1] + r, z0))
            y = sv.p3((ax[0], ax[1], (z0 + z1) / 2))[1]
            inside = lay.text_box(sh, (a[0] + b[0]) / 2 + w / 2 + 2.5, y + 0.9, text)
            if (z1 - z0) * sv.scale < 8 or r * sv.scale < w + 6 or not lay.is_free(sh, inside):
                below = lay.hdim_free(sh, a, b, below, -7, text) - 7
                continue
            while any(abs(y - u) < 4.2 for u in used):
                y -= 4.2
            used.append(y)
            sh.hdim((a[0], y), (b[0], y), y=y, text=text, text_at="middle", text_dx=w / 2 + 2.5)

    def _diameters(self, sh, view, groups, vb, max_n=6):
        """Diameter callouts at the nearest free spot; skipped (and reported) when a
        hole has no free place, instead of being drawn on top of something."""
        for r, centres in groups[:max_n]:
            n = len(centres)
            label = (f"{n}× " if n > 1 else "") + f"Ø{fmt(2 * r)}"
            if not lay.callout(sh, view.pt(*centres[0]), r * view.scale, label):
                self.skipped.append(f"{label}: no free place for the callout")

    # -- assembly sheet -------------------------------------------------
    def assembly(self, doc, parts: list[Part], items: dict[str, str], sheet_no: str):
        """Views, balloons and parts list. No dimensions (rule 7b)."""
        t = self.t
        cfg = self.cfg
        real = [p for p in parts if not self.specs[p.name].reference]
        refs = [p for p in parts if self.specs[p.name].reference]
        comp = cq.Compound.makeCompound([p.shape for p in real])
        allc = cq.Compound.makeCompound([p.shape for p in parts])
        F, T_, L = sd.VIEW_FRONT, sd.VIEW_TOP, sd.VIEW_LEFT
        fb = view_bbox(allc, F)
        plan, _ = self.plan_assembly(parts, self.size)
        if plan is None:
            raise RuntimeError(f"assembly: no layout fits sheet {self.size}; use a larger sheet")
        s = plan.scale
        mass = sum(self.specs[p.name].density * p.shape.Volume() / 1000 for p in real)
        name = (cfg.assembly_names.get(cfg.lang) or cfg.assembly_name
                or f"{cfg.project} {t['assembly']}")
        data = self.title(name, cfg.assembly_number, scale_label(s), sheet_no,
                          f"{mass:.1f} g ({t['items']})", t["asm"], "-")
        sh = doc.new_sheet(data)
        sh.no_dims = True
        sh.header(name)

        fv = sh.add_view(comp, F, centre=plan.front, scale=s, label=t["front"], label_gap=24)
        if refs:  # exterior view: only what protrudes from the real parts
            rb = view_bbox(comp, F)
            sh.add_reference([p.shape for p in refs], fv, clip=lambda x, y: not (
                rb[0] - 1e-3 <= x <= rb[2] + 1e-3 and rb[1] - 1e-3 <= y <= rb[3] + 1e-3))
        ax = axis_z(comp)
        lo, hi = bbox3(allc)
        centre3 = tuple((lo + hi) / 2)
        x_cut = sd.project_point(centre3, *F)[0]
        sh.section_line(fv.pt(x_cut, fb[3]), fv.pt(x_cut, fb[1]), view_dir=(1, 0), ext=5)
        sv = sh.add_section_view([p.shape for p in real], L, centre3, centre=plan.side, scale=s,
                                 label=t["section"], label_gap=20, hatch_spacing=1.6)
        if refs:
            sh.add_reference([p.shape for p in refs], sv)
        if ax:
            for v in (fv, sv):
                sh.centerline(v.p3((ax[0], ax[1], lo[2])), v.p3((ax[0], ax[1], hi[2])), overshoot=3)
        tv = sh.add_view(comp, T_, centre=plan.top, scale=s, label=t["top"], label_gap=14)
        if refs:
            sh.add_reference([p.shape for p in refs], tv)

        png = self.png("assembly")
        sd.render_iso([sd.RenderPart(p.shape, self.specs[p.name].color,
                                     metallic=self.specs[p.name].reference) for p in parts],
                      png, view_vector=ISO_VIEW)
        sh.iso_panel(png, *plan.iso)
        sh.parts_list(self.bom(parts, items))
        extra = [t["note_ref"]] if refs else []
        lines = [t["note_dims"]] + extra + [n.upper() for n in cfg.notes]
        sh.note_block(sh.tb_x, sh.stack_top + 10 + 5 * len(lines), t["notes"],
                      [f"{i + 1}. {n}" for i, n in enumerate(lines)])
        # Balloons last, so they avoid everything else: one per item, beside its part.
        done = set()
        for idx, loops in sv.regions:
            pname = real[idx].name
            if pname in done:
                continue
            done.add(pname)
            if not lay.place_tag(sh, interior_point(loops), items[pname]):
                self.skipped.append(f"balloon {items[pname]}: no free place")

    def bom(self, parts, items):
        rows, seen = [], OrderedDict()
        for p in parts:
            seen[p.name] = seen.get(p.name, 0) + 1
        for pname, qty in seen.items():
            sp = self.specs[pname]
            mat = self.t["ref"] if sp.reference else sp.material
            rows.append((items[pname], str(qty), sp.part_number or "-", sp.title(self.cfg.lang),
                         mat))
        return rows

    # -- exploded sheet -------------------------------------------------
    def exploded(self, doc, parts: list[Part], items: dict[str, str], sheet_no: str):
        t, cfg = self.t, self.cfg
        name = (cfg.assembly_names.get(cfg.lang) or cfg.assembly_name
                or f"{cfg.project} {t['assembly']}")
        real = [p for p in parts if not self.specs[p.name].reference]
        mass = sum(self.specs[p.name].density * p.shape.Volume() / 1000 for p in real)
        data = self.title(f"{name} - {t['exp_title']}", cfg.assembly_number, "", sheet_no,
                          f"{mass:.1f} g ({t['items']})", t["exp"], "-")
        sh = doc.new_sheet(data)
        sh.header(f"{name} - {t['exp_title']}")
        sh.check_fill = True

        # explode along Z: parts ordered by their centre height, evenly spread
        zc = [float((bbox3(p.shape)[0][2] + bbox3(p.shape)[1][2]) / 2) for p in parts]
        order = np.argsort(zc)
        spans = [bbox3(p.shape) for p in parts]
        # equal *visual* clearance: in the iso (elevation ~19 deg) a part of
        # radius r rises/drops ~0.32 r on screen, so wide facing parts need more gap
        radius = [float(max(h[0] - l[0], h[1] - l[1])) / 2 for l, h in spans]
        offsets = [0.0] * len(parts)
        top, r_prev = None, 0.0
        for i in order:
            lo_z, hi_z = float(spans[i][0][2]), float(spans[i][1][2])
            gap = (6.0 + 0.32 * (r_prev + radius[i])) / 0.94
            offsets[i] = 0.0 if top is None else top + gap - lo_z
            top, r_prev = hi_z + offsets[i], radius[i]
        mid = (max(offsets) + min(offsets)) / 2
        offsets = [o - mid for o in offsets]
        lo, hi = bbox3(cq.Compound.makeCompound([p.shape for p in parts]))
        cxy = (lo[:2] + hi[:2]) / 2
        z_top = max(bbox3(p.shape)[1][2] + offsets[i] for i, p in enumerate(parts))
        z_bot = min(bbox3(p.shape)[0][2] + offsets[i] for i, p in enumerate(parts))
        ext: list = []
        png = self.png("exploded")
        norm = sd.render_iso(
            [sd.RenderPart(p.shape, self.specs[p.name].color, offset=(0, 0, offsets[i]),
                           metallic=self.specs[p.name].reference)
             for i, p in enumerate(parts)],
            png, view_vector=(1.0, 1.25, 0.55), window=(1600, 2600),
            anchors=[(cxy[0], cxy[1], z_bot - 4), (cxy[0], cxy[1], z_top + 6)],
            extremes_out=ext)

        def trail(box):
            ix, iy, iw, ih = box
            a, b = [(ix + u * iw, iy + v * ih) for u, v in norm]
            sh.line(a, b, lw=0.3, dash=[7, 1.2, 1.2, 1.2], color=sd.INK_SOFT)

        sh.no_dims = True
        sh.parts_list(self.bom(parts, items))
        # Exploded render over the free area left of the title block, with room for tags.
        box = (sh.x0 + 45, sh.y0 + 12, sh.tb_x - sh.x0 - 100, sh.y1 - sh.y0 - 24)
        ix, iy, iw, ih = sh.iso_panel(png, *box, caption=t["exploded"], underlay=trail)
        room = sh.y1 - 10 - (sh.stack_top + 16)
        if room > 45:
            sh.iso_panel(self.png("assembly"), sh.tb_x + 20, sh.stack_top + 16,
                         sh.x1 - sh.tb_x - 40, room, caption=t["assembled"])
        done = set()
        for i, p in enumerate(parts):
            if p.name in done:
                continue
            done.add(p.name)
            ref = items[p.name] == "REF"   # reference part: name label, not a balloon
            text = f"{self.specs[p.name].title(cfg.lang).upper()} (REF.)" if ref else items[p.name]
            placed = False
            for side in ("right", "left"):
                u, v = ext[i][side]
                if lay.place_tag(sh, (ix + u * iw, iy + v * ih), text, sides=(side,),
                                 balloon=not ref, r=5.5):
                    placed = True
                    break
            if not placed:
                self.skipped.append(f"{text}: no free place in the exploded view")


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def load_parts(paths: list[str]) -> list[tuple[str, list[Part]]]:
    return [(p, read_step(p)) for p in paths]


def default_specs(files: list[tuple[str, list[Part]]]) -> dict[str, PartSpec]:
    """One spec per unique part name. Same colour for every part by default
    (rule 12); set ``color`` per part in job.json when they differ."""
    specs: dict[str, PartSpec] = OrderedDict()
    for _, parts in files:
        for p in parts:
            specs.setdefault(p.name, PartSpec(name=p.name))
    return specs


def loc(value, lang: str):
    """Pick the language variant of a value given as str or {"en": .., "es": ..}."""
    if isinstance(value, dict):
        return value.get(lang) or next(iter(value.values()), "")
    return value


def localize(specs: dict[str, PartSpec], cfg: JobConfig):
    """Copies of specs/cfg with per-language fields resolved for ``cfg.lang``."""
    lang = cfg.lang
    out = {}
    for k, sp in specs.items():
        sp2 = copy.copy(sp)
        sp2.material = loc(sp.material, lang)
        out[k] = sp2
    cfg2 = copy.copy(cfg)
    cfg2.rev_desc = loc(cfg.rev_desc, lang)
    cfg2.tolerance = loc(cfg.tolerance, lang)
    notes = loc(cfg.notes, lang) if isinstance(cfg.notes, dict) else cfg.notes
    cfg2.notes = list(notes or [])
    return out, cfg2


def generate(files: list[tuple[str, list[Part]]], specs: dict[str, PartSpec],
             cfg: JobConfig, out_pdf: str, progress=None) -> str:
    """Build the PDF. ``progress(fraction, message)`` is called between sheets."""
    work = tempfile.mkdtemp(prefix="step2drawing_")
    specs, cfg = localize(specs, cfg)
    b = Builder(cfg, specs, work)
    unique: OrderedDict[str, Part] = OrderedDict()
    assemblies = []
    for _, parts in files:
        for p in parts:
            unique.setdefault(p.name, p)
        if len(parts) > 1:
            assemblies.append(parts)
    detail_parts = [p for p in unique.values()
                    if specs[p.name].detail and not specs[p.name].reference]
    n_sheets = len(detail_parts) + 2 * len(assemblies)
    b.size = lay.pick_sheet_size(lambda size: [b.plan_detail(p, size) for p in detail_parts]
                                 + [b.plan_assembly(a, size) for a in assemblies])
    doc = sd.DrawingDocument(out_pdf, title=f"{cfg.project} - drawings", author=cfg.drawn_by)
    k = 0

    if progress is None:
        # No reporter given (a project script): report next to the PDF for a live viewer.
        from . import progress as live
        live_dir = os.path.dirname(os.path.abspath(out_pdf))
        live.ensure(live_dir, "draft", cfg.project)
        progress = lambda f, m: live.update(live_dir, m, f)  # noqa: E731

    def step(msg):
        nonlocal k
        k += 1
        if progress:
            progress(k / max(n_sheets, 1), msg)

    if cfg.branding.logo:
        sd.DEFAULT_LOGO = cfg.branding.logo  # used by new sheets
    orig_new = doc.new_sheet
    doc.new_sheet = lambda data: orig_new(data, logo=cfg.branding.logo)  # type: ignore

    sheet_i = 0
    for asm in assemblies:
        items, n = {}, 0
        for p in asm:
            if p.name in items:
                continue
            if specs[p.name].reference:
                items[p.name] = "REF"
            else:
                n += 1
                items[p.name] = str(n)
        sheet_i += 1
        b.assembly(doc, asm, items, f"{sheet_i}/{n_sheets}")
        step("assembly")
        sheet_i += 1
        b.exploded(doc, asm, items, f"{sheet_i}/{n_sheets}")
        step("exploded view")
    for p in detail_parts:
        sheet_i += 1
        b.detail(doc, p, f"{sheet_i}/{n_sheets}")
        step(p.name)
    doc.save()
    if b.skipped:
        import sys
        print("ANNOTATIONS NOT PLACED (add them by hand):", file=sys.stderr)
        for m in b.skipped:
            print(f"  - {m}", file=sys.stderr)
    return out_pdf


def main():
    ap = argparse.ArgumentParser(description="STEP -> technical drawings (PDF)")
    ap.add_argument("step", nargs="+")
    ap.add_argument("-o", "--out", default="drawings.pdf")
    ap.add_argument("--lang", choices=["en", "es"], default="en")
    ap.add_argument("--project", default="Project")
    ap.add_argument("--company", default="COMPANY S.A.S.")
    ap.add_argument("--logo", default="")
    ap.add_argument("--drawn-by", default="")
    args = ap.parse_args()
    files = load_parts(args.step)
    specs = default_specs(files)
    cfg = JobConfig(project=args.project, drawn_by=args.drawn_by, lang=args.lang,
                    branding=Branding(company=args.company, logo=args.logo))
    print(generate(files, specs, cfg, args.out, progress=lambda f, m: print(f"{f:4.0%} {m}")))


if __name__ == "__main__":
    main()
