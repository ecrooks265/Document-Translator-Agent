import json
import os
import subprocess
import sys

import pytest

from conftest import SCRIPTS, fake_translate
from doctr import workfile
from doctr.tokens import protect, restore, split_groups
from fixtures import MARKDOWN, make_docx, write
from segtool import apply_translations, validate


def run(*args, stdin=None):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, args[0]), *args[1:]],
                          capture_output=True, text=True, input=stdin)


def test_protect_restore():
    t, m = protect("Go to https://a.org/x?y=1. Mail me@x.io, use {name} or %s.")
    assert "https" not in t and restore(t, m).startswith("Go to https://a.org/x?y=1.")


def test_split_groups_moves_text_between_tags():
    texts, order = split_groups("<g0>la voiture </g0><g1>rouge</g1><g2></g2>", 3)
    assert texts == ["la voiture ", "rouge", ""] and order == [0, 1, 2]
    texts, order = split_groups("<g1>B</g1> <g0>A</g0>", 2)
    assert order == [1, 0] and texts[1].startswith("B")


def test_validate_catches_lost_tokens_and_tags():
    seg = {"text": "<g0>Hi ⟦0⟧</g0><g1>there</g1>", "groups": 2}
    assert validate(seg, "<g0>Salut ⟦0⟧</g0><g1>toi</g1>") == []
    assert validate(seg, "<g0>Salut</g0><g1>toi</g1>")
    assert validate(seg, "Salut ⟦0⟧ toi")


def test_apply_propagates_duplicates_and_rejects_bad():
    work = {"segments": [
        {"id": "s1", "kind": "cell", "text": "Total", "translation": None},
        {"id": "s2", "kind": "cell", "text": "Total", "translation": None},
        {"id": "s3", "kind": "cell", "text": "See ⟦0⟧", "translation": None},
    ]}
    applied, propagated, problems = apply_translations(work, {"s1": "Gesamt", "s3": "Siehe"})
    assert (applied, propagated) == (1, 1)
    assert work["segments"][1]["translation"] == "Gesamt"
    assert "REJECTED" in problems[0] and work["segments"][2]["translation"] is None


def test_cli_end_to_end(tmp):
    src = tmp / "r.docx"
    make_docx(src)
    wf = tmp / "r.json"
    r = run("extract.py", str(src), "-o", str(wf), "--target", "Haitian Creole")
    assert r.returncode == 0, r.stderr
    assert workfile.load(str(wf))["target_lang"] == "ht"

    for _ in range(20):
        r = run("segtool.py", "next", str(wf), "--n", "3")
        batch = json.loads(r.stdout)
        if batch.get("done"):
            break
        assert batch["rules"] and batch["target_name"] == "Haitian Creole"
        answer = {s["id"]: fake_translate(s["text"]) for s in batch["segments"]}
        r = run("segtool.py", "apply", str(wf), "-", "--tm", str(tmp / "tm.json"), stdin=json.dumps(answer))
        assert r.returncode == 0 and "REJECTED" not in r.stdout, r.stdout
    assert json.loads(run("segtool.py", "status", str(wf)).stdout)["pending"] == 0

    r = run("check.py", str(wf))
    assert r.returncode == 0, r.stdout
    r = run("rebuild.py", str(wf), str(tmp / "r.ht.docx"))
    assert r.returncode == 0 and (tmp / "r.ht.docx").exists(), r.stderr
    r = run("rebuild.py", str(wf), str(src))
    assert r.returncode != 0  # refuses to overwrite the source


def test_rebuild_refuses_incomplete(tmp):
    src = write(tmp / "a.md", MARKDOWN)
    wf = tmp / "a.json"
    run("extract.py", str(src), "-o", str(wf), "--target", "fr")
    r = run("rebuild.py", str(wf), str(tmp / "o.md"))
    assert r.returncode != 0 and "untranslated" in (r.stderr + r.stdout)


def test_check_flags_numbers_and_glossary(tmp):
    src = write(tmp / "a.txt", "The API costs 30 dollars.\n")
    gl = write(tmp / "g.csv", "source,target\nAPI,interfaz API\n")
    wf = tmp / "a.json"
    run("extract.py", str(src), "-o", str(wf), "--target", "es", "--glossary", str(gl))
    run("segtool.py", "apply", str(wf), "-", stdin=json.dumps({"s00001": "La API cuesta 40 dólares."}))
    r = run("check.py", str(wf), "--json")
    rep = json.loads(r.stdout)
    assert any("numbers differ" in w for w in rep["warnings"])
    assert any("glossary" in w for w in rep["warnings"])


def test_export_import_xliff(tmp):
    src = write(tmp / "a.txt", "Hello world.\n\nSecond paragraph here.\n")
    wf = tmp / "a.json"
    run("extract.py", str(src), "-o", str(wf), "--target", "de")
    xlf = tmp / "a.xlf"
    assert run("segtool.py", "export", str(wf), "--out", str(xlf)).returncode == 0
    text = xlf.read_text(encoding="utf-8").replace("<source>Hello world.</source>",
                                                   "<source>Hello world.</source><target>Hallo Welt.</target>")
    xlf.write_text(text, encoding="utf-8")
    r = run("segtool.py", "import", str(wf), str(xlf))
    assert "imported 1" in r.stdout


def test_chrf_sanity():
    from score import chrf
    assert chrf(["the cat sat"], ["the cat sat"]) == pytest.approx(100)
    assert chrf(["completely different"], ["the cat sat"]) < 30


def test_split_pieces_allows_reuse_for_word_order():
    from doctr.tokens import split_pieces
    assert split_pieces("<g0>Die Latenz hat sich um </g0><g1>35 %</g1><g0> verbessert</g0>", 2) == [
        (0, "Die Latenz hat sich um "), (1, "35 %"), (0, " verbessert")]
    seg = {"text": "<g0>Latency improved by </g0><g1>35%</g1>", "groups": 2}
    assert validate(seg, "<g0>Die Latenz hat sich um </g0><g1>35 %</g1><g0> verbessert</g0>") == []
    assert validate(seg, "<g0>Die Latenz hat sich um 35 % verbessert</g0>")  # lost the bold group
