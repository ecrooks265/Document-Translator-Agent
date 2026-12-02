#!/usr/bin/env python3
"""Score translations against references with chrF (and BLEU if sacrebleu is installed).

    python score.py --hyp out.txt --ref reference.txt          # line-aligned files
    python score.py --work work.json --ref-work reference.json  # aligned by segment id
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from typing import List, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from doctr import workfile  # noqa: E402
from doctr.tokens import strip_markup  # noqa: E402


def _ngrams(s: str, n: int) -> Counter:
    s = " ".join(s.split())
    return Counter(s[i:i + n] for i in range(len(s) - n + 1))


def chrf(hyps: List[str], refs: List[str], n: int = 6, beta: float = 2.0) -> float:
    """Corpus chrF (character n-gram F-score, Popović 2015), 0-100."""
    prec, rec = [], []
    for k in range(1, n + 1):
        match = hyp_tot = ref_tot = 0
        for h, r in zip(hyps, refs):
            hn, rn = _ngrams(h, k), _ngrams(r, k)
            match += sum((hn & rn).values())
            hyp_tot += sum(hn.values())
            ref_tot += sum(rn.values())
        if hyp_tot and ref_tot:
            prec.append(match / hyp_tot)
            rec.append(match / ref_tot)
    if not prec:
        return 0.0
    p, r = sum(prec) / len(prec), sum(rec) / len(rec)
    if p == 0 and r == 0:
        return 0.0
    b2 = beta * beta
    return 100 * (1 + b2) * p * r / (b2 * p + r)


def load_pairs(args) -> Tuple[List[str], List[str]]:
    if args.work:
        hyp_w, ref_w = workfile.load(args.work), workfile.load(args.ref_work)
        refs = {s["id"]: s.get("translation") for s in ref_w["segments"]}
        pairs = [(strip_markup(s["translation"]), strip_markup(refs[s["id"]]))
                 for s in workfile.translatable(hyp_w) if s.get("translation") and refs.get(s["id"])]
        return [p[0] for p in pairs], [p[1] for p in pairs]
    hyps = open(args.hyp, encoding="utf-8").read().splitlines()
    refs = open(args.ref, encoding="utf-8").read().splitlines()
    if len(hyps) != len(refs):
        sys.exit(f"line counts differ: {len(hyps)} vs {len(refs)}")
    return hyps, refs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hyp"); ap.add_argument("--ref")
    ap.add_argument("--work"); ap.add_argument("--ref-work")
    args = ap.parse_args()
    if not ((args.hyp and args.ref) or (args.work and args.ref_work)):
        ap.error("give --hyp/--ref or --work/--ref-work")
    hyps, refs = load_pairs(args)
    print(f"segments: {len(hyps)}")
    print(f"chrF: {chrf(hyps, refs):.1f}")
    try:
        import sacrebleu
        print(f"BLEU: {sacrebleu.corpus_bleu(hyps, [refs]).score:.1f}")
    except ImportError:
        print("BLEU: (pip install sacrebleu for BLEU)")


if __name__ == "__main__":
    main()
