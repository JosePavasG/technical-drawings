# technical-drawings — Claude skill

A [Claude Code](https://claude.com/claude-code) skill that turns **STEP files** (or a Fusion 360 design) into professional **ISO technical drawings** in PDF, ready to send to a manufacturer or a supplier for a quote.

- A3 landscape, ISO first-angle projection, all dimensions in mm
- dimensioned part sheets with a section view (A-A) when there are internal features
- assembly sheet with parts list and numbered balloons
- exploded view (despiece) with an assembly sequence
- small colour isometric on every sheet
- ISO 7200 title block with your logo
- English and Spanish versions of the same set

## Example

A real drawing set made with this skill: a 3D-printed button housing (two printed parts, plus a purchased push button, nut and audio jack cable shown as reference parts). Click an image to see it full size.

| Assembly | Exploded view |
| --- | --- |
| [![Assembly sheet](docs/examples/button_1_assembly.png)](docs/examples/button_1_assembly.png) | [![Exploded view sheet](docs/examples/button_2_exploded.png)](docs/examples/button_2_exploded.png) |
| **Housing shell** | **Back cap** |
| [![Housing shell sheet](docs/examples/button_3_housing_shell.png)](docs/examples/button_3_housing_shell.png) | [![Back cap sheet](docs/examples/button_4_back_cap.png)](docs/examples/button_4_back_cap.png) |

## Install

```bash
git clone https://github.com/JosePavasG/technical-drawings ~/.claude/skills/technical-drawings
bash ~/.claude/skills/technical-drawings/scripts/setup_env.sh
```

The first command puts the skill where Claude Code looks for skills. The second creates a Python environment in `~/.venvs/technical-drawings` (installing `uv` if needed) with cadquery, reportlab, pyvista, pymupdf, shapely, numpy and pillow. Run it once per machine; it takes a few minutes.

### Optional: your branding

Create `~/.config/technical-drawings/brand.json`. The logo goes alone, centred, in the title block; the colours are used only in table header rows.

```json
{"company": "ACME S.A.S.", "dept": "Engineering", "logo": "~/logos/acme.png",
 "primary": "#1D2F3E", "accent": "#FF5A00"}
```

## How it works

You ask in plain language, for example *"make the technical drawings for ~/parts/enclosure.step, in English and Spanish"*. Claude recognises the request from the skill description and loads `SKILL.md`. You can also call it directly with `/technical-drawings`.

From there Claude follows six steps:

**1. Environment.** If the Python environment does not exist, Claude runs `setup_env.sh`.

**2. Inputs.** Claude asks, in one short message, only for what is missing:
- the geometry: STEP files in mm, plus one assembly STEP for part positions. With Fusion 360 and its local MCP server running, `scripts/fusion_export.py` exports everything, including hidden components (which Fusion would otherwise export empty);
- project data: name, drawn by, date, revision;
- part numbers from your ERP. Claude can propose the next free codes, but never creates ERP records without your confirmation;
- the **real** material, process and colour of each part (CAD materials are usually wrong);
- which parts are purchased or reference items (screws, buttons, cables), so they are drawn in phantom lines and marked "REF";
- the language: EN, ES or both.

**3. Automatic draft.** Claude lists the parts in the STEP, fills in a `job.json` with your data (see `templates/job.example.json`) and runs `scripts/generate.py`. The engine (`scripts/tdraw/`) then:
- projects front, top and side views with hidden-line removal;
- detects axes of revolution and bores, and adds centrelines and diameters;
- cuts a section A-A when the part has internal features;
- adds the overall dimensions;
- renders a shaded isometric of each part (muted colours, black edges, no seam lines on round parts);
- builds the assembly and exploded sheets, spacing the exploded parts so the visual gap between them is the same;
- fills the parts list, the balloons, the notes and the title block, and computes the mass from the material density.

The output is one PDF per language plus a PNG preview of every page. It also keeps a `progress.json` beside the PDFs (stage, progress, previews and review notes) and lists that folder in `~/.cache/technical-drawings/runs.json`, so a viewer can follow the latest run live; [herdr-workbench](https://github.com/JosePavasG/herdr-workbench) has a Drawings panel for it.

**4. Review.** Claude opens every preview image and checks it against `references/rules.md`. That file holds the rules that came out of real drawing reviews, for example:
- balloons and labels sit beside the part, with straight or right-angle leaders, never on top of it;
- no dimension text crosses a line, and no dimension is repeated;
- the scale field stays empty when a sheet has no scale;
- reference parts are drawn as clean outlines, not sectioned;
- the notes ask for a professional surface finish on visible 3D-printed parts and protect the fit surfaces;
- there is no language mixing inside one PDF.

**5. Refinement.** The automatic draft gives only overall dimensions. For a release drawing Claude copies `templates/project_template.py` next to your files, measures the real geometry with cadquery (depths, slots, chamfers, fits; it never guesses) and adds the functional dimensions and notes with the library in `scripts/tdraw/` (see `references/api.md`). It renders again and repeats the review until the sheets are clean. The project script stays with your files, so you can regenerate the drawings when the model changes.

**6. Delivery.** Claude gives you the PDF paths and a summary of the sheets, and lists the open points: missing data, part numbers that are only proposed, and fits whose clearance is tighter than the process can hold (for example 0.05 mm on an FDM print).

### Output for a typical assembly

| Sheet | Content |
| --- | --- |
| Assembly | Front view and section with all parts, balloons, parts list, isometric |
| Exploded view | Parts separated along the assembly axis, trail line, assembly sequence, parts list |
| One per manufactured part | Dimensioned views, section A-A, notes (material, finish, tolerance), isometric |

Reference parts do not get their own sheet.

## Run it without Claude

The automatic draft also works from the command line:

```bash
PY=~/.venvs/technical-drawings/bin/python
S=~/.claude/skills/technical-drawings
$PY $S/examples/make_example_step.py /tmp/demo           # synthetic demo assembly
$PY $S/scripts/generate.py /tmp/demo/demo_assembly.step --list   # part names in the STEP
$PY $S/scripts/generate.py /tmp/demo/demo_assembly.step \
    --job $S/templates/job.example.json --lang both -o /tmp/demo/drawings
```

`--list` prints the part names found in the STEP; use them as keys under `parts` in `job.json`. Any text value (names, material, notes, tolerance) can be a single string or `{"en": "...", "es": "..."}`.

## Contents

| Path | What it is |
| --- | --- |
| `SKILL.md` | Workflow Claude follows |
| `references/rules.md` | Mandatory drawing rules (balloons, leaders, isometric, title block, and more) |
| `references/api.md` | Drawing library API for hand refinement |
| `scripts/generate.py` | STEP to PDF automatic draft (CLI) |
| `scripts/fusion_export.py` | Export STEP files from Fusion 360 through its local MCP server |
| `scripts/setup_env.sh` | One-time Python environment setup |
| `scripts/tdraw/` | Library: projection, sections, dimensions, title block, renders |
| `templates/` | `job.json`, `brand.json` and a project script template |
| `examples/` | Synthetic demo geometry generator |

## License

MIT

## Contributing

Keep every `.md` file under 200 lines, so the skill loads quickly and stays within context. Move detail into `references/` instead of growing `SKILL.md`.
