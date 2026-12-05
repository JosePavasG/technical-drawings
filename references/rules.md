# Drawing rules (mandatory)

These rules come from real review feedback. Check every sheet against them before you deliver. They take priority over automatic output.

## Sheet and title block
1. **A3 landscape by default, ISO first-angle projection**. When the views do not fit cleanly on A3 at a readable standard scale (all text clear, no crowding), **use a larger sheet (A2, A1, A0) without hesitation**: pass `size="A2"` etc. in `TitleBlockData`; frame, zones and title block adapt. Never cram a drawing onto A3 to save paper. Always with the first-angle symbol in the title block. TOP view goes **below** FRONT, and the view from the left goes **to the right** of FRONT.
2. **Units are millimetres** and must appear on every sheet. State them in the title block: under the title ("ALL DIMENSIONS IN MILLIMETRES (mm)") and in the UNITS cell. No heading line on the sheet itself.
3. **Title block per ISO 7200**, complete. Fields: title (centred), project, drawing/part number, revision, material, mass, drawn/checked/approved by, date of issue, document type, scale, units, size, sheet n/N, projection and general tolerances. Put the **company logo alone, centred** in the logo cell (no company/department captions under it).
4. **Drafting look, not slide look.** No big titles or coloured accent bars on the sheet. The title lives in the title block. Brand colour only in table header rows and the logo.
4a. **Use the space.** Views, dimensions and notes should fill the drawing area: pick the largest standard scale (1:1, 2:1, 1:2, 1:5…) that keeps everything clear, spread views so there is room for dimensions and callouts, and avoid large empty areas while text is crowded elsewhere. Tiny views on a big empty sheet are a defect (the layout check flags a sheet that fills under 40 % of its free area).
5. **Scale:** if a sheet has no scale (renders, exploded views), **leave the field empty**. Never write "NTS", "S/E", "not to scale" or "1:1" for something that is not 1:1.
6. **Revision table** above the title block. On assemblies, put the **parts list** above it.

1a. **One sheet size for the whole set.** Pick the smallest size on which every sheet works, and use it on all of them (assembly, exploded and every part). If one sheet needs to grow, all of them grow. Never mix A3 and A2 in one PDF.
4b. **No dead space.** After choosing the size, raise each sheet's scale until its views fill the drawing area (part sheets may each have their own scale). If a sheet is still half empty: use a larger scale, drop a view that adds nothing, move a section view into the free area, or enlarge the isometric. A sheet that is mostly white is a defect, as much as a crowded one. **Whenever a view is drawn at a scale different from the title block's, write its scale next to its label**, e.g. "SECTION A-A (2:1)".
4c. **Balance every sheet.** Centre the block of views in the free area with similar margins on each side, align views with each other, and keep the views of one sheet (and the same kind of sheet across the set) at similar sizes. Do not pack everything into one corner.

## Views and dimensions
7a. **Views never overlap each other.** Place every view from its real extents (including reference parts, dimensions and its label), never from fixed coordinates, and check that no view, label or dimension of one view lands on another view. A part must never cover, or be drawn on top of, another part or view.
7b. **Only part sheets carry dimensions.** Assembly and exploded sheets never have dimensions: they show views, balloons, labels, the parts list and notes.
7. **Dimensions must be clean, straight and organised.**
   - No duplicate dimensions.
   - No dimension text crossing lines. Text is knocked out on a white background.
   - Diameters use Ø and radii use R.
   - Chamfers use "a × 45°".
   - Use reference dimensions in parentheses, e.g. (0.89).
8. Add a **section view (A-A)** whenever internal features exist, with the cutting line and arrows on the parent view. Hatch at 45°, and use a different angle for each part in assemblies.
9. Diameter leaders may be radial (ISO). Everything else follows rule 13.
10a. **Centrelines** on every axis of revolution (front and section views) and centre marks on circles and holes.
10b. Inner diameters go **across the section** (Ø inside the cavity); thin features below the view. Outer diameter on the front view as Ø, not repeated in the top view.
10c. Never print "generated automatically" notes on a released drawing.
10d. Automatic dimensions are a **draft**. Add the functional ones yourself (depths, slots, chamfers, fits) using the model's real geometry, read from the STEP file.

## Colour isometric
11. Put a **small colour isometric (~80 mm) in the top-right corner** of every sheet, **directly on the sheet**, CAD style: muted colours, soft light, black edges. Never use cards, panels or framed backgrounds, glossy renders or saturated colours. Show the side with the key features. Caption centred under the image ("ISOMETRIC VIEW"), no "not to scale" line.
11a. **The isometric is never smaller than the part in its views.** Size it so the part looks at least as big as in the orthographic views (same scale or larger). Reduce it only when there is no other way to keep the views at a good scale, and never below about half the views' scale.
12. Use **real part colours** (ask, or take them from photos or docs). Parts printed in the same colour get the same colour. Purchased metal parts use metallic grey.

## Balloons and labels (assemblies)
13. **Balloons and name labels use orthogonal leaders only.** A leader is either a single straight horizontal or vertical line, or a vertical segment followed by a horizontal one at 90°. Never use diagonal leaders.
14. **Place balloons and labels beside the part, never on top of it.**
    - Anchor them on the part's silhouette edge facing the label column.
    - The dot sits on the part. The balloon or text sits outside the part's outline.
    - Labels must not touch geometry, dimension lines or extension lines. If text sits close to an arc or a line, move it away.
    - **As close to the part as possible.** Take the nearest position beside the part where the balloon or label collides with nothing. There is no fixed distance: the nearest free spot wins. The layout check flags leaders over 45 mm so you look for a closer place.
    - **Place them well.** Put each balloon at its target's height (straight leader) when you can, keep balloons in one tidy column per side, keep their order the same as the parts' order, and never let two leaders cross each other or cross another part when a cleaner position exists.
