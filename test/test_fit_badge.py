"""Ontology fit: the calculation (mustrd.cq.ontology_fit), the badge
(mustrd.fit_badge) and the --ontology-fit-badge option, in the CLI and the plugin.
"""
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from mustrd.cli import build_parser, main
from mustrd.coverage import pct
from mustrd.cq import ontology_fit, ontology_fit_pct
from mustrd.fit_badge import badge_text, colour, render_badge

EXAMPLE = Path("docs/examples/geography-example").resolve()
CONFIG = EXAMPLE / "mustrd-config.ttl"


def _cq(name, *statuses):
    """A per_cq entry with one linked test per status."""
    return {"id": f"http://ex/cq/{name}",
            "tests": [{"uri": f"http://ex/{name}/{i}", "status": s}
                      for i, s in enumerate(statuses)]}


def _dup(*names):
    return {"question": "dupe?", "cqs": [{"id": f"http://ex/cq/{n}"} for n in names]}


def _fit(per_cq, duplicate_cqs=(), terms=1.0):
    return ontology_fit({"cq_ratio": terms, "per_cq": per_cq,
                         "duplicate_cqs": list(duplicate_cqs)})


# --- the calculation --------------------------------------------------------------

def test_all_cqs_verified():
    assert _fit([_cq("a", "passed"), _cq("b", "passed", "passed")], terms=0.64) == \
        {"terms": 0.64, "cqs": 1.0, "fit": 0.8}


def test_one_failing_test_leaves_its_cq_unverified():
    assert _fit([_cq("a", "passed"), _cq("b", "passed", "failed")])["cqs"] == 0.5


def test_a_cq_with_no_test_is_not_verified():
    assert _fit([_cq("a", "passed"), _cq("b")])["cqs"] == 0.5


def test_duplicate_cqs_count_as_not_verified():
    # As the viewer counts them: a duplicate is still a CQ node, with no test.
    assert _fit([_cq("a", "passed")], [_dup("x", "y")])["cqs"] == pytest.approx(1 / 3)


def test_no_cqs_is_zero():
    assert _fit([], terms=0.9) == {"terms": 0.9, "cqs": 0.0, "fit": 0.0}


# --- the badge --------------------------------------------------------------------

@pytest.mark.parametrize("pct, expected", [
    (0, "#e05d44"), (49, "#e05d44"), (50, "#fe7d37"), (79, "#fe7d37"),
    (80, "#4c1"), (100, "#4c1")])
def test_colour_thresholds(pct, expected):
    assert colour(pct) == expected


def test_badge_is_svg_with_the_value():
    svg = render_badge({"terms": 88, "cqs": 86, "fit": 87})
    root = ET.fromstring(svg)
    assert root.tag == "{http://www.w3.org/2000/svg}svg"
    texts = [t.text for t in root.iter("{http://www.w3.org/2000/svg}text")]
    assert "ontology fit" in texts
    assert "87% (terms 88%, CQs 86%)" in texts
    assert 'fill="#4c1"' in svg


def _fit_pct(terms, verified):
    """ontology_fit_pct of `terms` = (covered, of) CQ terms and `verified` =
    (passing, of) CQs."""
    per_cq = [_cq(f"v{i}", "passed") for i in range(verified[0])] + \
             [_cq(f"u{i}") for i in range(verified[1] - verified[0])]
    return ontology_fit_pct({"covered_by_cq": terms[0], "denominator": terms[1],
                             "per_cq": per_cq, "duplicate_cqs": []})


def test_percentages_round_half_up_like_the_viewer():
    # Python's round(12.5) is 12; the viewer's Math.round gives 13.
    assert badge_text(_fit_pct((1, 8), (1, 8))) == "13% (terms 13%, CQs 13%)"


def test_percentages_come_from_the_counts_not_a_float():
    # 23/40 * 100 is 57.49999... as a float, so floor(x + 0.5) gave 57; the viewer's
    # Math.round(100 * 23 / 40) gives 58, and so must the badge and the Markdown.
    assert pct(23, 40) == 58
    assert pct(1, 8) == 13         # round() gave 12: half to even
    assert _fit_pct((23, 40), (23, 40)) == {"terms": 58, "cqs": 58, "fit": 58}


