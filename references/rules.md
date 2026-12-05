# Drawing rules (mandatory)

These rules come from real review feedback. Check every sheet against them before you deliver. They take priority over automatic output.

## Sheet and title block
1. **A3 landscape, ISO first-angle projection**, with the first-angle symbol in the title block. TOP view goes **below** FRONT, and the view from the left goes **to the right** of FRONT.
2. **Units are millimetres** and must appear on every sheet. State them in the title block: under the title ("ALL DIMENSIONS IN MILLIMETRES (mm)") and in the UNITS cell. No heading line on the sheet itself.
3. **Title block per ISO 7200**, complete. Fields: title (centred), project, drawing/part number, revision, material, mass, drawn/checked/approved by, date of issue, document type, scale, units, size, sheet n/N, projection and general tolerances. Put the **company logo alone, centred** in the logo cell (no company/department captions under it).
4. **Drafting look, not slide look.** No big titles or coloured accent bars on the sheet. The title lives in the title block. Brand colour only in table header rows and the logo.
5. **Scale:** if a sheet has no scale (renders, exploded views), **leave the field empty**. Never write "NTS", "S/E", "not to scale" or "1:1" for something that is not 1:1.
6. **Revision table** above the title block. On assemblies, put the **parts list** above it.

## Views and dimensions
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
12. Use **real part colours** (ask, or take them from photos or docs). Parts printed in the same colour get the same colour. Purchased metal parts use metallic grey.

## Balloons and labels (assemblies)
13. **Balloons and name labels use orthogonal leaders only.** A leader is either a single straight horizontal or vertical line, or a vertical segment followed by a horizontal one at 90°. Never use diagonal leaders.
14. **Place balloons and labels beside the part, never on top of it.**
    - Anchor them on the part's silhouette edge facing the label column.
    - The dot sits on the part. The balloon or text sits outside the part's outline.
    - Labels must not touch geometry, dimension lines or extension lines. If text sits close to an arc or a line, move it away.
15. **Every parts-list item must have a balloon** that actually points to that part, and the numbers must match the list.
16. **Reference and purchased parts** (buttons, nuts, cables, screws) appear for context only:
    - phantom lines (long dash, double dot), not sectioned and not hatched
    - a name label "(REF.)" instead of a numbered balloon
    - a "REF" row in the parts list with no part number
    - in exterior views, draw only the portion that protrudes
    - drawn as a clean outline (no threads or knurls)
    - long items (cables, hoses) end in a break line; show the full item (e.g. cable + plug) in the isometric and exploded views, routed in a gentle S curve so it reads as long and flexible
17. An **exploded view (despiece)** gets its own sheet. It contains:
    - parts separated along the assembly axis with the **same visual clearance** between every pair (wide parts need a larger axial gap because of the iso tilt)
    - a phantom trail line drawn beneath the parts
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
25. **Never put customer geometry or customer documents in public repositories.**
26. **Fusion:** a hidden component exports as an empty STEP. Export through `scripts/fusion_export.py`, which switches hidden occurrences on only for the export and restores them. Use the assembly STEP for assembly positions.
