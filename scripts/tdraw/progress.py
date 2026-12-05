"""Live progress for a drawing run, written to ``<drawings>/progress.json``.

A viewer (for example the Herdr "Drawings" panel) reads this file to show what the
skill is doing while it works: the current stage and message, a progress fraction,
the rendered sheet previews and the review notes. Writes are atomic (temporary file
and rename), so a reader never sees half a file. Nothing here is required to build a
drawing: every call swallows its own errors.

Schema (version 1)::

    {
      "version": 1,
      "run": "20261205-101530",      # changes when a new run starts
      "started": 1796380530.1, "updated": 1796380541.7,
      "project": "Bracket",
      "stage": "draft",              # draft | refine | review | done | error
      "message": "Detail sheet 3/7",
      "fraction": 0.42,              # 0..1, or null when unknown
      "pdfs": ["/abs/drawings/Bracket_EN.pdf"],
      "sheets": [{"lang": "en", "page": 1, "png": "/abs/.../page_1.png", "mtime": 1796380541.2}],
      "review": [{"lang": "en", "page": 2, "status": "issue", "note": "Balloon on the part"}],
      "log": [{"t": 1796380541.7, "message": "Detail sheet 3/7"}]
    }
"""

from __future__ import annotations

import json
import os
import time

FILE = "progress.json"
# Every folder that reported lately, newest first: a viewer follows the latest run
# wherever it writes, not only in the folder its terminal is in.
REGISTRY = os.path.expanduser("~/.cache/technical-drawings/runs.json")
REGISTRY_MAX = 10
# A folder quiet for this long starts a new run on its next automatic report.
IDLE_S = 300
STAGES = ("draft", "refine", "review", "done", "error")
REVIEW_STATUS = ("ok", "issue", "fixed")
LOG_MAX = 40


def _path(out_dir: str) -> str:
    return os.path.join(os.path.abspath(out_dir), FILE)


def read(out_dir: str) -> dict:
    try:
        with open(_path(out_dir), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(out_dir: str, data: dict) -> None:
    os.makedirs(os.path.abspath(out_dir), exist_ok=True)
    path = _path(out_dir)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    _register(os.path.abspath(out_dir), data.get("updated", time.time()))


def _register(out_dir: str, updated: float) -> None:
    try:
        try:
            with open(REGISTRY, encoding="utf-8") as f:
                runs = json.load(f).get("runs", [])
        except (OSError, ValueError, AttributeError):
            runs = []
        runs = [{"dir": out_dir, "updated": updated}] + [r for r in runs if r.get("dir") != out_dir]
        os.makedirs(os.path.dirname(REGISTRY), exist_ok=True)
        tmp = f"{REGISTRY}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"runs": runs[:REGISTRY_MAX]}, f, indent=1)
        os.replace(tmp, REGISTRY)
    except Exception:  # noqa: BLE001
        pass


def ensure(out_dir: str, stage: str = "draft", project: str | None = None) -> None:
    """Start a run unless one is active in out_dir (used by the automatic reports)."""
    data = read(out_dir)
    if not data or time.time() - data.get("updated", 0) > IDLE_S:
        start(out_dir, stage, project, "Drawing")


def start(out_dir: str, stage: str = "draft", project: str | None = None, message: str = "Starting") -> None:
    """Begin a new run: clears the previous run's message, fraction and review."""
    try:
        old = read(out_dir)
        now = time.time()
        _write(out_dir, {
            "version": 1,
            "run": time.strftime("%Y%m%d-%H%M%S"),
            "started": now,
            "updated": now,
            "project": project or old.get("project"),
            "stage": stage,
            "message": message,
            "fraction": 0.0,
            "pdfs": old.get("pdfs", []),
            "sheets": old.get("sheets", []),
            "review": [],
            "log": [{"t": now, "message": message}],
        })
    except Exception:  # noqa: BLE001 - progress must never break a drawing run
        pass


def update(out_dir: str, message: str | None = None, fraction: float | None = None,
           stage: str | None = None, **extra) -> None:
    """Merge a change into the current run and log the message."""
    try:
        data = read(out_dir) or {"version": 1, "run": time.strftime("%Y%m%d-%H%M%S"),
                                 "started": time.time(), "sheets": [], "review": [], "log": []}
        now = time.time()
        data["updated"] = now
        if stage:
            data["stage"] = stage
        if fraction is not None:
            data["fraction"] = max(0.0, min(1.0, float(fraction)))
        if message:
            data["message"] = message
            data["log"] = (data.get("log", []) + [{"t": now, "message": message}])[-LOG_MAX:]
        data.update(extra)
        _write(out_dir, data)
    except Exception:  # noqa: BLE001
        pass


def sheets(out_dir: str, lang: str, pngs: list[str], pdf: str | None = None) -> None:
    """Record the rendered previews of one language (replacing that language's list)."""
    try:
        data = read(out_dir)
        kept = [s for s in data.get("sheets", []) if s.get("lang") != lang]
        new = [{"lang": lang, "page": i + 1, "png": os.path.abspath(p),
                "mtime": os.path.getmtime(p)} for i, p in enumerate(pngs) if os.path.exists(p)]
        pdfs = data.get("pdfs", [])
        if pdf:
            pdf = os.path.abspath(pdf)
            pdfs = [p for p in pdfs if p != pdf] + [pdf]
        update(out_dir, sheets=kept + new, pdfs=pdfs)
    except Exception:  # noqa: BLE001
        pass


def review(out_dir: str, lang: str, page: int, status: str, note: str = "") -> None:
    """Add a review note for one sheet (status: ok, issue or fixed)."""
    try:
        data = read(out_dir)
        notes = data.get("review", []) + [{"lang": lang, "page": int(page), "status": status, "note": note}]
        label = f"{lang.upper()} sheet {page}: {status}" + (f" - {note}" if note else "")
        update(out_dir, message=label, review=notes)
    except Exception:  # noqa: BLE001
        pass
