"""STEP reading with part names, instances and placements (OpenCASCADE XCAF)."""

from __future__ import annotations

from dataclasses import dataclass, field

import cadquery as cq
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label, TDF_LabelSequence
from OCP.TDocStd import TDocStd_Document
from OCP.TopLoc import TopLoc_Location
from OCP.XCAFDoc import XCAFDoc_DocumentTool


@dataclass
class Part:
    """One part instance placed in assembly coordinates."""
    name: str
    shape: cq.Shape
    source: str = ""
    meta: dict = field(default_factory=dict)

    @property
    def volume(self) -> float:
        return self.shape.Volume()


def _label_name(label: TDF_Label) -> str:
    attr = TDataStd_Name()
    if label.FindAttribute(TDataStd_Name.GetID_s(), attr):
        return attr.Get().ToExtString()
    return ""


def read_step(path: str) -> list[Part]:
    """Return every leaf part of a STEP file, located in global coordinates."""
    doc = TDocStd_Document(TCollection_ExtendedString("step2drawing"))
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    if reader.ReadFile(path) != IFSelect_RetDone:
        raise ValueError(f"cannot read STEP file: {path}")
    reader.Transfer(doc)
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())

    parts: list[Part] = []

    def walk(label: TDF_Label, loc: TopLoc_Location, inherited: str):
        name = _label_name(label) or inherited
        if tool.IsAssembly_s(label):
            comps = TDF_LabelSequence()
            tool.GetComponents_s(label, comps)
            for i in range(1, comps.Length() + 1):
                comp = comps.Value(i)
                ref = TDF_Label()
                target = ref if tool.GetReferredShape_s(comp, ref) else comp
                walk(target, loc.Multiplied(tool.GetLocation_s(comp)), _label_name(comp))
            return
        shape = tool.GetShape_s(label)
        if shape.IsNull():
            return
        located = cq.Shape.cast(shape.Moved(loc))
        solids = located.Solids()
        if not solids:
            return
        geom = solids[0] if len(solids) == 1 else cq.Compound.makeCompound(solids)
        parts.append(Part(name=name or f"Part {len(parts) + 1}", shape=geom, source=path))

    free = TDF_LabelSequence()
    tool.GetFreeShapes(free)
    for i in range(1, free.Length() + 1):
        walk(free.Value(i), TopLoc_Location(), "")

    if not parts:  # fallback: plain geometry without XCAF structure
        for i, so in enumerate(cq.importers.importStep(path).solids().vals()):
            parts.append(Part(name=f"Part {i + 1}", shape=so, source=path))
    return parts
