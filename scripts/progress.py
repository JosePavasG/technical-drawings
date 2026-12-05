#!/usr/bin/env python3
"""Report live progress to <drawings>/progress.json (shown by a viewer such as Herdr's Drawings panel).

    progress.py <drawings_dir> stage <draft|refine|review|done|error> [--message TEXT] [--fraction 0.5]
    progress.py <drawings_dir> say TEXT
    progress.py <drawings_dir> review --lang en --page 2 --status <ok|issue|fixed> [--note TEXT]
    progress.py <drawings_dir> sheets --lang en [--pdf FILE] PNG [PNG ...]
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tdraw import progress  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dir", help="the drawings folder (WORK_DIR/drawings)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    st = sub.add_parser("stage", help="set the stage")
    st.add_argument("stage", choices=progress.STAGES)
    st.add_argument("--message")
    st.add_argument("--fraction", type=float)

    say = sub.add_parser("say", help="log a message")
    say.add_argument("text")

    rv = sub.add_parser("review", help="add a review note for a sheet")
    rv.add_argument("--lang", default="en")
    rv.add_argument("--page", type=int, required=True)
    rv.add_argument("--status", choices=progress.REVIEW_STATUS, required=True)
    rv.add_argument("--note", default="")

    sh = sub.add_parser("sheets", help="record rendered previews")
    sh.add_argument("--lang", default="en")
    sh.add_argument("--pdf")
    sh.add_argument("png", nargs="+")

    a = ap.parse_args()
    if a.cmd == "stage":
        done = a.stage == "done"
        progress.update(a.dir, message=a.message or a.stage.capitalize(), stage=a.stage,
                        fraction=1.0 if done else a.fraction)
    elif a.cmd == "say":
        progress.update(a.dir, message=a.text)
    elif a.cmd == "review":
        progress.review(a.dir, a.lang, a.page, a.status, a.note)
    elif a.cmd == "sheets":
        progress.sheets(a.dir, a.lang, a.png, a.pdf)


if __name__ == "__main__":
    main()
