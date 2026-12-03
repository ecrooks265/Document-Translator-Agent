#!/usr/bin/env python3
"""Drive the translation of a work file in batches.

  status  WORK                      progress summary
  config  WORK --target fr ...      set target language, glossary, notes
  next    WORK [--n 40]             print the next batch to translate (JSON)
  apply   WORK FILE|-               store translations {"id": "translation", ...}
  fill-tm WORK --tm tm.json         reuse translations from a translation memory
  export  WORK --out x.csv|x.xlf    hand off to a human translator / CAT tool
  import  WORK FILE.csv|FILE.xlf    bring their translations back
  reset   WORK [--ids s00001 ...]   clear translations (all, or the given ids)
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from typing import Dict
from xml.etree import ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from doctr import workfile  # noqa: E402
from doctr.batching import NAME_BY_CODE, apply_translations, next_batch, validate  # noqa: E402,F401
from doctr.glossary import load_glossary  # noqa: E402
from doctr.langs import resolve_language  # noqa: E402



# ------------------------------------------------------------------ validation

def _read_items(path: str) -> Dict[str, str]:
    raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    data = json.loads(raw)
    if isinstance(data, dict) and "translations" in data:
        data = data["translations"]
    if isinstance(data, list):
        return {d["id"]: d["translation"] for d in data}
    return {str(k): v for k, v in data.items()}


# ------------------------------------------------------------------ tm

def _tm_load(path: str) -> dict:
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _tm_update(work: dict, path: str) -> int:
    tm = _tm_load(path)
    bucket = tm.setdefault(work.get("target_lang") or "unknown", {})
    n = 0
    for s in workfile.translatable(work):
        if s.get("translation") and not s.get("protected") and s.get("groups", 1) == 1:
            if bucket.get(s["text"]) != s["translation"]:
                bucket[s["text"]] = s["translation"]
                n += 1
    with open(path, "w", encoding="utf-8") as f:
        json.dump(tm, f, ensure_ascii=False, indent=1)
    return n


# ------------------------------------------------------------------ commands

def cmd_status(work: dict, args) -> None:
    trans = list(workfile.translatable(work))
    pend = workfile.pending(work)
    tgt = work.get("target_lang")
    print(json.dumps({
        "source": work["source"]["name"], "format": work["source"]["format"],
        "target_lang": tgt, "target_name": NAME_BY_CODE.get(tgt),
        "segments": len(work["segments"]), "translatable": len(trans),
        "done": len(trans) - len(pend), "pending": len(pend),
        "pending_unique": len({s["text"] for s in pend}),
        "pending_chars": sum(len(s["text"]) for s in pend),
    }, ensure_ascii=False, indent=1))


def cmd_config(work: dict, args) -> bool:
    if args.target:
        work["target_lang"] = resolve_language(args.target)[0]
    if args.source:
        work["source_lang"] = resolve_language(args.source)[0]
    if args.glossary:
        work["glossary"] = load_glossary(args.glossary)
    if args.dnt is not None:
        work["do_not_translate"] = args.dnt
    if args.notes is not None:
        work["notes"] = args.notes
    print(f"target={work.get('target_lang')} source={work.get('source_lang')} "
          f"glossary={len(work.get('glossary') or {})} terms dnt={work.get('do_not_translate')}")
    return True


def cmd_next(work: dict, args) -> None:
    if not work.get("target_lang"):
        raise SystemExit("No target language set. Run: segtool.py config WORK --target <language>")
    batch = next_batch(work, n=args.n, max_chars=args.max_chars, context=args.context)
    if batch is None:
        print(json.dumps({"done": True, "message": "All segments are translated. Run check.py next."}))
        return
    print(json.dumps(batch, ensure_ascii=False, indent=1))


def cmd_apply(work: dict, args) -> bool:
    items = _read_items(args.file)
    applied, propagated, problems = apply_translations(work, items, force=args.force)
    print(f"applied {applied}, propagated to {propagated} duplicate segment(s), "
          f"{len(workfile.pending(work))} pending")
    for p in problems:
        print("  " + p)
    if args.tm:
        print(f"tm: {_tm_update(work, args.tm)} entries added/updated in {args.tm}")
    if any("REJECTED" in p for p in problems):
        print("Fix the rejected segments and apply them again.")
    return applied > 0


def cmd_fill_tm(work: dict, args) -> bool:
    bucket = _tm_load(args.tm).get(work.get("target_lang") or "unknown", {})
    n = 0
    for s in workfile.pending(work):
        if s["text"] in bucket and not validate(s, bucket[s["text"]]):
            s["translation"] = bucket[s["text"]]
            n += 1
    print(f"filled {n} segment(s) from translation memory")
    return n > 0


def cmd_export(work: dict, args) -> None:
    rows = [s for s in workfile.translatable(work)]
    if args.out.lower().endswith((".xlf", ".xliff")):
        root = ET.Element("xliff", version="1.2", xmlns="urn:oasis:names:tc:xliff:document:1.2")
        f = ET.SubElement(root, "file", {"original": work["source"]["name"], "datatype": "plaintext",
                                          "source-language": work.get("source_lang") or "und",
                                          "target-language": work.get("target_lang") or "und"})
        body = ET.SubElement(f, "body")
        for s in rows:
            tu = ET.SubElement(body, "trans-unit", id=s["id"], resname=s["kind"])
            ET.SubElement(tu, "source").text = s["text"]
            if s.get("translation"):
                ET.SubElement(tu, "target").text = s["translation"]
        ET.ElementTree(root).write(args.out, encoding="utf-8", xml_declaration=True)
    else:
        with open(args.out, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["id", "kind", "source", "translation"])
            for s in rows:
                w.writerow([s["id"], s["kind"], s["text"], s.get("translation") or ""])
    print(f"exported {len(rows)} segments to {args.out}")


def cmd_import(work: dict, args) -> bool:
    items: Dict[str, str] = {}
    if args.file.lower().endswith((".xlf", ".xliff")):
        ns = {"x": "urn:oasis:names:tc:xliff:document:1.2"}
        root = ET.parse(args.file).getroot()
        for tu in root.iter("{urn:oasis:names:tc:xliff:document:1.2}trans-unit"):
            tgt = tu.find("x:target", ns)
            if tgt is not None and (tgt.text or "").strip():
                items[tu.get("id")] = tgt.text
    else:
        with open(args.file, encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                if row.get("translation", "").strip():
                    items[row["id"]] = row["translation"]
    applied, propagated, problems = apply_translations(work, items, force=args.force)
    print(f"imported {applied}, propagated {propagated}")
    for p in problems:
        print("  " + p)
    return applied > 0


def cmd_reset(work: dict, args) -> bool:
    ids = set(args.ids or [])
    n = 0
    for s in workfile.translatable(work):
        if (not ids or s["id"] in ids) and s.get("translation"):
            s["translation"] = None
            n += 1
    print(f"cleared {n} translation(s)")
    return n > 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("status"); p.add_argument("work")
    p = sub.add_parser("config"); p.add_argument("work")
    p.add_argument("--target"); p.add_argument("--source"); p.add_argument("--glossary")
    p.add_argument("--dnt", nargs="*"); p.add_argument("--notes")
    p = sub.add_parser("next"); p.add_argument("work")
    p.add_argument("--n", type=int, default=40, help="max segments per batch")
    p.add_argument("--max-chars", type=int, default=6000, help="max source characters per batch")
    p.add_argument("--context", type=int, default=2, help="preceding segments to include for context")
    p = sub.add_parser("apply"); p.add_argument("work"); p.add_argument("file", help="JSON file or - for stdin")
    p.add_argument("--force", action="store_true", help="accept translations that fail validation")
    p.add_argument("--tm", help="also store results in this translation-memory JSON")
    p = sub.add_parser("fill-tm"); p.add_argument("work"); p.add_argument("--tm", required=True)
    p = sub.add_parser("export"); p.add_argument("work"); p.add_argument("--out", required=True)
    p = sub.add_parser("import"); p.add_argument("work"); p.add_argument("file")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("reset"); p.add_argument("work"); p.add_argument("--ids", nargs="*")
    args = ap.parse_args()

    work = workfile.load(args.work)
    handler = {"status": cmd_status, "config": cmd_config, "next": cmd_next, "apply": cmd_apply,
               "fill-tm": cmd_fill_tm, "export": cmd_export, "import": cmd_import,
               "reset": cmd_reset}[args.cmd]
    if handler(work, args):
        workfile.save(work, args.work)


if __name__ == "__main__":
    main()
