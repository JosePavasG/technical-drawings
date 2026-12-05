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
The draft plans every sheet itself: one sheet size for the whole set, the largest standard scale that fits, views centred in the free area, the isometric sized to the views, and dimensions, callouts and balloons at the nearest free spot. It prints `ANNOTATIONS NOT PLACED` for anything that found no free place: add those by hand.

For an assembly this produces: assembly sheet, exploded sheet, then one detail sheet per non-reference part. It writes `drawings/<name>_EN.pdf`, `drawings/<name>_ES.pdf` and PNG previews in `drawings/preview/<lang>/`.

**Live progress.** The library keeps a `progress.json` up to date next to every PDF it builds (stage, message, progress, the previews and the review notes), whatever script calls it, and lists the folder in `~/.cache/technical-drawings/runs.json`. A viewer such as Herdr's Drawings panel follows the latest run while you work. Keep the PDFs in one output folder per project (`drawings/`) so the review notes land in the same file. Report your own steps there too, with `$PY $SKILL_DIR/scripts/progress.py <the PDFs' folder> <command>`, written as `progress.py …` below; it never blocks or fails a run. Type the full command each time: zsh doesn't split a command kept in a variable such as `PROG`.

## 4. Review
**Layout check first.** Every time a PDF is saved, the library prints `LAYOUT CHECK <pdf>: clean` or a list of problems: text crossing a line, text overlapping text or a balloon, text on a hatched section or a render, anything inside the title block or parts list, text outside the frame, overlapping views, dimensions on an assembly or exploded sheet, mixed sheet sizes, half-empty sheets, and balloons or labels far from their part. Fix every reported problem (move the text, the leader or the view; never shrink text) and re-run until **every PDF reports clean**. Then do the visual review below: the check catches collisions, not bad layout.

Run `progress.py … stage review` first. **Open every preview PNG** with the Read tool and check it against `references/rules.md`. Record each sheet as you go, so the person watching sees it: `progress.py … review --lang en --page 2 --status issue --note "Balloon 3 sits on the part"` (`ok` when it is clean, `fixed` once a later run corrects it). Pay particular attention to:
- labels or balloons sitting on a part, and diagonal leaders
- balloons and labels far from their part, out of order, or with leaders that cross each other or another part
- text touching lines or other text (rule 24a), and crossed or duplicate dimensions
- exploded views where a single axis crowds the parts: move side-mounted parts and radial fasteners sideways along their own mounting direction (rule 17)
- views overlapping each other, and parts overlapping in the exploded view
- half-empty sheets, or sheets of different sizes in one set (rules 1a, 4b)
- dimensions on an assembly or exploded sheet (rule 7b)
- reference parts replaced by a shape they are not, such as a cylinder for an extrusion (rule 16)
- missing functional dimensions (depths, slots, chamfers, fits)
- the scale field (left empty when no scale applies)
- consistent language

## 5. Refine (usually needed for release)
Copy `templates/project_template.py` into `WORK_DIR` and edit it:
1. Inspect the geometry with cadquery (faces, edges, radii, depths). Never guess dimensions.
   - Place everything with `tdraw.layout` (`plan_part_sheet`, `hdim_free`, `vdim_free`, `callout`, `place_tag`), never with fixed coordinates. See `references/api.md`.
2. Add the functional dimensions, a section A-A if there are internal features, and notes.
3. Run it and review the PNGs again, recording each sheet as in step 4. Repeat until the drawing is clean. The project script writes to `WORK_DIR/drawings/` like the draft.

Keep the project script with the deliverable so it can be re-run when the model changes.

## 6. Deliver
- Deliver only when the layout check reports clean for every PDF and you have looked at every sheet.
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
- **No collisions: text never touches the drawing, and text never touches other text, and nothing leaves the sheet** (layout check must report clean). Verify after every change.
- **One sheet size for the whole set**, and no dead space: raise the scale until each sheet is full.
- **Views never overlap.** Dimensions only on part sheets, never on assembly or exploded sheets.
- Exploded parts never overlap; reference parts keep their real shape (no plain cylinders).
- **Balanced sheets:** views centred in the free area, similar sizes, aligned. A view at another scale states its scale.
- The isometric is never smaller than the part in its views.
- **Use the space:** largest clear standard scale, views spread over the sheet. If A3 is too small, use A2/A1/A0 (`size="A2"`).
- Balloons and labels use **orthogonal or straight leaders**, sit **beside their part, in the nearest spot that collides with nothing**, in tidy columns, and stay clear of geometry and dimensions.
- Reference parts: phantom lines, not sectioned, "(REF.)" label, REF row with no part number.
- Exploded sheet with trail line, assembly sequence and parts list. Parts may move **sideways** along their own mounting direction when one axis is not enough.
- Full translation per language. The project's proper name stays unchanged.
- Never put customer files in public repositories.

## Maintaining this skill
- Every `.md` file in the skill stays under 200 lines. When a file would grow past that, tighten or merge rules instead of adding more.
- New rules come from real review feedback: add them to `references/rules.md` and, if they are checkable, to the layout check.
