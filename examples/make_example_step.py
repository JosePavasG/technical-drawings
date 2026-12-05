#!/usr/bin/env python3
"""Build a synthetic demo assembly (Base + Lid + Knob) as STEP files.

    python make_example_step.py [out_dir]

Writes demo_assembly.step (named, placed parts) for testing the skill.
Contains no customer geometry.
"""

from __future__ import annotations

import os
import sys

import cadquery as cq


def build():
    base = (cq.Workplane("XY").circle(30).extrude(18)
            .faces(">Z").workplane().circle(26).cutBlind(-15)
            .faces("<Z").workplane().pushPoints([(18, 0), (-18, 0)]).hole(3.2))
    lid = (cq.Workplane("XY").circle(30).extrude(3)
           .faces(">Z").workplane().hole(10)
           .faces("<Z").workplane().circle(25.9).extrude(2))
    lid = lid.translate((0, 0, 18))
    knob = (cq.Workplane("XY").circle(12).extrude(10)
            .faces("<Z").workplane().circle(4.9).extrude(8))
    knob = knob.translate((0, 0, 21 + 8))
    return base, lid, knob


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
    os.makedirs(out, exist_ok=True)
    base, lid, knob = build()
    asm = (cq.Assembly(name="Demo")
           .add(base, name="Base", color=cq.Color(0.12, 0.62, 0.78))
           .add(lid, name="Lid", color=cq.Color(0.12, 0.62, 0.78))
           .add(knob, name="Knob", color=cq.Color(0.76, 0.79, 0.81)))
    path = os.path.join(out, "demo_assembly.step")
    asm.save(path)
    print(path)


if __name__ == "__main__":
    main()
