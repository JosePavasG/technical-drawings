"""Engineering drawing toolkit (step2drawing).

Generates professional ISO technical drawings (A3 landscape, first-angle
projection) directly from STEP files:

* Hidden-line-removed orthographic views and section views (OpenCASCADE HLR).
* Vector dimensions, leaders, centre lines, section lines and balloons.
* Shaded colour isometric renders (PyVista / VTK).
* Drawing frame, zone grid, title block with logo, revision table and parts list.

All model and sheet units are millimetres.

Typical use (see ``example_drawing.py``)::

    doc = DrawingDocument("out.pdf")
    sheet = doc.new_sheet(TitleBlockData(title="PART", dwg_no="SNT-XXX-001", ...))
    view = sheet.add_view(shape, VIEW_FRONT, centre=(100, 200), scale=3)
    sheet.hdim(view.pt(-10, 0), view.pt(10, 0), y=view.top + 10, text="20")
    doc.save()
"""

from __future__ import annotations

import io
import math
import os
from dataclasses import dataclass, field
from typing import Iterable, Sequence

import cadquery as cq
import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepLib import BRepLib
from OCP.BRepTools import BRepTools_WireExplorer
from OCP.GCPnts import GCPnts_TangentialDeflection
from OCP.GeomAbs import GeomAbs_Line
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.TopAbs import TopAbs_REVERSED
from OCP.TopoDS import TopoDS
from PIL import Image
from reportlab.lib.colors import Color, HexColor, black, white
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas

Point = tuple[float, float]
Polyline = list[Point]

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LOGO = ""  # no logo unless one is given

# --------------------------------------------------------------------------
# Style (default brand accents; drawing lines stay black per ISO 128)
# --------------------------------------------------------------------------
DEFAULT_PRIMARY = HexColor("#1D2F3E")
DEFAULT_ACCENT = HexColor("#FF5A00")
DEFAULT_CYAN = HexColor("#00A9E0")
INK = black
THEME = {"primary": DEFAULT_PRIMARY, "accent": DEFAULT_ACCENT}

# Built-in strings (title block, tables, captions). Select with set_language().
I18N = {
    "en": {
        "scale": "Scale", "units": "Units", "size": "Size", "sheet": "Sheet",
        "projection": "Projection", "tolerances": "General tolerances",
        "drawn_by": "Drawn by", "checked_by": "Checked by", "approved_by": "Approved by",
        "date": "Date of issue", "doc_type": "Document type", "material": "Material",
        "mass": "Mass", "project": "Project", "dwg_no": "DWG No.", "rev": "Rev",
        "title": "Title", "all_dims": "ALL DIMENSIONS IN MILLIMETRES (mm)",
        "t_rev": "REV", "t_desc": "DESCRIPTION", "t_date": "DATE", "t_by": "BY",
        "t_item": "ITEM", "t_qty": "QTY", "t_pn": "PART NUMBER", "t_name": "PART NAME",
        "t_mat": "MATERIAL", "parts_list": "PARTS LIST",
        "iso": "ISOMETRIC VIEW", "nts": "NOT TO SCALE",
        "front_view": "FRONT VIEW", "top_view": "TOP VIEW", "left_view": "LEFT VIEW",
        "notes": "NOTES",
    },
    "es": {
        "scale": "Escala", "units": "Unidades", "size": "Formato", "sheet": "Hoja",
        "projection": "Proyección", "tolerances": "Tolerancias generales",
        "drawn_by": "Dibujó", "checked_by": "Revisó", "approved_by": "Aprobó",
        "date": "Fecha de emisión", "doc_type": "Tipo de documento", "material": "Material",
        "mass": "Masa", "project": "Proyecto", "dwg_no": "N.º de plano", "rev": "Rev.",
        "title": "Título", "all_dims": "TODAS LAS COTAS EN MILÍMETROS (mm)",
        "t_rev": "REV.", "t_desc": "DESCRIPCIÓN", "t_date": "FECHA", "t_by": "POR",
        "t_item": "ÍTEM", "t_qty": "CANT.", "t_pn": "N.º DE PARTE", "t_name": "NOMBRE",
        "t_mat": "MATERIAL", "parts_list": "LISTA DE PARTES",
        "iso": "VISTA ISOMÉTRICA", "nts": "SIN ESCALA",
        "front_view": "VISTA FRONTAL", "top_view": "VISTA SUPERIOR", "left_view": "VISTA LATERAL IZQUIERDA",
        "notes": "NOTAS",
    },
}
_LANG = ["en"]


def set_language(lang: str):
    """Language of the built-in strings: 'en' or 'es'."""
    if lang not in I18N:
        raise ValueError(f"unsupported language {lang!r}")
    _LANG[0] = lang


def tr(key: str) -> str:
    return I18N[_LANG[0]][key]


def set_theme(primary: str | None = None, accent: str | None = None):
    """Override brand colours (hex) for headers, tables and accents."""
    if primary:
        THEME["primary"] = HexColor(primary)
    if accent:
        THEME["accent"] = HexColor(accent)

INK_SOFT = HexColor("#5F6E78")
GRID_TINT = HexColor("#F2F4F6")

LW_THICK = 0.50   # visible outlines, frame
LW_THIN = 0.25    # dimensions, hatching, centre lines
LW_HIDDEN = 0.30
LW_PHANTOM = 0.30  # reference parts (ISO 128 long-dashed double-dotted)
FONT = "Helvetica"
FONT_BOLD = "Helvetica-Bold"
TXT_DIM = 3.2     # dimension text size (cap height ~2.3 mm)
TXT_LABEL = 3.6
ARROW_L = 2.6
ARROW_W = 0.55    # half width

SHEET_SIZES = {"A0": (1189.0, 841.0), "A1": (841.0, 594.0), "A2": (594.0, 420.0),
               "A3": (420.0, 297.0), "A4": (297.0, 210.0)}

# View definitions: (normal pointing to the viewer, sheet-right direction).
# First-angle layout: TOP goes below FRONT, LEFT goes to the right of FRONT.
VIEW_FRONT = ((0, 1, 0), (-1, 0, 0))    # viewer at +Y, Z up
VIEW_TOP = ((0, 0, 1), (-1, 0, 0))      # viewer at +Z, +Y towards sheet bottom
VIEW_LEFT = ((1, 0, 0), (0, 1, 0))      # viewer at +X, +Y to the right
VIEW_BOTTOM = ((0, 0, -1), (-1, 0, 0))
VIEW_RIGHT = ((-1, 0, 0), (0, -1, 0))
VIEW_REAR = ((0, -1, 0), (1, 0, 0))


# --------------------------------------------------------------------------
# Geometry: STEP loading, HLR projection, sections
# --------------------------------------------------------------------------
def exact_bbox(shape) -> tuple[np.ndarray, np.ndarray]:
    """Tight bounding box from the exact geometry (no tolerance gap), mm."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape.wrapped, box, False, False)
    x0, y0, z0, x1, y1, z1 = box.Get()
    return np.array([x0, y0, z0]), np.array([x1, y1, z1])


def load_step(path: str) -> cq.Shape:
    """Load a STEP file and return a single CadQuery shape (compound if needed)."""
    wp = cq.importers.importStep(path)
    vals = wp.vals()
    return vals[0] if len(vals) == 1 else cq.Compound.makeCompound(vals)


def _edge_points(edge, deflection: float = 0.01) -> list[tuple[float, float, float]]:
    curve = BRepAdaptor_Curve(edge)
    if curve.GetType() == GeomAbs_Line:
        p0 = curve.Value(curve.FirstParameter())
        p1 = curve.Value(curve.LastParameter())
        pts = [p0, p1]
    else:
        disc = GCPnts_TangentialDeflection(curve, 0.05, deflection)
        pts = [disc.Value(i) for i in range(1, disc.NbPoints() + 1)]
    out = [(p.X(), p.Y(), p.Z()) for p in pts]
    if edge.Orientation() == TopAbs_REVERSED:
        out.reverse()
    return out


def _frame(normal, xdir):
    n = np.array(normal, float)
    x = np.array(xdir, float)
    y = np.cross(n, x)
    return n, x, y


def project_point(p3, normal, xdir) -> Point:
    """Project a 3D model point into a view's 2D coordinates."""
    _, x, y = _frame(normal, xdir)
    p = np.array(p3, float)
    return float(p @ x), float(p @ y)


