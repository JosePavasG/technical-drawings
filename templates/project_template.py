#!/usr/bin/env python3
"""Project script template: refine a drawing by hand after the automatic draft.

Copy next to the STEP files, edit the CONFIG block, then add the functional
dimensions in ``detail_sheet`` (see references/api.md and references/rules.md).

    ~/.venvs/technical-drawings/bin/python project_template.py --lang both
"""

from __future__ import annotations

import argparse
import os
import sys

SKILL = os.path.expanduser("~/.claude/skills/technical-drawings")
sys.path.insert(0, os.path.join(SKILL, "scripts"))

from tdraw import drawing as sd  # noqa: E402
from tdraw import layout as lay  # noqa: E402
from tdraw.auto import view_bbox  # noqa: E402
from tdraw import progress  # noqa: E402

# ---- CONFIG ---------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "drawings")  # PDFs, previews and progress.json
STEP = os.path.join(HERE, "part.step")
LOGO = os.path.expanduser("~/path/to/logo.png")
COLOR = "#1E9FC6"
SIZE = "A3"          # one size for the whole set; raise it if plan_part_sheet returns None
ISO_VIEW = (1.0, -1.0, 0.85)
STRINGS = {
    "en": dict(title="Part Name", material="ASA or ABS - FDM 3D printing",
               doc_type="Detail drawing", rev_desc="Initial release",
               tol="±0.2 mm (FDM) unless noted", iso="ISOMETRIC VIEW",
               notes=["MATERIAL: ASA OR ABS, FDM 3D PRINTING.",
                      "COLOUR: MATCH APPROVED SAMPLE.",
                      "ALL DIMENSIONS IN MILLIMETRES (mm).",
                      "GENERAL TOLERANCE ±0.2 mm UNLESS OTHERWISE SPECIFIED.",
                      "REMOVE SUPPORTS AND BREAK SHARP EDGES.",
                      "FINISH: SMOOTH VISIBLE SURFACES, NO VISIBLE LAYER LINES."]),
    "es": dict(title="Nombre de la pieza", material="ASA o ABS - impresión 3D FDM",
               doc_type="Plano de detalle", rev_desc="Emisión inicial",
               tol="±0,2 mm (FDM) salvo indicación", iso="VISTA ISOMÉTRICA",
               notes=["MATERIAL: ASA O ABS, IMPRESIÓN 3D FDM.",
                      "COLOR: SEGÚN MUESTRA APROBADA.",
                      "TODAS LAS COTAS EN MILÍMETROS (mm).",
                      "TOLERANCIA GENERAL ±0,2 mm SALVO INDICACIÓN.",
                      "RETIRAR SOPORTES Y MATAR ARISTAS VIVAS.",
                      "ACABADO: SUPERFICIES VISIBLES LISAS, SIN LÍNEAS DE CAPA."]),
}
COMMON = dict(project="Project", company="COMPANY S.A.S.", dept="Engineering",
              rev="A", date="DD/MM/YY", drawn_by="Name", checked_by="",
              approved_by="", units="mm", size=SIZE)
# ---------------------------------------------------------------------------


def fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def detail_sheet(doc, shape, T, png):
    lo, hi = sd.exact_bbox(shape)
    F, TOP, L = sd.VIEW_FRONT, sd.VIEW_TOP, sd.VIEW_LEFT
    # Plan first: largest scale that fits, views centred, isometric sized to the views.
    # n_top / n_right reserve room for the dimensions you stack above / right of FRONT.
    plan = lay.plan_part_sheet(SIZE, view_bbox(shape, F), view_bbox(shape, L), view_bbox(shape, TOP),
                               lay.iso_extent(lo, hi, ISO_VIEW), n_top=0, n_right=0,
                               n_notes=len(T["notes"]))
    if plan is None:
        raise SystemExit(f"Nothing fits on {SIZE}: use a larger sheet size for the whole set.")
    data = sd.TitleBlockData(title=T["title"], dwg_no="PRJ-001", scale=lay.scale_label(plan.scale),
                             sheet="1/1", material=T["material"], tolerance=T["tol"],
                             mass=f"{shape.Volume() / 1000 * 1.07:.1f} g",
                             doc_type=T["doc_type"],
                             revisions=[("A", T["rev_desc"], COMMON["date"], COMMON["drawn_by"])],
                             **COMMON)
    s = doc.new_sheet(data, logo=LOGO)
    s.header(T["title"])
    # First angle: TOP below FRONT, LEFT to the right of FRONT.
    fv = s.add_view(shape, F, centre=plan.front, scale=plan.scale,
                    label=sd.tr("front_view"), label_gap=22)
    tv = s.add_view(shape, TOP, centre=plan.top, scale=plan.scale,
                    label=sd.tr("top_view"), label_gap=14)
    lv = s.add_view(shape, L, centre=plan.side, scale=plan.scale,
                    label=sd.tr("left_view"), label_gap=22)
    sd.render_iso([sd.RenderPart(shape, COLOR)], png, view_vector=ISO_VIEW)
    s.iso_panel(png, *plan.iso, caption=T["iso"])
    s.note_block(s.tb_x, s.stack_top + 10 + 5 * len(T["notes"]), sd.tr("notes"),
                 [f"{i}. {n}" for i, n in enumerate(T["notes"], 1)])
    # Overall dimensions on the first free row/column (replace/extend with the functional
    # ones: lay.hdim_free, lay.vdim_free, lay.callout).
    lay.hdim_free(s, fv.p3((lo[0], 0, lo[2])), fv.p3((hi[0], 0, lo[2])), fv.bottom - 9, -7,
                  fmt(hi[0] - lo[0]))
    lay.vdim_free(s, fv.p3((hi[0], 0, lo[2])), fv.p3((hi[0], 0, hi[2])), fv.left - 9, -7,
                  fmt(hi[2] - lo[2]))
    return fv, tv, lv


def build(lang: str, fraction: float = 0.0):
    sd.set_language(lang)
    T = STRINGS[lang]
    progress.update(OUT, f"{lang.upper()}: loading the model", fraction)
    shape = sd.load_step(STEP)
    os.makedirs(OUT, exist_ok=True)
    out = os.path.join(OUT, f"{os.path.splitext(os.path.basename(STEP))[0]}_{lang.upper()}.pdf")
    doc = sd.DrawingDocument(out, title=T["title"], author=COMMON["drawn_by"])
    progress.update(OUT, f"{lang.upper()}: drawing the detail sheet")
    detail_sheet(doc, shape, T, os.path.join(OUT, "_iso.png"))
    doc.save()
    pages = sd.render_pdf_pages(out, os.path.join(OUT, "preview", lang), dpi=110)
    for p in pages:
        print("preview:", p)
    print(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["en", "es", "both"], default="en")
    a = ap.parse_args()
    langs = ["en", "es"] if a.lang == "both" else [a.lang]
    progress.start(OUT, "refine", STRINGS[langs[0]]["title"], "Refining the drawing")
    for i, lg in enumerate(langs):
        build(lg, i / len(langs))
    progress.update(OUT, "Refined: review the sheets", 1.0)