15. **Every parts-list item must have a balloon** that actually points to that part, and the numbers must match the list.
16. **Reference and purchased parts** (buttons, nuts, cables, screws) appear for context only:
    - phantom lines (long dash, double dot), not sectioned and not hatched
    - a name label "(REF.)" instead of a numbered balloon
    - a "REF" row in the parts list with no part number
    - in exterior views, draw only the portion that protrudes
    - drawn as a clean outline (no threads or knurls), but **keeping the real shape**: a screw is a head plus a shank, a nut is a hexagon, an extrusion keeps its profile. Never replace a part by a plain cylinder or box that it is not. In the colour isometric and the exploded view use the real geometry
    - long items (cables, hoses) end in a break line; show the full item (e.g. cable + plug) in the isometric and exploded views, routed in a gentle S curve so it reads as long and flexible
17. An **exploded view (despiece)** gets its own sheet. It contains:
    - parts separated along the assembly axis with the **same visual clearance** between every pair (wide parts need a larger axial gap because of the iso tilt)
    - **parts may also move sideways** when a single axis is not enough: side-mounted parts (handles, brackets, stands), parts that mount along another axis (radial screws, nuts, inserts) or a stack that would get too tall for the sheet. Move them out along their own mounting direction (`RenderPart(offset=(dx, dy, dz))`), keep the same visual clearance, and draw a trail line for each direction. Keep each fastener next to the hole it goes into.
    - **parts never overlap or hide each other in the exploded view**: increase the offsets, or turn the camera so the explosion directions spread across the sheet, until every part is seen whole with clear space around it. Fasteners sit clear of the part they go into, in line with their hole
    - a phantom trail line drawn beneath the parts, kept inside the frame
    - balloons and labels per rules 13 to 16
    - an assembly sequence (gasket, fasteners, soldering or wiring, adhesive, and so on)
    - the parts list

## Content and data
18. **Material = the real manufacturing process.** Never trust the CAD material (Fusion often says "Steel"). For 3D-printed parts write e.g. "ASA or ABS – FDM 3D printing". Compute the mass from the real density and note "(solid)" or the infill.
19. **General tolerance** must suit the process, e.g. ±0.2 mm for FDM. Flag fits whose clearance is below the process tolerance (for example, a 0.05 mm clearance in FDM) to the user.
20. **Part numbers come from the ERP** (e.g. Odoo `default_code` and the customer prefix). Propose the next free codes, but **never create ERP products without explicit confirmation**.
21. **Names:**
    - Use descriptive part names in both languages (e.g. Housing Shell / Cuerpo de la carcasa, Back Cap / Tapa trasera).
    - The project's proper name stays the same in both languages.
    - No language mixing within one PDF.
22. **Language:** produce **EN** (quoting abroad) and **ES** (local manufacturing) versions on request. Translate all text, including notes, view labels, title block, tables and sequence. Spanish should be neutral.
23. Add **notes** with what a manufacturer needs:
    - material
    - colour ("match approved sample")
    - units
    - tolerance
    - edge or support finishing
    - **surface finish**: for visible 3D-printed parts ask for a professional finish (no visible layer lines: fine layers + sanding/primer/paint or vapour smoothing) and mask the fit surfaces so the finish does not change them
    - mating or adhesive information
    - which reference parts are excluded

## Process
24. **Visual check is mandatory.** Render every page to PNG, look at each one, and fix overlaps, cramped text, crossings and labels on parts before you deliver.
24a. **No collisions, ever.** This applies to every text on the sheet (dimensions, callouts, labels, balloons, view and section labels, section letters, notes, captions):
    - **text never touches the drawing**: no outline, hidden or phantom line, hatch, centreline, dimension or extension line, leader or render passes through or touches a text
    - **text never touches other text**: no two texts or balloons overlap, including notes against callouts and dimension texts against each other
    - nothing (text or lines) enters the title block, revision table or parts list, and nothing leaves the drawing frame
    - when a text does not fit, move it (other side, other angle, longer leader) or move the view; never shrink it below the standard size or rely on the white knock-out behind dimension text to hide a crossing
    - text never leaves the sheet or the drawing frame (long notes and callouts wrap or move; never run past the border)
    - **keep verifying**: run the layout check and look at the PNGs after every change, not just at the end; a fix in one place often creates a collision elsewhere
    - `DrawingDocument.save()` runs a **layout check** on every sheet and prints `LAYOUT CHECK <pdf>: clean` or the list of problems (text crossing lines, text on text, text on a hatched area or render, intrusions into the title block, text outside the frame, overlapping views, dimensions on assembly or exploded sheets, mixed sheet sizes, half-empty sheets, balloons or labels far from their part). **Deliver only when every PDF reports clean.** The check does not replace the visual review (rule 24): do both.
25. **Never put customer geometry or customer documents in public repositories.**
26. **Fusion:** a hidden component exports as an empty STEP. Export through `scripts/fusion_export.py`, which switches hidden occurrences on only for the export and restores them. Use the assembly STEP for assembly positions.