def hlr_project(shape: cq.Shape, normal, xdir, deflection: float = 0.01):
    """Hidden-line removal. Returns (visible, hidden) lists of 2D polylines."""
    algo = HLRBRep_Algo()
    algo.Add(shape.wrapped)
    ax = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*normal), gp_Dir(*xdir))
    algo.Projector(HLRAlgo_Projector(ax))
    algo.Update()
    algo.Hide()
    h = HLRBRep_HLRToShape(algo)

    def collect(compounds):
        lines: list[Polyline] = []
        for comp in compounds:
            if comp is None or comp.IsNull():
                continue
            BRepLib.BuildCurves3d_s(comp)
            for e in cq.Shape.cast(comp).Edges():
                pts = _edge_points(e.wrapped, deflection)
                lines.append([(p[0], p[1]) for p in pts])
        return lines

    visible = collect([h.VCompound(), h.OutLineVCompound()])
    hidden = collect([h.HCompound(), h.OutLineHCompound()])
    return visible, hidden


def cut_half(shape: cq.Shape, origin, normal, size: float = 1000.0) -> cq.Shape:
    """Remove the material on the +normal side of a plane (towards the viewer)."""
    n = np.array(normal, float)
    n /= np.linalg.norm(n)
    centre = np.array(origin, float) + n * size / 2
    box = cq.Solid.makeBox(size, size, size,
                           pnt=cq.Vector(*(centre - size / 2)))
    return shape.cut(box)


def section_faces(cut_shape: cq.Shape, origin, normal, xdir, tol: float = 1e-4):
    """Return the cut faces lying on the section plane as lists of 2D loops."""
    n = np.array(normal, float)
    d0 = float(np.array(origin, float) @ n)
    regions = []
    for face in cut_shape.Faces():
        if face.geomType() != "PLANE":
            continue
        fn = np.array(face.normalAt().toTuple())
        if abs(abs(fn @ n) - 1) > 1e-6:
            continue
        if abs(np.array(face.Center().toTuple()) @ n - d0) > tol:
            continue
        loops = []
        for wire in face.Wires():
            exp = BRepTools_WireExplorer(TopoDS.Wire_s(wire.wrapped))
            loop: list[Point] = []
            while exp.More():
                for p in _edge_points(exp.Current()):
                    q = project_point(p, normal, xdir)
                    if not loop or (abs(loop[-1][0] - q[0]) > 1e-6 or abs(loop[-1][1] - q[1]) > 1e-6):
                        loop.append(q)
                exp.Next()
            loops.append(loop)
        regions.append(loops)
    return regions


# --------------------------------------------------------------------------
# Colour isometric renders
# --------------------------------------------------------------------------
@dataclass
class RenderPart:
    """A mesh to render: STL/STEP path or CadQuery shape, plus colour and offset."""
    source: object
    color: str = "#FF5A00"
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
    metallic: bool = False


ANALYTIC = {"PLANE", "CYLINDER", "CONE", "SPHERE", "TORUS"}


def simplified(shape: cq.Shape) -> cq.Shape:
    """Faces of ``shape`` without free-form surfaces (threads, knurls, logos).

    Used for reference parts so they read as a clean outline.
    """
    faces = [f for f in shape.Faces() if f.geomType() in ANALYTIC]
    if not faces or len(faces) == len(shape.Faces()):
        return shape
    return cq.Compound.makeCompound(faces)


def _densify(line: Polyline, step: float) -> Polyline:
    """Insert points so no segment is longer than ``step`` (model mm)."""
    out = [line[0]]
    for a, b in zip(line, line[1:]):
        n = max(1, int(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1)]
    return out


def projected_outline(shape: cq.Shape, normal, xdir, tol: float = 0.05) -> list[Polyline]:
    """Outer outline (silhouette envelope) of ``shape`` in a view, as closed
    polylines: the union of its projected triangles, slightly simplified."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    _, x, y = _frame(normal, xdir)
    verts, tris = shape.tessellate(0.02, 0.2)
    v = np.array([vv.toTuple() for vv in verts])
    uv = np.c_[v @ x, v @ y]
    polys = []
    for t in tris:
        p = Polygon(uv[list(t)])
        if p.area > 1e-9:
            polys.append(p.buffer(1e-4))
    geom = unary_union(polys).buffer(-1e-4).simplify(tol)
    out: list[Polyline] = []
    for g in getattr(geom, "geoms", [geom]):
        if g.is_empty:
            continue
        out.append(list(g.exterior.coords))
        out += [list(i.coords) for i in g.interiors if Polygon(i).area > 0.5]
    return out


def _to_pv_mesh(source):
    import pyvista as pv
    if isinstance(source, str) and source.lower().endswith(".stl"):
        return pv.read(source)
    shape = load_step(source) if isinstance(source, str) else source
    verts, tris = shape.tessellate(0.01, 0.1)
    v = np.array([vv.toTuple() for vv in verts])
    f = np.hstack([[3, *t] for t in tris])
    return pv.PolyData(v, f)


def _real_edges(shape: cq.Shape, ang_tol: float = 0.02) -> list:
    """Visible-worthy edges: drop seams (closing edge of a cylinder, cone or
    sweep) and smooth edges between tangent faces (e.g. a cylinder split in
    halves). Only real creases are drawn, so round parts look round."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepLib import BRepLib
    from OCP.GeomAbs import GeomAbs_C0
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    BRepLib.EncodeRegularity_s(shape.wrapped, ang_tol)
    emap = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(shape.wrapped, TopAbs_EDGE, TopAbs_FACE, emap)
    out = []
    for i in range(1, emap.Extent() + 1):
        edge = TopoDS.Edge_s(emap.FindKey(i))
        faces = [TopoDS.Face_s(f) for f in emap.FindFromIndex(i)]
        uniq = []
        for f in faces:
            if not any(f.IsSame(u) for u in uniq):
                uniq.append(f)
        if len(uniq) == 1 and BRep_Tool.IsClosed_s(edge, uniq[0]):
            continue                                   # seam
        if len(uniq) == 2 and BRep_Tool.Continuity_s(edge, uniq[0], uniq[1]) != GeomAbs_C0:
            continue                                   # smooth (tangent) edge
        out.append(cq.Edge(edge))
    return out


def _brep_lines(source, offset=(0, 0, 0)):
    """CAD edges of a STEP/shape source as a pyvista line set (None for STL)."""
    import pyvista as pv
    if isinstance(source, str) and source.lower().endswith(".stl"):
        return None
    shape = load_step(source) if isinstance(source, str) else source
    pts, cells = [], []
    for e in _real_edges(shape):
        ep = _edge_points(e.wrapped, 0.01)
        if len(ep) < 2:
            continue
        i0 = len(pts)
        pts += [tuple(np.add(p, offset)) for p in ep]
        cells += [len(ep), *range(i0, i0 + len(ep))]
    if not pts:
        return None
    return pv.PolyData(np.array(pts, float), lines=np.array(cells))


def _muted(hex_color: str, amount: float) -> str:
    """Blend a colour towards light grey by ``amount`` (0 = unchanged)."""
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    grey = (r + g + b) / 3
    mix = [(1 - amount) * v + amount * (0.5 * grey + 0.5 * 235) for v in (r, g, b)]
    return "#" + "".join(f"{int(round(min(255, v))):02X}" for v in mix)


