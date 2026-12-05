# Library API (`scripts/tdraw`)

Use the library when the automatic draft needs refinement. Copy `templates/project_template.py` next to the STEP files and edit it. All coordinates are in mm.

## Loading
```python
import sys; sys.path.insert(0, "<skill>/scripts")
from tdraw import drawing as sd
from tdraw.stepio import read_step          # names + placements: [Part(name, shape)]
shape = sd.load_step("part.step")           # single shape
lo, hi = sd.exact_bbox(shape)                # tight bbox (numpy arrays)
```
Inspect the geometry before dimensioning. Use `shape.Faces()` and `shape.Edges()` with their `geomType()`, `radius()` and `Center()`, and test points to find real diameters, depths and slots. Never guess them.

## Document, sheet and title block
```python
sd.set_language("en" | "es"); sd.set_theme(primary="#1D2F3E", accent="#FF5A00")
doc = sd.DrawingDocument("out.pdf", title=..., author=...)
data = sd.TitleBlockData(title=..., dwg_no=..., project=..., company=..., dept=...,
        rev="A", date=..., drawn_by=..., checked_by="", approved_by="", scale="3:1",
        sheet="1/4", units="mm", material=..., mass=..., size="A3", tolerance=...,
        doc_type=..., revisions=[("A", "Initial release", date, name)])
s = doc.new_sheet(data, logo="logo.png")
s.header("Part name")                      # no-op: name + units live in the title block
```

## Views (first angle)
- `VIEW_FRONT` = viewer at +Y, Z up. `VIEW_TOP` = viewer at +Z, with +Y at the bottom of the sheet. `VIEW_LEFT` = viewer at +X, with +Y to the right.
- `v = s.add_view(shape, VIEW_FRONT, centre=(x, y), scale=3, label="FRONT VIEW", label_gap=20, hidden=False)`
  - `centre` is the sheet position of the model's 2D origin.
  - `v.pt(x, y)` maps model view coordinates to sheet coordinates. `v.p3((x, y, z))` maps a 3D point.
  - `v.left`, `v.right`, `v.top` and `v.bottom` give the view's sheet extents.
- `sv = s.add_section_view([shapes], VIEW_LEFT, plane_origin, centre, scale, label="SECTION A-A", hatch_angles=(45, -45))`
  - `sv.regions` holds the hatched loops for each shape.
- `s.section_line(p, q, view_dir=(1, 0), letter="A")`: cutting plane with arrows.
- `s.add_reference([shapes], view, clip=lambda x, y: ...)`: phantom reference parts.
- `s.centerline(p, q)`, `s.center_mark(c, half)`

## Dimensions and annotations
- `s.hdim(a, b, y=..., text="Ø35", text_at="auto"|"middle"|"left"|"right", text_dx=0)`
- `s.vdim(a, b, x=..., text="15.5", text_at="auto"|"middle"|"top"|"bottom")`
- `s.diameter_leader(centre, r_sheet, angle_deg, "Ø22 THRU", length=12)`
- `s.radius_leader(centre, r_sheet, angle_deg, "R1.75")`
- `s.leader(tip, knee, "3 × 45°")`: chamfer or note leader with an arrow.
- `s.label(target, knee, "NUT (REF.)")`: part name. The leader is orthogonal and the text sits beside the part.
- `s.balloon(target, centre, "1")`: orthogonal leader. Put the balloon at the target's height so the leader is a straight line.
- `s.note_block(x, y, "NOTES", lines)`, `s.parts_list(rows)` (rows are item, qty, part number, name, material).

## Colour renders
```python
ext = []
uv = sd.render_iso([sd.RenderPart(shape, "#1E9FC6", offset=(0, 0, dz), metallic=False)],
                   "iso.png", view_vector=(1, 1.25, 0.8), anchors=[(x, y, z)], extremes_out=ext)
box = s.iso_panel("iso.png", 305, 186, 100, 96, caption="ISOMETRIC VIEW", underlay=fn)
pt = (box[0] + u * box[2], box[1] + v * box[3])   # anchors/extremes -> sheet
```
- `ext[i]["left"]` and `ext[i]["right"]` are the silhouette extremes of part `i`. Use them as balloon or label targets, so the label column sits beside the part.
- `underlay(box)` draws beneath the image, e.g. the explosion trail line.

## Layout reference (A3)
| Area | Position |
| --- | --- |
| Drawing area | x 20–410, y 10–287 |
| Title block | x 230–410, y 10–70 |
| Revision rows and parts list | Stacked above the title block |
| Isometric | Box (305, 186, 100, 96) |
| Header | Centred on x ≈ 160, y ≈ 276 |
| Notes | Usually at x ≈ 200–236, y ≈ 130–175 |

## Review
`sd.render_pdf_pages(pdf, out_dir, dpi=110)` renders each page to PNG. Open every page and check it against `rules.md`.

**Layout check.** `doc.save()` checks every sheet and prints `LAYOUT CHECK <pdf>: clean` or the problems; they are also in `doc.collisions` (empty list = clean). `sheet.check()` returns the problems of one sheet, so a script can test a placement before saving. Everything drawn through the sheet's primitives is checked (`text`, `line`, `polyline`, views, hatches, `image`/`iso_panel`, `balloon`, `label`); the frame, title block and tables are exempt. `Sheet.MAX_LEADER` (default 45 mm) is the longest allowed balloon or label leader.

**Sideways explosion.** `RenderPart(shape, colour, offset=(dx, dy, dz))` takes any offset, so a project script can explode side-mounted parts or radial fasteners along their own axis while the stack explodes along Z. Draw one trail line per direction with `s.line(..., dash=[7, 1.2, 1.2, 1.2], color=sd.INK_SOFT)` in the `underlay`.