@pytest.mark.parametrize("terms, verified, fit", [
    ((16, 25), (1, 1), 80),     # sqrt(0.64) = 0.8 exactly
    ((1, 8), (1, 2), 25),       # sqrt(1/16) = 0.25 exactly
    ((0, 5), (3, 3), 0),
    ((3, 3), (0, 0), 0)])       # no CQs
def test_fit_percentage(terms, verified, fit):
    assert _fit_pct(terms, verified)["fit"] == fit


# --- the option -------------------------------------------------------------------

def test_cli_flag_needs_a_path():
    def parse(*extra):
        return build_parser().parse_args(["report", "--config", "x", *extra])
    assert parse().ontology_fit_badge is None
    assert parse("--ontology-fit-badge", "a.svg").ontology_fit_badge == "a.svg"
    with pytest.raises(SystemExit):
        parse("--ontology-fit-badge")


def test_cli_writes_the_badge_to_the_given_path(tmp_path, capsys):
    svg = tmp_path / "fit.svg"
    assert main(["report", "--config", str(CONFIG), "--ontology-fit-badge", str(svg)]) == 0
    assert "ontology fit: " in ET.fromstring(svg.read_text()).find(
        "{http://www.w3.org/2000/svg}title").text
    out = capsys.readouterr().out
    assert "ontology fit: " in out and f"wrote {svg}" in out