def render_iso(parts: Sequence[RenderPart], out_png: str,
               view_vector=(1.0, -1.0, 0.85), view_up=(0, 0, 1),
               window=(1600, 1400), zoom: float = 1.0,
               anchors: Iterable[tuple[float, float, float]] = (),
               extremes_out: list | None = None, mute: float = 0.25,
               edge_width: float = 5.0) -> list[Point]:
    """Render a CAD-style shaded isometric (black edges) PNG, transparent background.

    ``mute`` (0..1) desaturates and lightens non-metallic colours so the render
    reads as a drawing, not a marketing image.

    ``anchors`` are 3D points whose pixel coordinates (normalised 0..1, origin
    bottom-left, relative to the cropped PNG) are returned, e.g. for balloons.
    If ``extremes_out`` is a list, it receives one dict per part with the
    normalised screen positions of its left-most and right-most silhouette
    points ({"left": (u, v), "right": (u, v)}), for automatic balloon leaders.
    """
    import pyvista as pv
    import vtk

    pv.OFF_SCREEN = True
    # draw lines slightly in front of coincident surfaces (no z-fighting)
    vtk.vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()
    vtk.vtkMapper.SetResolveCoincidentTopologyPolygonOffsetParameters(2.0, 6.0)
    pl = pv.Plotter(off_screen=True, window_size=list(window), lighting="light_kit")
    pl.set_background("white")
    meshes = []
    sil = dict(color="black", line_width=edge_width * 1.4)
    for part in parts:
        mesh = _to_pv_mesh(part.source).translate(part.offset, inplace=False)
        mesh = mesh.compute_normals(feature_angle=35, split_vertices=True,
                                    auto_orient_normals=True)
        meshes.append(mesh)
        col = _muted(part.color, 0.0 if part.metallic else mute)
        # CAD-style "shaded with edges": soft light, low gloss, black outlines
        pl.add_mesh(mesh, color=col, smooth_shading=True, specular=0.15 if part.metallic else 0.05,
                    specular_power=20, ambient=0.45, diffuse=0.60)
        # true silhouette for a parallel (isometric) view: computed along the
        # view direction, not from a camera point (that one lands inside the part)
        sf = vtk.vtkPolyDataSilhouette()
        sf.SetInputData(_to_pv_mesh(part.source).translate(part.offset, inplace=False)
                        .clean(tolerance=1e-4))   # welded: seams are not borders
        sf.SetEnableFeatureAngle(0)               # creases come from the CAD edges
        sf.SetDirectionToSpecifiedVector()
        sf.SetVector(*view_vector)
        sf.BorderEdgesOff()
        sf.Update()
        sil_mesh = pv.wrap(sf.GetOutput())
        if sil_mesh.n_points:
            pl.add_mesh(sil_mesh, color="black", line_width=sil["line_width"])
        lines = _brep_lines(part.source, part.offset)
        if lines is not None:
            pl.add_mesh(lines, color="black", line_width=edge_width)
    pl.enable_parallel_projection()
    pl.view_vector(view_vector, viewup=view_up)
    pl.reset_camera()
    pl.camera.zoom(zoom)
    pl.enable_anti_aliasing("ssaa")
    img = pl.screenshot(None, transparent_background=True, return_img=True)

    disp = []
    coord = vtk.vtkCoordinate()
    coord.SetCoordinateSystemToWorld()
    for a in anchors:
        coord.SetValue(*a)
        dx, dy = coord.GetComputedDoubleDisplayValue(pl.renderer)
        disp.append((dx, dy))
    h_px, w_px = img.shape[0], img.shape[1]
    part_disp = []
    if extremes_out is not None:
        cam = pl.renderer.GetActiveCamera()
        m = cam.GetCompositeProjectionTransformMatrix(w_px / h_px, -1, 1)
        M = np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)])
        for mesh in meshes:
            P = np.c_[np.asarray(mesh.points), np.ones(mesh.n_points)] @ M.T
            ndc = P[:, :2] / P[:, 3:4]
            dx = (ndc[:, 0] + 1) / 2 * w_px
            dy = (ndc[:, 1] + 1) / 2 * h_px
            il, ir = int(np.argmin(dx)), int(np.argmax(dx))
            # nudge 1.5 % inwards so the dot lands on the part, not its edge
            span = dx[ir] - dx[il]
            part_disp.append(((dx[il] + 0.015 * span, dy[il]), (dx[ir] - 0.015 * span, dy[ir])))
    pl.close()

    im = Image.fromarray(img)
    bbox = im.getchannel("A").getbbox()
    pad = 20
    l, t, r, b = bbox
    l, t, r, b = max(l - pad, 0), max(t - pad, 0), min(r + pad, im.width), min(b + pad, im.height)
    im.crop((l, t, r, b)).save(out_png)
    w, h = r - l, b - t
    def to_norm(dx, dy):
        px, py_top = dx - l, (h_px - dy) - t
        return px / w, 1 - py_top / h

    if extremes_out is not None:
        for left, right in part_disp:
            extremes_out.append({"left": to_norm(*left), "right": to_norm(*right)})
    return [to_norm(dx, dy) for dx, dy in disp]


# --------------------------------------------------------------------------
# Title block data
# --------------------------------------------------------------------------
@dataclass
class TitleBlockData:
    title: str
    dwg_no: str
    project: str = ""
    company: str = "COMPANY S.A.S."
    rev: str = "A"
    date: str = ""
    drawn_by: str = ""
    checked_by: str = ""
    dept: str = "Engineering"
    scale: str = "1:1"
    sheet: str = "1/1"
    units: str = "mm"
    material: str = ""
    mass: str = ""
    size: str = "A3"
    tolerance: str = "ISO 2768-m"
    approved_by: str = ""
    doc_type: str = "Detail drawing"
    revisions: list[tuple[str, str, str, str]] = field(default_factory=list)


# --------------------------------------------------------------------------
# Views
# --------------------------------------------------------------------------
@dataclass
class View:
    sheet: "Sheet"
    normal: tuple
    xdir: tuple
    centre: Point          # sheet position of model 2D origin
    scale: float
    bbox: tuple = (0, 0, 0, 0)   # model 2D bbox (xmin, ymin, xmax, ymax)
    regions: list = field(default_factory=list)
    visible: list = field(default_factory=list)  # visible polylines (model-view coords)
    hidden_len: float = 0.0

    def pt(self, x: float, y: float) -> Point:
        """Model-view 2D coordinates -> sheet mm."""
        return self.centre[0] + x * self.scale, self.centre[1] + y * self.scale

    def p3(self, p3) -> Point:
        """3D model point -> sheet mm."""
        return self.pt(*project_point(p3, self.normal, self.xdir))

    @property
    def left(self):
        return self.pt(self.bbox[0], 0)[0]

    @property
    def right(self):
        return self.pt(self.bbox[2], 0)[0]

    @property
    def bottom(self):
        return self.pt(0, self.bbox[1])[1]

    @property
    def top(self):
        return self.pt(0, self.bbox[3])[1]


