#!/usr/bin/env python3
"""Automatic first draft: STEP file(s) -> technical drawings PDF (+ PNG previews).

    python generate.py part.step [assembly.step ...] --job job.json --lang both -o out/

job.json (all keys optional) - see templates/job.example.json:
    project, drawn_by, checked_by, approved_by, date, rev, rev_desc, tolerance,
    assembly_number, assembly_names {en, es}, notes [..],
    brand: path to brand.json  (default ~/.config/technical-drawings/brand.json)
    Text values (material, rev_desc, tolerance, notes) may be a string or {"en": .., "es": ..}.
    parts: {"<name in STEP>": {part_number, names {en, es}, material, density,
                               color, reference, detail}}
Prints the detected part names first, so job.json can be completed on a second run.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tdraw import auto, drawing, progress  # noqa: E402

DEFAULT_BRAND = os.path.expanduser("~/.config/technical-drawings/brand.json")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("step", nargs="+", help="STEP files (parts and/or assemblies)")
    ap.add_argument("--job", help="job.json with project data and per-part settings")
    ap.add_argument("--brand", help="brand.json (company, dept, logo, primary, accent)")
    ap.add_argument("--lang", choices=["en", "es", "both"], default="en")
    ap.add_argument("-o", "--out", default="drawings", help="output folder")
    ap.add_argument("--list", action="store_true", help="only list the parts found")
    args = ap.parse_args()

    files = auto.load_parts(args.step)
    specs = auto.default_specs(files)
    print("Parts found:")
    for f, parts in files:
        print(f"  {os.path.basename(f)}: " + ", ".join(p.name for p in parts))
    if args.list:
        return

    job = load_json(args.job) if args.job else {}
    brand_path = args.brand or job.get("brand") or (DEFAULT_BRAND if os.path.exists(DEFAULT_BRAND) else None)
    brand = auto.Branding(**load_json(os.path.expanduser(brand_path))) if brand_path else auto.Branding()
    if brand.logo:
        brand.logo = os.path.expanduser(brand.logo)
    for name, conf in job.get("parts", {}).items():
        if name not in specs:
            print(f"  warning: '{name}' in job.json not found in the STEP files")
            continue
        for k, v in conf.items():
            setattr(specs[name], k, v)
        if conf.get("reference") and "color" not in conf:
            specs[name].color = auto.METAL

    os.makedirs(args.out, exist_ok=True)
    langs = ["en", "es"] if args.lang == "both" else [args.lang]
    base = job.get("output_name") or job.get("project", "drawings").replace(" ", "_")
    # Live progress for a viewer: <out>/progress.json (see tdraw/progress.py).
    progress.start(args.out, "draft", job.get("project"), "Automatic draft")
    keys = {f.name for f in auto.JobConfig.__dataclass_fields__.values()} - {"branding", "lang"}
    for lang in langs:
        cfg = auto.JobConfig(lang=lang, branding=brand,
                             **{k: v for k, v in job.items() if k in keys})
        out = os.path.join(args.out, f"{base}_{lang.upper()}.pdf")
        li = langs.index(lang)

        def report(f, m, li=li, lang=lang):
            print(f"  {f:4.0%} {m}")
            progress.update(args.out, f"{lang.upper()}: {m}", (li + 0.9 * f) / len(langs))

        auto.generate(files, specs, cfg, out, progress=report)
        progress.update(args.out, f"{lang.upper()}: rendering previews", (li + 0.95) / len(langs))
        pages = drawing.render_pdf_pages(out, os.path.join(args.out, "preview", lang), dpi=110)
        progress.sheets(args.out, lang, pages, out)
        print(out)
        for p in pages:
            print("   preview:", p)
    progress.update(args.out, "Draft ready: review the sheets", 1.0)


if __name__ == "__main__":
    main()
