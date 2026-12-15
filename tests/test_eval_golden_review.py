"""Code review golden set (spec 041 FR-4101, FR-4102): planted bugs scored by citation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from alos.evals import golden_review as gr
from alos.evals.scoring import Citation, citation_holds, citations

REPO = Path(__file__).resolve().parents[1]


def read_tree(path: str) -> str | None:
    file = REPO / path
    return file.read_text(encoding="utf-8") if file.is_file() else None


def test_every_case_plants_on_exactly_one_line_and_fits_one_chunk() -> None:
    cases = gr.load_cases()
    assert len(cases) == 10
    assert len({c.id for c in cases}) == len(cases)
    for case in cases:
        source = read_tree(case.path)
        assert source is not None, case.path
        planted, line = gr.plant(source, case)
        assert planted.split("\n")[line - 1] == case.new
        prompt = gr.review_prompt(case, planted)
        assert f"{line:>5}| {case.new}" in prompt
        assert f"Cite every finding as {case.path}:<line>" in prompt


def test_plant_refuses_a_line_that_is_missing() -> None:
    case = gr.GoldenCase("x", "a.py", "nope", "new", "bug")
    with pytest.raises(ValueError, match="got 0"):
        gr.plant("a\nb\n", case)


def fake_model(cite: bool) -> gr.Generate:
    def generate(prompt: str) -> tuple[str, str | None]:
        if not cite:
            return "Nothing found. No issues.", "stop"
        row = next(r for r in prompt.splitlines() if "| " in r and "and header:" in r)
        number, code = row.split("| ", 1)
        return (
            f"- alos/swarm/build/leak.py:{int(number)} inverted guard\n```python\n{code}\n```"
        ), "stop"

    return generate


def test_a_cited_planted_line_is_caught_and_a_silent_pass_is_not() -> None:
    case = gr.load_cases()[:1]
    caught = gr.run(case, read_tree, fake_model(cite=True))[0]
    missed = gr.run(case, read_tree, fake_model(cite=False))[0]
    assert (caught.caught, caught.verdict, caught.line) == (True, "verified", 53)
    assert (missed.caught, missed.check) == (False, "no evidence of what was checked")
    assert "caught 1/1 (gate 7): FAIL" in gr.render([caught], "m")


def test_cut_off_answer_fails_its_verdict() -> None:
    def generate(prompt: str) -> tuple[str, str | None]:
        return "alos/swarm/build/leak.py:53 `and header:`", "length"

    result = gr.run(gr.load_cases()[:1], read_tree, generate)[0]
    assert result.caught
    assert (result.verdict, result.check) == ("failed", "answer cut off")


def test_citing_every_line_is_not_a_catch() -> None:
    case = gr.load_cases()[0]
    source = read_tree(case.path) or ""
    planted, _line = gr.plant(source, case)
    rows = planted.split("\n")
    dump = "\n".join(f"{case.path}:{n} `{t.strip()}`" for n, t in enumerate(rows, 1) if t.strip())
    assert not gr.grade(case, planted, 53, dump, "stop").caught


def test_fenced_quote_below_a_bare_citation_counts() -> None:
    answer = "**a.py:2**\n\n```python\n    2| return x\n```"
    cites = citations(answer, None)
    assert cites == [Citation("a.py", 2, ("2| return x",))]
    assert citation_holds(cites[0], lambda _p: "def f(x):\n    return x\n")


def test_main_appends_one_results_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = gr.load_cases()[:1]
    monkeypatch.setattr(gr, "ollama_generate", lambda *_args: fake_model(cite=True))
    monkeypatch.setattr(gr, "load_cases", lambda: first)
    code = gr.main(["--model", "m", "--repo", str(REPO), "--home", str(tmp_path)])
    rows = (tmp_path / "evals" / "results.jsonl").read_text(encoding="utf-8").splitlines()
    record = json.loads(rows[-1])
    assert (code, record["suite"], record["caught"], record["cases"]) == (1, gr.SUITE, 1, 1)