def test_plugin_writes_the_badge_and_nothing_without_the_flag(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run = [str(EXAMPLE), "-p", "no:cacheprovider", "--mustrd", f"--config={CONFIG}"]
    pytest.main(run)
    assert not list(tmp_path.rglob("*.svg"))
    pytest.main(run + ["--ontology-fit-badge=fit.svg"])
    assert (tmp_path / "fit.svg").exists()


def test_static_coverage_writes_no_badge_and_no_fit(tmp_path, caplog):
    # `mustrd coverage` credits every spec as passing without running it, so it
    # cannot say which CQs are verified: one warning, no badge, no measurements.
    svg, ttl = tmp_path / "fit.svg", tmp_path / "cov.ttl"
    assert main(["coverage", "--config", str(CONFIG), "--ontology-fit-badge", str(svg),
                 "--term-coverage-rdf", str(ttl)]) == 0
    assert not svg.exists()
    text = ttl.read_text()
    assert "termCoverageByCompetencyQuestions" in text     # CQs were there
    assert "ontologyFit" not in text and "competencyQuestionsVerified" not in text
    assert [r.message for r in caplog.records if "ontology fit" in r.message.lower()] == \
        ["Ontology fit needs a real run; no badge written by static coverage."]


@pytest.fixture
def example(tmp_path):
    """A copy of the geography example, to break."""
    shutil.copytree(EXAMPLE, tmp_path / "ex", ignore=shutil.ignore_patterns("report"))
    return tmp_path / "ex"


def test_written_when_a_spec_fails(example, tmp_path):
    spec = example / "specs" / "country-of-rotterdam.mustrd.ttl"
    spec.write_text(spec.read_text().replace("ex:NL ]", "ex:BE ]"))
    svg = tmp_path / "fit.svg"
    assert main(["report", "--config", str(example / "mustrd-config.ttl"),
                 "--ontology-fit-badge", str(svg)]) == 1
    assert svg.exists()


def test_nothing_written_without_an_ontology(example, tmp_path):
    config = example / "mustrd-config.ttl"
    config.write_text("\n".join(line for line in config.read_text().splitlines()
                                if ":hasOntologyPath" not in line))
    svg = tmp_path / "fit.svg"
    main(["report", "--config", str(config), "--ontology-fit-badge", str(svg)])
    assert not svg.exists()


def test_nothing_written_without_competency_questions(tmp_path, caplog):
    # No CQs, no fit score: coverage_rdf writes no cov:ontologyFit, so no badge
    # either, rather than a red 0%.
    from mustrd.reporting import ReportOptions, _write_fit_badge
    svg = tmp_path / "fit.svg"
    lines = []
    _write_fit_badge(ReportOptions(fit_badge=str(svg)),
                     {"has_cq": False, "cq_ratio": 0.0, "covered_by_cq": 0,
                      "denominator": 5, "per_cq": [], "duplicate_cqs": []},
                     lines.append)
    assert not svg.exists() and lines == []
    assert "No competency questions" in caplog.text


def test_badge_shows_23_of_40_as_58_like_the_viewer(tmp_path):
    from mustrd.fit_badge import write_badge
    per_cq = [_cq(f"v{i}", "passed") for i in range(23)] + [_cq(f"u{i}") for i in range(17)]
    line = write_badge(tmp_path / "fit.svg", {
        "has_cq": True, "cq_ratio": 23 / 40, "covered_by_cq": 23, "denominator": 40,
        "per_cq": per_cq, "duplicate_cqs": []})
    assert line == "ontology fit: 58% (terms 58%, CQs 58%)"


@pytest.mark.parametrize("narrowing", [["-k", "mayor"], ["-k", "not mayor"]])
def test_plugin_writes_no_badge_for_a_partial_run(tmp_path, monkeypatch, capsys, narrowing):
    # The CQs whose tests did not run would count as unverified: a lower score.
    monkeypatch.chdir(tmp_path)
    pytest.main([str(EXAMPLE), "-p", "no:cacheprovider", "--mustrd", f"--config={CONFIG}",
                 "--ontology-fit-badge=fit.svg", *narrowing])
    assert not (tmp_path / "fit.svg").exists()
    assert "no badge written, the run was partial" in capsys.readouterr().out


def test_plugin_writes_no_badge_when_pytest_path_leaves_a_config_out(example, tmp_path,
                                                                    monkeypatch, capsys):
    config = example / "mustrd-config.ttl"
    config.write_text(config.read_text() + config.read_text().split(".\n", 2)[2]
                      .replace(":geographyCoverageExample", ":other")
                      .replace('"rdflib"', '"other"'))
    monkeypatch.chdir(tmp_path)
    pytest.main([str(example), "-p", "no:cacheprovider", "--mustrd", f"--config={config}",
                 "--ontology-fit-badge=fit.svg", "--pytest-path=rdflib"])
    assert not (tmp_path / "fit.svg").exists()
    assert "--pytest-path left out other" in capsys.readouterr().out


MAYOR = EXAMPLE / "specs" / "mayor-of-rotterdam.mustrd.ttl"


@pytest.mark.parametrize("narrowing", [[str(MAYOR)], [f"{MAYOR}::mayorOfRotterdam@RdfLib"]])
def test_plugin_writes_no_badge_when_narrowed_to_a_spec_file(tmp_path, monkeypatch, capsys,
                                                             narrowing):
    # Selection by spec file narrows which specs are built, so nothing shows as
    # deselected; the badge read 24% here against 62% for the whole suite.
    monkeypatch.chdir(tmp_path)
    pytest.main([*narrowing, "-p", "no:cacheprovider", "--mustrd", f"--config={CONFIG}",
                 "--ontology-fit-badge=fit.svg"])
    assert not (tmp_path / "fit.svg").exists()
    assert "the run was partial (narrowed to mayor-of-rotterdam.mustrd.ttl)" in \
        capsys.readouterr().out


def test_plugin_writes_no_badge_when_a_test_errors_in_setup(example, tmp_path, monkeypatch,
                                                           capsys):
    (example / "conftest.py").write_text(
        "def pytest_runtest_setup(item):\n"
        "    if 'mayor' in item.name:\n"
        "        raise RuntimeError('no store')\n")
    monkeypatch.chdir(tmp_path)
    pytest.main([str(example), "-p", "no:cacheprovider", "--mustrd",
                 f"--config={example / 'mustrd-config.ttl'}", "--ontology-fit-badge=fit.svg"])
    assert not (tmp_path / "fit.svg").exists()
    out = capsys.readouterr().out
    assert "1 mustrd test(s) errored in setup: mayorOfRotterdam@RdfLib" in out
    assert "partial" not in out
