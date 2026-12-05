---
name: technical-drawings
description: Generate professional ISO technical drawings (PDF, A3, first-angle) from STEP files or a Fusion 360 design. Covers dimensioned part sheets with section views, assembly sheets with parts list and balloons, exploded views with an assembly sequence, colour isometrics, a branded ISO 7200 title block with logo, and EN/ES versions. Use when the user asks for planos, technical drawings, drawing sheets, despiece/exploded views, a parts list/BOM drawing, or a drawing template for 3D-printed or machined parts.
---

# Technical drawings

This skill turns STEP geometry into manufacturing-grade PDF drawings in mm. It works in two passes:
1. **Automatic draft** (`scripts/generate.py`): views, overall dimensions, sections, assembly, exploded view, parts list, isometrics and title block.
2. **Refinement** (a project script based on `templates/project_template.py`): add the functional dimensions and fix the layout by hand.

**Before delivering anything, read `references/rules.md`.** It holds every rule that came out of real reviews, and all of them are mandatory. Read `references/api.md` when you write a project script.

`SKILL_DIR` is this folder; resolve it from this file's path. Python is `~/.venvs/technical-drawings/bin/python`.

**Output location.** The working folder is always the current working directory: the folder where the user opened Claude Code. Write every working file there (`job.json`, the project script, `drawings/`), unless the user names another folder. Do not use temporary or scratchpad folders for drawings. Resolve the folder once at the start (`WORK_DIR=$(pwd)`) and use absolute paths under it, so a later `cd` does not move the output. Never write into `SKILL_DIR`.

## 1. Environment (once per machine)
If `~/.venvs/technical-drawings/bin/python` does not exist, run `bash $SKILL_DIR/scripts/setup_env.sh`. It needs `uv` or Python 3.11+ and installs cadquery, reportlab, pyvista and pymupdf.

## 2. Gather inputs
Ask only for what is missing, in one short message:
- **Geometry.** STEP files in mm, with one assembly STEP for positions.
  - From Fusion 360 with its local MCP running: `python $SKILL_DIR/scripts/fusion_export.py <out_dir>`. This exports the assembly plus one STEP per component, including hidden ones.
- **Brand.** `~/.config/technical-drawings/brand.json` (company, dept, logo, primary, accent). If it does not exist, create it from `templates/brand.example.json` with the user's data.
- **Project data.** Project name, drawn by, date, revision, and part numbers from their ERP.
  - Propose part numbers if needed, but **never create ERP records without confirmation**.
- **Real material, process and colour** for each part. Do not use the CAD material. Also ask which parts are **purchased or reference parts** (phantom lines, REF).
- **Language.** EN, ES or both. Note the descriptive part names in each language.

## 3. Automatic draft
```bash
PY=~/.venvs/technical-drawings/bin/python
$PY $SKILL_DIR/scripts/generate.py model.step --list          # see part names in the STEP
cp $SKILL_DIR/templates/job.example.json $WORK_DIR/job.json   # fill names/codes/materials
$PY $SKILL_DIR/scripts/generate.py model.step --job $WORK_DIR/job.json --lang both -o $WORK_DIR/drawings/
```
For an assembly this produces: assembly sheet, exploded sheet, then one detail sheet per non-reference part. It writes `drawings/<name>_EN.pdf`, `drawings/<name>_ES.pdf` and PNG previews in `drawings/preview/<lang>/`.

**Live progress.** The library keeps a `progress.json` up to date next to every PDF it builds (stage, message, progress, the previews and the review notes), whatever script calls it, and lists the folder in `~/.cache/technical-drawings/runs.json`. A viewer such as Herdr's Drawings panel follows the latest run while you work. Keep the PDFs in one output folder per project (`drawings/`) so the review notes land in the same file. Report your own steps there too, with `$PY $SKILL_DIR/scripts/progress.py <the PDFs' folder> <command>`, written as `progress.py …` below; it never blocks or fails a run. Type the full command each time: zsh doesn't split a command kept in a variable such as `PROG`.

## 4. Review
Run `progress.py … stage review` first. **Open every preview PNG** with the Read tool and check it against `references/rules.md`. Record each sheet as you go, so the person watching sees it: `progress.py … review --lang en --page 2 --status issue --note "Balloon 3 sits on the part"` (`ok` when it is clean, `fixed` once a later run corrects it). Pay particular attention to:
- labels or balloons sitting on a part, and diagonal leaders
- text touching lines, and crossed or duplicate dimensions
- missing functional dimensions (depths, slots, chamfers, fits)
- the scale field (left empty when no scale applies)
- consistent language

## 5. Refine (usually needed for release)
Copy `templates/project_template.py` into `WORK_DIR` and edit it:
1. Inspect the geometry with cadquery (faces, edges, radii, depths). Never guess dimensions.
2. Add the functional dimensions, a section A-A if there are internal features, and notes.
3. Run it and review the PNGs again, recording each sheet as in step 4. Repeat until the drawing is clean. The project script writes to `WORK_DIR/drawings/` like the draft.

Keep the project script with the deliverable so it can be re-run when the model changes.

## 6. Deliver
- Run `progress.py … stage done --message "Drawings ready"`.
- Give the absolute PDF paths (under `WORK_DIR/drawings/`) and summarise the sheets.
- List the open points: fit clearances below the process tolerance, missing data, and proposed (uncreated) part numbers.
- Offer to document the drawing set in the team's knowledge base if one exists.

## Rules summary (full list in references/rules.md)
- mm on every sheet, next to the part name.
- Colour isometric top-right, directly on the sheet (no cards, no "not to scale").
- Empty scale field when no scale applies.
- ISO 7200 title block with logo, centred title and full-width accent.
- First-angle projection plus its symbol.
- Every parts-list item has a balloon pointing to it.
- Balloons and labels use **orthogonal or straight leaders**, sit **beside** the part, and stay clear of geometry and dimensions.
- Reference parts: phantom lines, not sectioned, "(REF.)" label, REF row with no part number.
- Exploded sheet with trail line, assembly sequence and parts list.
- Full translation per language. The project's proper name stays unchanged.
- Never put customer files in public repositories.
