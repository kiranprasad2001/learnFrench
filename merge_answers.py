"""Merge <Course>_answers.json files (produced by answers_snippet.js)
into output/<Course>_data.json.

Pass JSON files as args, or drop them anywhere and let the script find them.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

OUT = Path(__file__).parent / "output"


def merge_one(answers_path: Path) -> None:
    ans = json.loads(answers_path.read_text())
    course = ans.get("course", "").strip()
    if not course:
        print(f"[skip] {answers_path}: missing 'course' field"); return
    data_path = OUT / f"{course}_data.json"
    if not data_path.exists():
        print(f"[skip] {answers_path.name}: no {data_path.name} to merge into"); return

    data = json.loads(data_path.read_text())
    sections_by_idx = {s["index"]: s for s in data.get("sections", [])}

    matched = filled = 0
    for entry in ans.get("sections", []):
        sec = sections_by_idx.get(entry["index"])
        if not sec: continue
        matched += 1
        correct = entry.get("correct_indices") or []
        for qi, mcq in enumerate(sec.get("mcqs", [])):
            if qi < len(correct) and correct[qi] is not None:
                mcq["correct_index"] = correct[qi]
                filled += 1
        sec["submission_state"] = "submitted-via-snippet"

    data_path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    print(f"[ok] {course}: matched {matched} sections, filled {filled} answers -> {data_path.name}")


def main() -> None:
    if len(sys.argv) > 1:
        paths = [Path(p) for p in sys.argv[1:]]
    else:
        # Scan common locations
        roots = [Path.cwd(), Path.home() / "Downloads", OUT.parent]
        seen = set()
        paths = []
        for r in roots:
            for p in r.glob("*_answers.json"):
                if p not in seen:
                    seen.add(p); paths.append(p)
    if not paths:
        print("Usage: python3 merge_answers.py <Course>_answers.json [...]")
        print("(or drop the files in this folder / Downloads / and rerun without args)")
        return
    for p in paths:
        if p.exists():
            merge_one(p)
        else:
            print(f"[skip] {p}: not found")


if __name__ == "__main__":
    main()