# --------------------------------------------------------------------------
# Sheet
# --------------------------------------------------------------------------
class Sheet:
    """One drawing sheet: frame + title block + drawing primitives (mm units)."""

    MARGIN_L, MARGIN_O = 20.0, 10.0
    TB_W, TB_H = 180.0, 60.0

    def __init__(self, c: rl_canvas.Canvas, data: TitleBlockData, logo: str = DEFAULT_LOGO):
        self.c = c
        self.data = data
        self.logo = logo
        self.W, self.H = SHEET_SIZES[data.size]
        c.setPageSize((self.W * mm, self.H * mm))
        c.scale(mm, mm)
        c.setLineCap(0)
        c.setLineJoin(1)
        self.x0, self.y0 = self.MARGIN_L, self.MARGIN_O
        self.x1, self.y1 = self.W - self.MARGIN_O, self.H - self.MARGIN_O
        self.tb_x = self.x1 - self.TB_W
        self.tb_y = self.y0
        self.stack_top = self.tb_y + self.TB_H  # top of title-block stack
        # Collision bookkeeping (see check()): everything drawn on the sheet is
        # recorded, except the frame and the tables, which own their text.
        self._texts: list[tuple[float, float, float, float, str]] = []
        self._segs: list[tuple[Point, Point]] = []
        self._areas: list[list[list[Point]]] = []
        self._images: list[tuple[float, float, float, float]] = []
        self._views: list[tuple[float, float, float, float]] = []
        self._dims = 0
        self.no_dims = False   # True on assembly / exploded sheets (rule 7b)
        self._mute = 1
        self._frame()
        self._title_block()
        if data.revisions:
            self._revision_table()
        self._mute = 0

    # ---------------- primitives ----------------
    def line(self, p, q, lw=LW_THIN, dash=None, color=INK):
        c = self.c
        c.setStrokeColor(color)
        c.setLineWidth(lw)
        c.setDash(dash or [])
        c.line(p[0], p[1], q[0], q[1])
        c.setDash([])
        if not self._mute:
            self._segs.append(((p[0], p[1]), (q[0], q[1])))

    def polyline(self, pts, lw=LW_THICK, dash=None, color=INK, close=False):
        if len(pts) < 2:
            return
        c = self.c
        c.setStrokeColor(color)
        c.setLineWidth(lw)
        c.setDash(dash or [])
        path = c.beginPath()
        path.moveTo(*pts[0])
        for p in pts[1:]:
            path.lineTo(*p)
        if close:
            path.close()
        c.drawPath(path, stroke=1, fill=0)
        c.setDash([])
        if not self._mute:
            ring = list(pts) + ([pts[0]] if close else [])
            self._segs.extend(((a[0], a[1]), (b[0], b[1])) for a, b in zip(ring, ring[1:]))

    def text(self, x, y, s, size=TXT_DIM, font=FONT, anchor="middle", angle=0.0, color=INK):
        c = self.c
        c.saveState()
        c.translate(x, y)
        c.rotate(angle)
        c.setFillColor(color)
        c.setFont(font, size)
        if anchor == "middle":
            c.drawCentredString(0, 0, s)
        elif anchor == "end":
            c.drawRightString(0, 0, s)
        else:
            c.drawString(0, 0, s)
        c.restoreState()
        if not self._mute and s.strip():
            # Text box: cap height above the baseline, a little room below it.
            w = c.stringWidth(s, font, size)
            x0 = {"middle": -w / 2, "end": -w}.get(anchor, 0.0)
            a = math.radians(angle)
            ca, sa = math.cos(a), math.sin(a)
            pts = [(x + u * ca - v * sa, y + u * sa + v * ca)
                   for u, v in ((x0, -0.12 * size), (x0 + w, -0.12 * size),
                                (x0 + w, 0.72 * size), (x0, 0.72 * size))]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            self._texts.append((min(xs), min(ys), max(xs), max(ys), s))

    def text_width(self, s, size=TXT_DIM, font=FONT):
        return self.c.stringWidth(s, font, size)

    def arrow(self, tip: Point, direction: Point, length=ARROW_L, width=ARROW_W):
        """Filled arrowhead with its tip at ``tip`` pointing along ``direction``."""
        dx, dy = direction
        n = math.hypot(dx, dy)
        dx, dy = dx / n, dy / n
        bx, by = tip[0] - dx * length, tip[1] - dy * length
        c = self.c
        c.setFillColor(INK)
        c.setStrokeColor(INK)
        c.setLineWidth(0.1)
        p = c.beginPath()
        p.moveTo(*tip)
        p.lineTo(bx - dy * width, by + dx * width)
        p.lineTo(bx + dy * width, by - dx * width)
        p.close()
        c.drawPath(p, stroke=1, fill=1)

    def dot(self, p, r=0.6):
        self.c.setFillColor(INK)
        self.c.circle(p[0], p[1], r, stroke=0, fill=1)

    # ---------------- views ----------------
    def add_view(self, shape: cq.Shape, view_def, centre: Point, scale: float,
                 hidden: bool = False, label: str | None = None,
                 label_gap: float = 9.0) -> View:
        normal, xdir = view_def
        vis, hid = hlr_project(shape, normal, xdir)
        view = View(self, normal, xdir, centre, scale)
        view.visible = vis
        view.hidden_len = sum(math.dist(a, b) for l in hid for a, b in zip(l, l[1:]))
        xs = [p[0] for l in vis for p in l]
        ys = [p[1] for l in vis for p in l]
        view.bbox = (min(xs), min(ys), max(xs), max(ys))
        if hidden:
            for l in hid:
                self.polyline([view.pt(*p) for p in l], lw=LW_HIDDEN, dash=[2.0, 1.0])
        for l in vis:
            self.polyline([view.pt(*p) for p in l], lw=LW_THICK)
        self._views.append((view.left, view.bottom, view.right, view.top))
        if label:
            self.view_label(view, label, gap=label_gap)
        return view

    def add_section_view(self, shapes: Sequence[cq.Shape], view_def, plane_origin,
                         centre: Point, scale: float, label: str | None = None,
                         hatch_angles: Sequence[float] = (45, -45, 30, 60),
                         hatch_spacing: float = 2.0, label_gap: float = 9.0) -> View:
        """Section view: shapes are cut by the plane through ``plane_origin``
        perpendicular to the view normal; the half towards the viewer is removed."""
        normal, xdir = view_def
        cuts = [cut_half(s, plane_origin, normal) for s in shapes]
        view = View(self, normal, xdir, centre, scale)
        view.regions = []          # (shape index, loops in sheet mm) of every cut face
        all_vis = []
        for i, cs in enumerate(cuts):
            for region in section_faces(cs, plane_origin, normal, xdir):
                loops = [[view.pt(*p) for p in loop] for loop in region]
                view.regions.append((i, loops))
                self.hatch(loops, angle=hatch_angles[i % len(hatch_angles)],
                           spacing=hatch_spacing)
        comp = cq.Compound.makeCompound(cuts) if len(cuts) > 1 else cuts[0]
        vis, _ = hlr_project(comp, normal, xdir)
        all_vis.extend(vis)
        for l in vis:
            self.polyline([view.pt(*p) for p in l], lw=LW_THICK)
        xs = [p[0] for l in all_vis for p in l]
        ys = [p[1] for l in all_vis for p in l]
        view.bbox = (min(xs), min(ys), max(xs), max(ys))
        if label:
            self.view_label(view, label, gap=label_gap)
        self._views.append((view.left, view.bottom, view.right, view.top))
        return view

    def add_reference(self, shapes: Sequence[cq.Shape], view: View, clip=None,
                      color=INK_SOFT, simplify: bool = True, outline: bool = True):
        """Draw reference (non-drawn, e.g. purchased) parts in phantom lines.

        Visible HLR edges of ``shapes`` in the given view's projection, uncut and
        unhatched. ``clip(x, y) -> bool`` (model-view coords) keeps only the
        points for which it returns True, e.g. the part outside a housing.
        """
        if outline:    # clean envelope of each part: reads as a reference, no clutter
            vis = [l for s in shapes for l in projected_outline(s, view.normal, view.xdir)]
        else:
            if simplify:   # drop threads/knurls (free-form faces)
                shapes = [simplified(s) for s in shapes]
            comp = cq.Compound.makeCompound(list(shapes)) if len(shapes) > 1 else shapes[0]
            vis, _ = hlr_project(comp, view.normal, view.xdir)
        for line in vis:
            if clip is not None:   # densify so clipping cuts long straight segments too
                line = _densify(line, 0.3)
            runs, cur = [], []
            for p in line:
                if clip is None or clip(*p):
                    cur.append(p)
                elif cur:
                    runs.append(cur)
                    cur = []
            if cur:
                runs.append(cur)
            for r in runs:
                self.polyline([view.pt(*p) for p in r], lw=LW_PHANTOM,
                              dash=[6, 1, 1, 1, 1, 1], color=color)

    def hatch(self, loops: Sequence[Sequence[Point]], angle=45.0, spacing=2.0):
        if not self._mute:
            self._areas.append([list(l) for l in loops if len(l) > 2])
        c = self.c
        c.saveState()
        p = c.beginPath()
        for loop in loops:
            p.moveTo(*loop[0])
            for q in loop[1:]:
                p.lineTo(*q)
            p.close()
        c.clipPath(p, stroke=0, fill=0, fillMode=1)  # even-odd
        xs = [q[0] for l in loops for q in l]
        ys = [q[1] for l in loops for q in l]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        r = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
        a = math.radians(angle)
        d = (math.cos(a), math.sin(a))
        nrm = (-d[1], d[0])
        c.setStrokeColor(INK)
        c.setLineWidth(0.18)
        k = -r
        while k <= r:
            ox, oy = cx + nrm[0] * k, cy + nrm[1] * k
            c.line(ox - d[0] * r, oy - d[1] * r, ox + d[0] * r, oy + d[1] * r)
            k += spacing
        c.restoreState()

    def view_label(self, view: View, s: str, gap: float = 9.0, sub: str | None = None):
        x = (view.left + view.right) / 2
        y = view.bottom - gap
        self.text(x, y, s, size=TXT_LABEL, font=FONT_BOLD)
        if sub:
            self.text(x, y - 4.2, sub, size=2.6, color=INK_SOFT)

    # ---------------- annotation ----------------
    def centerline(self, p, q, overshoot=2.5):
        dx, dy = q[0] - p[0], q[1] - p[1]
        n = math.hypot(dx, dy)
        ux, uy = dx / n, dy / n
        a = (p[0] - ux * overshoot, p[1] - uy * overshoot)
        b = (q[0] + ux * overshoot, q[1] + uy * overshoot)
        self.line(a, b, lw=LW_THIN, dash=[7, 1.2, 1.2, 1.2])

    def center_mark(self, c, half):
        self.centerline((c[0] - half, c[1]), (c[0] + half, c[1]), overshoot=0)
        self.centerline((c[0], c[1] - half), (c[0], c[1] + half), overshoot=0)

    def _dim_text(self, x, y, s, angle=0.0):
        # white knock-out behind text keeps it readable over hatch/lines
        w = self.text_width(s)
        c = self.c
        c.saveState()
        c.translate(x, y)
        c.rotate(angle)
        c.setFillColor(white)
        c.rect(-w / 2 - 0.5, -0.6, w + 1.0, TXT_DIM * 0.9, stroke=0, fill=1)
        c.restoreState()
        self.text(x, y, s, size=TXT_DIM, angle=angle)

    def hdim(self, a: Point, b: Point, y: float, text: str, text_at: str = "auto",
             gap: float = 1.0, over: float = 1.8, text_dx: float = 0.0):
        """Horizontal dimension between feature points a and b; dim line at sheet y."""
        self._dims += 1
        if a[0] > b[0]:
            a, b = b, a
        for p in (a, b):
            sgn = 1 if y > p[1] else -1
            if abs(y - p[1]) > gap:
                self.line((p[0], p[1] + sgn * gap), (p[0], y + sgn * over))
        span = b[0] - a[0]
        w = self.text_width(text)
        inside = span > 2 * ARROW_L + 1.5
        if inside:
            self.line((a[0], y), (b[0], y))
            self.arrow((a[0], y), (-1, 0))
            self.arrow((b[0], y), (1, 0))
        else:
            self.line((a[0] - ARROW_L - 4, y), (b[0] + ARROW_L + 4, y))
            self.arrow((a[0], y), (1, 0))
            self.arrow((b[0], y), (-1, 0))
        if text_at == "auto":
            text_at = "middle" if (inside and span > w + 2) else "right"
        if text_at == "middle":
            tx = (a[0] + b[0]) / 2
        elif text_at == "right":
            tx = b[0] + ARROW_L + 2 + w / 2
            self.line((b[0], y), (tx + w / 2 + 0.5, y))
        else:
            tx = a[0] - ARROW_L - 2 - w / 2
            self.line((tx - w / 2 - 0.5, y), (a[0], y))
        self._dim_text(tx + text_dx, y + 0.9, text)

    def vdim(self, a: Point, b: Point, x: float, text: str, text_at: str = "auto",
             gap: float = 1.0, over: float = 1.8, text_dy: float = 0.0):
        """Vertical dimension between a and b; dim line at sheet x (text reads from right)."""
        self._dims += 1
        if a[1] > b[1]:
            a, b = b, a
        for p in (a, b):
            sgn = 1 if x > p[0] else -1
            if abs(x - p[0]) > gap:
                self.line((p[0] + sgn * gap, p[1]), (x + sgn * over, p[1]))
        span = b[1] - a[1]
        w = self.text_width(text)
        inside = span > 2 * ARROW_L + 1.5
        if inside:
            self.line((x, a[1]), (x, b[1]))
            self.arrow((x, a[1]), (0, -1))
            self.arrow((x, b[1]), (0, 1))
        else:
            self.line((x, a[1] - ARROW_L - 4), (x, b[1] + ARROW_L + 4))
            self.arrow((x, a[1]), (0, 1))
            self.arrow((x, b[1]), (0, -1))
        if text_at == "auto":
            text_at = "middle" if (inside and span > w + 2) else "top"
        if text_at == "middle":
            ty = (a[1] + b[1]) / 2
        elif text_at == "top":
            ty = b[1] + ARROW_L + 2 + w / 2
            self.line((x, b[1]), (x, ty + w / 2 + 0.5))
        else:
            ty = a[1] - ARROW_L - 2 - w / 2
            self.line((x, ty - w / 2 - 0.5), (x, a[1]))
        self._dim_text(x - 0.9, ty + text_dy, text, angle=90)

    def leader(self, tip: Point, knee: Point, text: str, shoulder: float = 3.0,
               arrow: bool = True, size: float = TXT_DIM):
        """Leader with arrow at ``tip``, line to ``knee`` and horizontal shoulder + text."""
        right = knee[0] >= tip[0]
        self.line(tip, knee)
        if arrow:
            self.arrow(tip, (tip[0] - knee[0], tip[1] - knee[1]))
        else:
            self.dot(tip)
        w = self.c.stringWidth(text, FONT, size)
        end_x = knee[0] + (shoulder + w + 1) * (1 if right else -1)
        self.line(knee, (end_x, knee[1]))
        tx = knee[0] + (shoulder + w / 2 + 0.5) * (1 if right else -1)
        self.text(tx, knee[1] + 0.9, text, size=size)

    def label(self, target: Point, knee: Point, text: str, size: float = TXT_DIM,
              shoulder: float = 3.5):
        """Name label for a part: dot on the part, orthogonal leader (vertical then
        horizontal) and the text on the horizontal shoulder."""
        right = knee[0] >= target[0]
        w = self.c.stringWidth(text, FONT, size)
        sgn = 1 if right else -1
        end_x = knee[0] + sgn * (shoulder + w + 1)
        pts = [target]
        if abs(knee[1] - target[1]) > 0.3:
            pts.append((target[0], knee[1]))
        pts.append((end_x, knee[1]))
        self.polyline(pts, lw=LW_THIN)
        self.dot(target, 0.75)
        tx = knee[0] + sgn * (shoulder + w / 2 + 0.5)
        self.text(tx, knee[1] + 0.9, text, size=size)
        if not self._mute:
            self._leader(f"label '{text}'", target, (knee[0] + sgn * shoulder, knee[1]))

    def _leader(self, what: str, target: Point, end: Point):
        """Remember an orthogonal leader's length for check() (rule 14)."""
        if not hasattr(self, "_leaders"):
            self._leaders = []
        self._leaders.append((what, abs(end[0] - target[0]) + abs(end[1] - target[1])))

    def diameter_leader(self, centre: Point, r: float, angle_deg: float, text: str,
                        length: float = 10.0, shoulder: float = 2.0):
        """Diameter callout on a circle: arrow on the circle, leader radial outwards."""
        a = math.radians(angle_deg)
        tip = (centre[0] + r * math.cos(a), centre[1] + r * math.sin(a))
        knee = (centre[0] + (r + length) * math.cos(a), centre[1] + (r + length) * math.sin(a))
        self.leader(tip, knee, text, shoulder=shoulder)

    def radius_leader(self, centre: Point, r: float, angle_deg: float, text: str,
                      length: float = 8.0):
        a = math.radians(angle_deg)
        tip = (centre[0] + r * math.cos(a), centre[1] + r * math.sin(a))
        knee = (centre[0] + (r + length) * math.cos(a), centre[1] + (r + length) * math.sin(a))
        self.leader(tip, knee, text)

    def section_line(self, p: Point, q: Point, view_dir: Point, letter: str = "A",
                     ext: float = 6.0):
        """Cutting-plane line from p to q; arrows point along ``view_dir``."""
        dx, dy = q[0] - p[0], q[1] - p[1]
        n = math.hypot(dx, dy)
        ux, uy = dx / n, dy / n
        a = (p[0] - ux * ext, p[1] - uy * ext)
        b = (q[0] + ux * ext, q[1] + uy * ext)
        self.line(a, b, lw=LW_THIN, dash=[7, 1.2, 1.2, 1.2])
        for end, sgn in ((a, 1), (b, -1)):
            stub = (end[0] + ux * 5 * sgn, end[1] + uy * 5 * sgn)
            self.line(end, stub, lw=0.7)
            vx, vy = view_dir
            vn = math.hypot(vx, vy)
            vx, vy = vx / vn, vy / vn
            tip = (end[0] + vx * 7, end[1] + vy * 7)
            self.line(end, tip, lw=LW_THIN)
            self.arrow(tip, (vx, vy), length=3.2, width=0.75)
            lx = end[0] + vx * 7 + vx * 3 - ux * 3 * sgn
            ly = end[1] + vy * 7 + vy * 3 - uy * 3 * sgn - 1.8
            self.text(lx, ly, letter, size=5, font=FONT_BOLD)

    def balloon(self, target: Point, centre: Point, number: str, r: float = 4.5):
        """Item balloon with an orthogonal leader ending in a dot on the part.

        The leader runs vertically from the target to the balloon's height and
        then horizontally into the side of the balloon (a single straight line
        when both are aligned).
        """
        side = 1 if centre[0] < target[0] else -1      # balloon left of target -> enter right side
        entry = (centre[0] + side * r, centre[1])
        if abs(target[1] - centre[1]) < 0.3:
            self.line(entry, target, lw=LW_THIN)
        elif abs(target[0] - centre[0]) < 0.3:
            vy = 1 if target[1] > centre[1] else -1
            self.line((centre[0], centre[1] + vy * r), target, lw=LW_THIN)
        else:
            elbow = (target[0], centre[1])
            self.polyline([target, elbow, entry], lw=LW_THIN)
        self.dot(target, 0.75)
        c = self.c
        c.setStrokeColor(INK)
        c.setLineWidth(0.35)
        c.setFillColor(white)
        c.circle(centre[0], centre[1], r, stroke=1, fill=1)
        self._mute += 1
        self.text(centre[0], centre[1] - 1.75, number, size=5, font=FONT_BOLD)
        self._mute -= 1
        if not self._mute:   # the balloon itself must stay clear like any text
            self._texts.append((centre[0] - r, centre[1] - r, centre[0] + r, centre[1] + r,
                                f"balloon {number}"))
            self._leader(f"balloon {number}", target, entry)

    def note_block(self, x: float, y: float, title: str, lines: Sequence[str], size=2.9):
        self.text(x, y, title, size=3.4, font=FONT_BOLD, anchor="start")
        for i, s in enumerate(lines):
            self.text(x, y - 5.0 - i * 4.4, s, size=size, anchor="start")

    def header(self, part: str, units_note: str | None = None,
               centre_x: float | None = None):
        """No-op kept for compatibility. Drafting style: part name and the
        "ALL DIMENSIONS IN MILLIMETRES (mm)" statement live in the title block
        only (a heading on the sheet reads as a slide, not a drawing)."""
        return None

    def image(self, path: str, x: float, y: float, w: float | None = None,
              h: float | None = None, frame_label: str | None = None, pad=3.0):
        """Place a PNG inside the box (x, y, w, h), keeping aspect ratio, centred."""
        im = Image.open(path)
        ar = im.width / im.height
        bw, bh = w, h
        if w / h > ar:
            iw, ih = h * ar, h
        else:
            iw, ih = w, w / ar
        ix, iy = x + (w - iw) / 2, y + (h - ih) / 2
        self.c.drawImage(ImageReader(im), ix, iy, iw, ih, mask="auto")
        self._images.append((ix, iy, iw, ih, path))
        return ix, iy, iw, ih

    @staticmethod
    def fit_box(png: str, x: float, y: float, w: float, h: float):
        """Box (ix, iy, iw, ih) a PNG would occupy inside (x, y, w, h)."""
        im = Image.open(png)
        ar = im.width / im.height
        iw, ih = (h * ar, h) if w / h > ar else (w, w / ar)
        return x + (w - iw) / 2, y + (h - ih) / 2, iw, ih

    def iso_panel(self, png: str, x: float, y: float, w: float, h: float,
                  caption: str | None = None, sub: str | None = None, underlay=None):
        """Colour render placed directly on the sheet inside the box (x, y, w, h).

        The caption is written centred under the image like any view label
        (``caption=""`` hides it). ``underlay(box)`` draws beneath the image,
        e.g. explosion trail lines that only show between parts.
        """
        caption = tr("iso") if caption is None else caption
        sub = sub or ""          # rule: never print "not to scale"; omit the scale instead
        lab = 8.5 if caption else 0
        box = self.fit_box(png, x, y + lab, w, h - lab)
        if underlay:
            underlay(box)
        self.c.drawImage(ImageReader(Image.open(png)), *box, mask="auto")
        self._images.append(tuple(box) + (png,))
        if caption:
            cx = box[0] + box[2] / 2
            self.text(cx, box[1] - 4.0, caption, size=TXT_LABEL, font=FONT_BOLD)
            if sub:
                self.text(cx, box[1] - 7.8, f"({sub})", size=2.5, color=INK_SOFT)
        return box

    # ---------------- frame & title block ----------------
    def _frame(self):
        c = self.c
        W, H = self.W, self.H
        c.setStrokeColor(INK)
        c.setLineWidth(0.7)
        c.rect(self.x0, self.y0, self.x1 - self.x0, self.y1 - self.y0)
        # zone grid
        nx, ny = {"A0": (16, 12), "A1": (12, 8), "A2": (8, 6), "A3": (8, 6)}.get(self.data.size, (6, 4))
        zw = (self.x1 - self.x0) / nx
        zh = (self.y1 - self.y0) / ny
        c.setLineWidth(0.25)
        for i in range(nx + 1):
            x = self.x0 + i * zw
            c.line(x, self.y1, x, self.y1 + 5)
            c.line(x, self.y0, x, self.y0 - 5)
        for j in range(ny + 1):
            y = self.y0 + j * zh
            c.line(self.x0, y, self.x0 - 5, y)
            c.line(self.x1, y, self.x1 + 5, y)
        for i in range(nx):
            xc = self.x0 + (i + 0.5) * zw
            self.text(xc, self.y1 + 1.6, str(i + 1), size=3)
            self.text(xc, self.y0 - 4.2, str(i + 1), size=3)
        for j in range(ny):
            yc = self.y0 + (j + 0.5) * zh
            letter = "ABCDEFGHJKLMNPQRSTUV"[ny - 1 - j]
            self.text(self.x0 - 2.5, yc - 1, letter, size=3)
            self.text(self.x1 + 2.5, yc - 1, letter, size=3)
        # centring marks
        c.setLineWidth(0.7)
        mx, my = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2
        c.line(mx, self.y1, mx, H - 2)
        c.line(mx, self.y0, mx, 2)
        c.line(self.x0, my, 7, my)
        c.line(self.x1, my, W - 2, my)

    def _cell(self, x, y, w, h, label, value="", vsize=3.3, vfont=FONT_BOLD,
              anchor="start", vcolor=INK):
        c = self.c
        c.setStrokeColor(INK)
        c.setLineWidth(0.25)
        c.rect(x, y, w, h)
        self.text(x + 1.4, y + h - 2.5, label.upper(), size=1.9, color=INK_SOFT, anchor="start")
        if value:
            size = vsize
            while self.text_width(value, size, vfont) > w - 3.5 and size > 1.8:
                size -= 0.1
            if anchor == "middle":
                self.text(x + w / 2, y + 1.9, value, size=size, font=vfont, color=vcolor)
            else:
                self.text(x + 1.8, y + 1.9, value, size=size, font=vfont, anchor="start",
                          color=vcolor)

    def _title_block(self):
        """ISO 7200-style title block (180 x 60 mm)."""
        d = self.data
        c = self.c
        x, y, W, H = self.tb_x, self.tb_y, self.TB_W, self.TB_H
        c.setFillColor(white)
        c.rect(x, y, W, H, stroke=0, fill=1)
        # Row 5 (bottom): sheet format data
        cols5 = [(tr("scale"), d.scale, 24), (tr("units"), d.units, 20), (tr("size"), d.size, 18),
                 (tr("sheet"), d.sheet, 22), (tr("projection"), "", 30),
                 (tr("tolerances"), d.tolerance, 66)]
        cx = x
        for label, val, w in cols5:
            mid = label != tr("tolerances")
            self._cell(cx, y, w, 10, label, val, anchor="middle" if mid else "start",
                       vsize=3.4 if mid else 3.0)
            if label == tr("projection"):
                self._projection_symbol(cx + w / 2, y + 4.0)
            cx += w
        # Row 4: responsibility
        cols4 = [(tr("drawn_by"), d.drawn_by, 40), (tr("checked_by"), d.checked_by or "-", 35),
                 (tr("approved_by"), d.approved_by or "-", 35), (tr("date"), d.date, 30),
                 (tr("doc_type"), d.doc_type, 40)]
        cx = x
        for label, val, w in cols4:
            self._cell(cx, y + 10, w, 10, label, val, vsize=3.0,
                       anchor="middle" if label == tr("date") else "start")
            cx += w
        # Left column: logo only, centred (no company/department captions)
        lw = 50.0
        c.setLineWidth(0.25)
        c.rect(x, y + 20, lw, H - 20)
        if self.logo and os.path.exists(self.logo):
            logo = _cropped_logo(self.logo)
            ar = logo.width / logo.height
            iw, ih = lw - 8, (lw - 8) / ar
            if ih > 26:
                ih, iw = 26, 26 * ar
            c.drawImage(ImageReader(logo), x + (lw - iw) / 2, y + 20 + (H - 20 - ih) / 2,
                        iw, ih, mask="auto")
        else:  # no logo: company name in the cell instead
            self.text(x + lw / 2, y + 20 + (H - 20) / 2 - 1, d.company, size=3.2,
                      font=FONT_BOLD, color=THEME["primary"])
        # Right block
        rx, rw = x + lw, W - lw
        self._cell(rx, y + 20, 85, 11, tr("material"), d.material, vsize=3.1)
        self._cell(rx + 85, y + 20, rw - 85, 11, tr("mass"), d.mass, vsize=3.0)
        self._cell(rx, y + 31, 60, 11, tr("project"), d.project, vsize=3.3)
        self._cell(rx + 60, y + 31, 50, 11, tr("dwg_no"), d.dwg_no, vsize=3.6)
        self._cell(rx + 110, y + 31, rw - 110, 11, tr("rev"), d.rev, vsize=3.8, anchor="middle")
        # Title row (centred)
        ty = y + 42
        th = H - 42
        self._cell(rx, ty, rw, th, tr("title"))
        title = d.title.upper()
        size = 6.2
        while self.text_width(title, size, FONT_BOLD) > rw - 8 and size > 3:
            size -= 0.1
        self.text(rx + rw / 2, ty + th / 2 - 0.2, title, size=size, font=FONT_BOLD,
                  color=THEME["primary"])
        self.text(rx + rw / 2, ty + 2.2, tr("all_dims"), size=2.2, color=INK_SOFT)
        c.setStrokeColor(INK)
        c.setLineWidth(0.7)
        c.rect(x, y, W, H)

    def _projection_symbol(self, cx, cy):
        """ISO first-angle projection symbol (circles left, truncated cone right)."""
        c = self.c
        c.setStrokeColor(INK)
        c.setLineWidth(0.35)
        R, r = 2.4, 1.2
        ccx = cx - 6.0
        c.circle(ccx, cy, R)
        c.circle(ccx, cy, r)
        x0, x1 = cx - 1.8, cx + 7.0
        p = c.beginPath()
        p.moveTo(x0, cy - R)
        p.lineTo(x0, cy + R)
        p.lineTo(x1, cy + r)
        p.lineTo(x1, cy - r)
        p.close()
        c.drawPath(p, stroke=1, fill=0)
        c.setDash([2, 0.6, 0.5, 0.6])
        c.setLineWidth(0.18)
        c.line(ccx - R - 1, cy, x1 + 1, cy)
        c.line(ccx, cy - R - 1, ccx, cy + R + 1)
        c.setDash([])

    def _revision_table(self):
        rows = self.data.revisions
        x, w = self.tb_x, self.TB_W
        rh = 5.0
        y = self.stack_top
        cols = [("t_rev", 12), ("t_desc", 98), ("t_date", 30), ("t_by", 40)]
        self._table(x, y, cols, rows, rh)
        self.stack_top = y + rh * (len(rows) + 1)

    def _table(self, x, y, cols, rows, rh, header_fill=None, size=2.8):
        c = self.c
        header_fill = header_fill or THEME["primary"]
        # rows from bottom: header at top
        n = len(rows)
        total_w = sum(w for _, w in cols)
        hy = y + rh * n
        c.setFillColor(header_fill)
        c.rect(x, hy, total_w, rh, stroke=0, fill=1)
        cx = x
        for name, w in cols:
            self.text(cx + w / 2, hy + 1.5, tr(name), size=2.4, font=FONT_BOLD, color=white)
            cx += w
        for i, row in enumerate(rows):
            ry = hy - (i + 1) * rh
            cx = x
            for (name, w), val in zip(cols, row):
                if name in ("t_desc", "t_name", "t_mat", "t_pn"):
                    fs = size
                    while self.text_width(str(val), fs) > w - 2.5 and fs > 1.8:
                        fs -= 0.1
                    self.text(cx + 1.5, ry + 1.5, str(val), size=fs, anchor="start")
                else:
                    self.text(cx + w / 2, ry + 1.5, str(val), size=size)
                cx += w
        c.setStrokeColor(INK)
        c.setLineWidth(0.3)
        c.rect(x, y, total_w, rh * (n + 1))
        for i in range(1, n + 1):
            c.line(x, y + i * rh, x + total_w, y + i * rh)
        cx = x
        for _, w in cols[:-1]:
            cx += w
            c.line(cx, y, cx, y + rh * (n + 1))

    def parts_list(self, rows: Sequence[Sequence[str]], rh: float = 6.0):
        """Parts list (BOM) stacked above the title block / revision table.

        rows: (item, qty, part number, part name, material)
        """
        cols = [("t_item", 12), ("t_qty", 12), ("t_pn", 28), ("t_name", 66), ("t_mat", 62)]
        y = self.stack_top
        self._mute += 1
        self._table(self.tb_x, y, cols, rows, rh, size=3.0)
        self.stack_top = y + rh * (len(rows) + 1)
        self.text(self.tb_x + 1, self.stack_top + 1.5, tr("parts_list"), size=3.2, font=FONT_BOLD,
                  anchor="start", color=THEME["primary"])
        self.stack_top += 6
        self._mute -= 1

    # ---------------- collision check ----------------
    MAX_LEADER = 45.0   # mm: a balloon or label farther than this is "far from its part"
    MIN_FILL = 0.40     # share of the free area that must hold views, renders or text

    def check(self, gap: float = 0.15) -> list[str]:
        """Return every layout problem on the sheet (rules 7, 13-14 and 24a).

        * text crossing a line of the drawing (views, dimensions, leaders, phantoms)
        * text on a hatched area or inside a colour render
        * text overlapping another text
        * text or lines inside the title block / revision table / parts list
        * text outside the drawing frame
        * balloon or label leaders longer than ``MAX_LEADER``
        """
        out: list[str] = []
        T = self._texts
        segs = np.array([(a[0], a[1], b[0], b[1]) for a, b in self._segs], float).reshape(-1, 4)
        zone = (self.tb_x, self.y0, self.x1, self.stack_top)

        def shrink(t):
            return t[0] + gap, t[1] + gap, t[2] - gap, t[3] - gap

        def boxes_hit(a, b):
            return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

        for t in T:
            x0, y0, x1, y1 = shrink(t)
            name = f"'{t[4]}'"
            if x0 < self.x0 or y0 < self.y0 or x1 > self.x1 or y1 > self.y1:
                out.append(f"text {name} is outside the drawing frame")
            if boxes_hit((x0, y0, x1, y1), zone):
                out.append(f"text {name} overlaps the title block / parts list")
            if len(segs):
                sx0, sx1 = np.minimum(segs[:, 0], segs[:, 2]), np.maximum(segs[:, 0], segs[:, 2])
                sy0, sy1 = np.minimum(segs[:, 1], segs[:, 3]), np.maximum(segs[:, 1], segs[:, 3])
                near = segs[(sx1 > x0) & (sx0 < x1) & (sy1 > y0) & (sy0 < y1)]
                if any(_seg_hits_box(s, (x0, y0, x1, y1)) for s in near):
                    out.append(f"text {name} crosses a line of the drawing")
            corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1), ((x0 + x1) / 2, (y0 + y1) / 2))
            if any(_in_region(p, reg) for reg in self._areas for p in corners):
                out.append(f"text {name} sits on a hatched section")
            if any(_text_on_image((x0, y0, x1, y1), im) for im in self._images):
                out.append(f"text {name} sits on a colour render")
        for i, a in enumerate(T):
            for b in T[i + 1:]:
                if boxes_hit(shrink(a), shrink(b)):
                    out.append(f"text '{a[4]}' overlaps text '{b[4]}'")
        if len(segs):
            zx0, zy0, zx1, zy1 = zone
            for s in segs:
                if _seg_hits_box(s, (zx0 + gap, zy0 + gap, zx1 - gap, zy1 - gap)):
                    out.append("a line of the drawing enters the title block / parts list")
                    break
        # Views must not overlap each other (rule 7a).
        for i, a in enumerate(self._views):
            for b in self._views[i + 1:]:
                if a[0] < b[2] - 0.5 and b[0] < a[2] - 0.5 and a[1] < b[3] - 0.5 and b[1] < a[3] - 0.5:
                    out.append("two views overlap each other")
        if self.no_dims and self._dims:
            out.append("assembly / exploded sheet carries dimensions (only part sheets do)")
        # Space use: the drawing should fill the sheet, not huddle in a corner.
        if len(segs) and getattr(self, "check_fill", True):
            # Share of 25 mm cells of the free area that hold something. A bounding
            # box is not enough: an isometric in one corner and notes in another
            # would make an empty sheet look full.
            cell = 25.0
            nx = int((self.x1 - self.x0) // cell) + 1
            ny = int((self.y1 - self.y0) // cell) + 1
            grid = np.zeros((nx, ny), dtype=bool)

            def mark(x0, y0, x1, y1):
                i0, i1 = int((x0 - self.x0) // cell), int((x1 - self.x0) // cell)
                j0, j1 = int((y0 - self.y0) // cell), int((y1 - self.y0) // cell)
                grid[max(i0, 0):min(i1, nx - 1) + 1, max(j0, 0):min(j1, ny - 1) + 1] = True

            for vb in self._views:
                mark(*vb)
            for ix, iy, iw, ih, _ in self._images:
                mark(ix, iy, ix + iw, iy + ih)
            for t in T:
                mark(t[0], t[1], t[2], t[3])
            in_zone = np.zeros_like(grid)
            for i in range(nx):
                for j in range(ny):
                    cx, cy = self.x0 + (i + 0.5) * cell, self.y0 + (j + 0.5) * cell
                    in_zone[i, j] = zone[0] <= cx <= zone[2] and zone[1] <= cy <= zone[3]
            free = int((~in_zone).sum())
            used = int((grid & ~in_zone).sum())
            self.fill = used / max(free, 1)
            if self.fill < self.MIN_FILL:
                out.append(f"the drawing fills only {100 * self.fill:.0f}% of the free sheet area: "
                           "use a larger standard scale, spread the views or enlarge the isometric")
        for what, length in getattr(self, "_leaders", []):
            if length > self.MAX_LEADER:
                out.append(f"{what} is {length:.0f} mm from its part (max {self.MAX_LEADER:.0f} mm)")
        return out


def _seg_hits_box(s, box) -> bool:
    """True if segment s = (x1, y1, x2, y2) passes through the open box (Liang-Barsky)."""
    x1, y1, x2, y2 = s
    bx0, by0, bx1, by1 = box
    if bx0 >= bx1 or by0 >= by1:
        return False
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - bx0), (dx, bx1 - x1), (-dy, y1 - by0), (dy, by1 - y1)):
        if abs(p) < 1e-12:
            if q <= 0:
                return False
            continue
        r = q / p
        if p < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 >= t1:
            return False
    return True


_ALPHA_CACHE: dict = {}


def _text_on_image(box, im) -> bool:
    """True if the text box covers visible (non-transparent) pixels of a placed render.

    Only the drawn parts count, so labels may sit in the empty margins of a render."""
    ix, iy, iw, ih, path = im
    x0, y0, x1, y1 = box
    if x1 <= ix or x0 >= ix + iw or y1 <= iy or y0 >= iy + ih:
        return False
    if path not in _ALPHA_CACHE:
        try:
            img = Image.open(path)
            _ALPHA_CACHE[path] = np.asarray(img.getchannel("A") if "A" in img.getbands()
                                            else img.convert("L").point(lambda v: 255 if v < 250 else 0))
        except Exception:  # noqa: BLE001 - unreadable image: fall back to its box
            return True
    a = _ALPHA_CACHE[path]
    h, w = a.shape
    c0 = int(max(0, (x0 - ix) / iw * w)); c1 = int(min(w, (x1 - ix) / iw * w + 1))
    r0 = int(max(0, (iy + ih - y1) / ih * h)); r1 = int(min(h, (iy + ih - y0) / ih * h + 1))
    return bool((a[r0:r1, c0:c1] > 40).any())


def _in_region(pt, loops) -> bool:
    """Even-odd point-in-region test over all loops of a hatched face."""
    x, y = pt
    inside = False
    for loop in loops:
        for (ax, ay), (bx, by) in zip(loop, loop[1:] + loop[:1]):
            if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                inside = not inside
    return inside


_LOGO_CACHE: dict[str, Image.Image] = {}


def _cropped_logo(path: str) -> Image.Image:
    if path not in _LOGO_CACHE:
        im = Image.open(path).convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        flat = Image.alpha_composite(bg, im).convert("L")
        bbox = flat.point(lambda v: 255 if v < 200 else 0).getbbox()
        _LOGO_CACHE[path] = Image.alpha_composite(bg, im).crop(bbox).convert("RGB")
    return _LOGO_CACHE[path]


# --------------------------------------------------------------------------
# Document
# --------------------------------------------------------------------------
class DrawingDocument:
    """Multi-sheet PDF."""

    def __init__(self, path: str, title: str = "", author: str = ""):
        self.path = path
        self.c = rl_canvas.Canvas(path)
        self.c.setTitle(title)
        self.c.setAuthor(author)
        self.c.setCreator("technical-drawings skill")
        self._open = False
        self.sheets: list[Sheet] = []
        self.collisions: list[str] = []   # filled by save(); must be empty before delivery

    def new_sheet(self, data: TitleBlockData, logo: str = DEFAULT_LOGO) -> Sheet:
        if self._open:
            self.c.showPage()
        self._open = True
        sheet = Sheet(self.c, data, logo)
        self.sheets.append(sheet)
        return sheet

    def save(self):
        if self._open:
            self.c.showPage()
        self.c.save()
        self.collisions = []
        for i, sh in enumerate(self.sheets, 1):
            seen = []
            for msg in sh.check():
                if msg not in seen:
                    seen.append(msg)
            self.collisions += [f"sheet {i}: {m}" for m in seen]
        sizes = sorted({sh.data.size for sh in self.sheets})
        if len(sizes) > 1:
            self.collisions.append(f"sheets of different sizes in one set ({', '.join(sizes)})")
        name = os.path.basename(self.path)
        if self.collisions:
            import sys
            print(f"LAYOUT CHECK {name}: {len(self.collisions)} problem(s) - fix before delivery",
                  file=sys.stderr)
            for m in self.collisions:
                print(f"  - {m}", file=sys.stderr)
        else:
            print(f"LAYOUT CHECK {name}: clean")


def render_pdf_pages(pdf: str, out_dir: str, dpi: int = 110) -> list[str]:
    """Rasterise each PDF page to PNG (for visual review)."""
    import fitz
    os.makedirs(out_dir, exist_ok=True)
    doc = fitz.open(pdf)
    out = []
    for i, page in enumerate(doc):
        p = os.path.join(out_dir, f"page_{i + 1}.png")
        page.get_pixmap(dpi=dpi).save(p)
        out.append(p)
    _report_sheets(pdf, out_dir, out)
    return out


def _report_sheets(pdf: str, out_dir: str, pngs: list[str]) -> None:
    """Record the previews next to the PDF, for a live viewer (see tdraw/progress.py)."""
    from . import progress
    name = os.path.basename(os.path.normpath(out_dir)).lower()
    stem = os.path.splitext(os.path.basename(pdf))[0].lower()
    lang = name if name in ("en", "es") else stem[-2:] if stem[-3:-2] in ("_", "-") else "en"
    live_dir = os.path.dirname(os.path.abspath(pdf))
    progress.ensure(live_dir, "refine")
    progress.sheets(live_dir, lang, pngs, pdf)
    progress.update(live_dir, f"{lang.upper()}: {len(pngs)} sheet{'s' if len(pngs) != 1 else ''} rendered", 1.0)
