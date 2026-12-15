#!/usr/bin/env python3
"""Stamp newly added Sigma data-model columns/metrics with "added by <user>".

Compares a data-model YAML spec against its version on the base ref. Any column
or metric whose id does not exist in the base gets a description:
    Column added by <user>   /   Metric added by <user>
An existing description is kept and the stamp is appended to it:
    "Cost of goods sold" -> "Cost of goods sold column added by <user>"
Items already carrying a stamp are skipped, so reruns are idempotent.
Warehouse passthrough columns (formula is just "[Source/Column]", as in a newly
added table) are skipped: only columns a user built get stamped. Round-trips with ruamel.yaml so the
diff stays limited to the added description lines.
"""
import re
import subprocess
import sys

from ruamel.yaml import YAML

STAMP = re.compile(r"\b(column|metric) added by \S+\s*$", re.IGNORECASE)

# A column that merely exposes a source column, e.g. "[BIG_BUYS_POS/Order Number]".
PASSTHROUGH = re.compile(r"^\s*\[[^\]/]+/[^\]]+\]\s*$")

yaml = YAML()
yaml.preserve_quotes = True
yaml.width = 4096  # don't re-wrap long formulas
yaml.indent(mapping=2, sequence=4, offset=2)  # match Sigma's export style


def load_text(text):
    return yaml.load(text) if text else None


def ids(spec, key):
    out = set()
    for page in (spec or {}).get("pages", []) or []:
        for el in page.get("elements", []) or []:
            for item in el.get(key, []) or []:
                out.add((el.get("id"), item.get("id")))
    return out


def base_text(base_ref, path):
    r = subprocess.run(["git", "show", f"{base_ref}:{path}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def annotate(path, base_ref, user):
    with open(path) as f:
        head = yaml.load(f)
    if not isinstance(head, dict) or head.get("kind") != "data-model":
        return 0
    base = load_text(base_text(base_ref, path))
    changed = 0
    for key, label in (("columns", "Column"), ("metrics", "Metric")):
        existing = ids(base, key)
        for page in head.get("pages", []) or []:
            for el in page.get("elements", []) or []:
                for item in el.get(key, []) or []:
                    if (el.get("id"), item.get("id")) in existing:
                        continue
                    if key == "columns" and PASSTHROUGH.match(str(item.get("formula") or "")):
                        continue  # warehouse column, not user-built
                    current = str(item.get("description") or "").strip()
                    if STAMP.search(current):
                        continue  # already stamped
                    stamp = f"{label} added by {user}"
                    item["description"] = f"{current} {stamp.lower()}" if current else stamp
                    changed += 1
                    print(f"{path}: {label.lower()} {item.get('name') or item.get('id')} -> added by {user}")
    if changed:
        with open(path, "w") as f:
            yaml.dump(head, f)
    return changed


if __name__ == "__main__":
    base_ref, user, *paths = sys.argv[1:]
    total = sum(annotate(p, base_ref, user) for p in paths)
    print(f"annotated {total} item(s)")
