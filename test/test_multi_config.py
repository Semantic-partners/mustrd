"""Several config files in one run: listed, globbed, or found by directory.

A suite split into one directory per domain, each with its own config, runs as a
whole from the CLI and from pytest. The fixture is laid out as

    ontology/<domain>/tests/mustrdconfig.ttl
    ontology/<domain>/specs/<domain>.mustrd.ttl
    ontology/shared/simple.ttl
"""
import re
import subprocess
import xml.etree.ElementTree as ET
import sys
from pathlib import Path

import pytest

from mustrd.cli import main
from mustrd.config import check_pytest_paths_unique, find_config_files

CONFIG = """@prefix : <https://mustrd.org/mustrdTest/> .
@prefix triplestore: <https://mustrd.org/triplestore/> .

:{name} a :MustrdTest ;
    :hasSpecPath "../specs" ;
    :hasDataPath "../../shared" ;
    :hasPytestPath "{pytest_path}" ;
    :filterOnTripleStore triplestore:RdfLib .
"""

SPEC = """@prefix must: <https://mustrd.org/model/> .
@prefix ex:   <https://example.org/> .

ex:{name} a must:TestSpec ;
    must:given [ a must:FileDataset ; must:file "simple.ttl" ] ;
    must:when  [ a must:TextSparqlSource ;
                 must:queryText "PREFIX ex: <https://example.org/> SELECT ?v WHERE {{ ?s ex:value ?v }}" ;
                 must:queryType must:SelectSparql ] ;
    must:then  [ a must:TableDataset ;
                 must:hasRow [ must:hasBinding [ must:variable "v" ;
                                                 must:boundValue "one" ] ] ] .
"""

DATA = """@prefix ex: <https://example.org/> .
ex:s1 ex:value "one" .
"""


def domain(root: Path, name: str, pytest_path: str = None) -> Path:
    d = root / "ontology" / name
    (d / "specs").mkdir(parents=True)
    (d / "tests").mkdir()
    (d / "tests" / "mustrdconfig.ttl").write_text(
        CONFIG.format(name=name, pytest_path=pytest_path or name), encoding="utf-8")
    (d / "specs" / f"{name}.mustrd.ttl").write_text(SPEC.format(name=name), encoding="utf-8")
    return d / "tests" / "mustrdconfig.ttl"


@pytest.fixture
def suite(tmp_path):
    (tmp_path / "ontology" / "shared").mkdir(parents=True)
    (tmp_path / "ontology" / "shared" / "simple.ttl").write_text(DATA)
    configs = [domain(tmp_path, "finance"), domain(tmp_path, "claims")]
    return tmp_path, configs


GLOB = "ontology/*/tests/mustrdconfig.ttl"


def test_a_directory_finds_each_domain_config(suite):
    root, configs = suite
    # Data and spec files sit in the same tree and are not configs.
    assert sorted(find_config_files([root])) == sorted(configs)


def test_files_and_directories_mix_without_duplicates(suite):
    root, configs = suite
    found = find_config_files([configs[0], root])
    assert sorted(found) == sorted(configs)


def test_a_directory_with_no_config_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="No mustrdTest:MustrdTest config"):
        find_config_files([tmp_path])


def test_a_glob_finds_each_domain_config(suite, monkeypatch):
    root, configs = suite
    monkeypatch.chdir(root)
    assert sorted(p.resolve() for p in find_config_files([GLOB])) == sorted(configs)
    assert len(find_config_files(["**/mustrdconfig.ttl"])) == 2


def test_a_glob_that_matches_nothing_is_an_error(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="No config file matches"):
        find_config_files(["ontology/*/tests/mustrdconfig.ttl"])


def test_a_file_that_is_not_a_config_is_an_error(tmp_path):
    ini = tmp_path / "pytest.ini"
    ini.write_text("[pytest]\naddopts = -v --mustrd\n")
    with pytest.raises(ValueError, match="pytest.ini is not a mustrd config: it could not be read as RDF"):
        find_config_files([ini])
    data = tmp_path / "data.ttl"
    data.write_text("<https://e.org/s> <https://e.org/p> <https://e.org/o> .\n")
    with pytest.raises(ValueError, match="data.ttl is not a mustrd config: it declares no mustrdTest:MustrdTest"):
        find_config_files([data])


def test_a_missing_path_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="No such config"):
        find_config_files([tmp_path / "nope.ttl"])


def test_two_files_sharing_a_pytest_path_is_an_error(suite):
    root, configs = suite
    clash = domain(root, "policy", pytest_path="finance")
    with pytest.raises(ValueError, match="'finance'"):
        check_pytest_paths_unique(configs + [clash])


def test_cli_runs_every_domain(suite, capsys):
    root, _ = suite
    assert main(["report", "--config", str(root)]) == 0
    assert "2 passed, 0 not passed (2 specs)" in capsys.readouterr().out


def test_cli_takes_config_more_than_once(suite, capsys):
    _, configs = suite
    args = ["report"] + [a for c in configs for a in ("--config", str(c))]
    assert main(args) == 0
    assert "2 passed" in capsys.readouterr().out


def test_cli_takes_a_list_after_one_flag(suite, capsys):
    # What the shell hands over for --config ontology/*/tests/mustrdconfig.ttl
    _, configs = suite
    assert main(["report", "--config", *map(str, configs)]) == 0
    assert "2 passed" in capsys.readouterr().out


def test_cli_expands_a_quoted_glob(suite, capsys, monkeypatch):
    root, _ = suite
    monkeypatch.chdir(root)
    assert main(["report", "--config", GLOB]) == 0
    assert "2 passed" in capsys.readouterr().out


def test_cli_reports_a_pytest_path_clash(suite):
    root, _ = suite
    domain(root, "policy", pytest_path="finance")
    with pytest.raises(SystemExit, match="(?s)mustrd: .*'finance'"):
        main(["report", "--config", str(root)])


def pytest_in(root: Path, *args):
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "--mustrd", *args],
        cwd=root, capture_output=True, text=True)


def test_pytest_runs_every_domain_from_a_directory(suite):
    root, _ = suite
    result = pytest_in(root, "--config", ".")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout


def test_pytest_takes_config_more_than_once(suite):
    root, _ = suite
    result = pytest_in(root, "--config", "ontology/finance/tests/mustrdconfig.ttl",
                       "--config", "ontology/claims/tests/mustrdconfig.ttl",
                       "--collect-only", "-q")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "finance.mustrd.ttl" in result.stdout
    assert "claims.mustrd.ttl" in result.stdout


def test_pytest_reports_a_pytest_path_clash(suite):
    root, _ = suite
    domain(root, "policy", pytest_path="finance")
    result = pytest_in(root, "--config", ".")
    assert result.returncode != 0
    assert "'finance'" in result.stderr


def test_pytest_takes_a_list_after_one_flag(suite):
    root, _ = suite
    result = pytest_in(root, "--config", "ontology/finance/tests/mustrdconfig.ttl",
                       "ontology/claims/tests/mustrdconfig.ttl")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout


def test_pytest_takes_a_shell_glob(suite):
    root, _ = suite
    result = subprocess.run(
        f"{sys.executable} -m pytest -p no:cacheprovider --mustrd --config {GLOB}",
        shell=True, cwd=root, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout


def test_pytest_expands_a_quoted_glob(suite):
    root, _ = suite
    result = pytest_in(root, "--config", GLOB)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout


def test_pytest_keeps_test_paths_after_config_equals(suite):
    root, configs = suite
    result = pytest_in(root, f"--config={configs[0]}", "ontology/finance", "--collect-only", "-q")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "finance.mustrd.ttl" in result.stdout
    assert "claims.mustrd.ttl" not in result.stdout


def test_pytest_reports_a_file_that_is_not_a_config(suite):
    # What CI used to pass, meaning pytest's own -c. A usage error, not a crash.
    root, _ = suite
    (root / "pytest.ini").write_text("[pytest]\n")
    result = pytest_in(root, "--config=pytest.ini")
    assert result.returncode == 4, result.stdout + result.stderr
    assert "pytest.ini is not a mustrd config" in result.stderr
    assert "INTERNALERROR" not in result.stdout + result.stderr


# --- a `{config}` placeholder: a report per config, plus `all` --------------------

ONTOLOGY = """@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix ex:  <https://example.org/> .
""" + "ex:{} a owl:DatatypeProperty .\n"

CQS = """@prefix cq: <https://mustrd.org/competencyQuestion/> .
@prefix ex: <https://example.org/> .
ex:claimsCq a cq:CompetencyQuestion ; cq:question "Which values are there?" ;
    cq:cqSpec ex:finance .
"""


@pytest.fixture
def fit_suite(suite):
    """finance declares two terms and its spec uses one; claims declares the used
    one, and has a CQ linking finance's spec."""
    root, configs = suite
    for config, terms in zip(configs, (["value", "unused"], ["value"])):
        (config.parent / "ontology.ttl").write_text(
            "".join(ONTOLOGY.format(t) for t in terms))
        name = config.parent.parent.name
        config.write_text(config.read_text()
                          + f':{name} :hasOntologyPath "ontology.ttl" .\n')
    (root / "ontology" / "claims" / "specs" / "cqs.mustrd.ttl").write_text(CQS)
    return root, configs


def label_colour(svg: Path):
    return ET.fromstring(svg.read_text()).find(".//svg:g/svg:rect", SVG).get("fill")


SVG = {"svg": "http://www.w3.org/2000/svg"}


def test_without_placeholder_one_report(fit_suite, capsys):
    root, _ = fit_suite
    out = root / "out"
    assert main(["report", "--config", str(root), "--md", str(out / "report.md"),
                 "--ontology-fit-badge", str(out / "fit.svg")]) == 0
    assert sorted(p.name for p in out.iterdir()) == ["fit.svg", "report.md"]
    assert label_colour(out / "fit.svg") == "#555"


def test_placeholder_writes_each_config_and_all(fit_suite, capsys):
    root, _ = fit_suite
    out = root / "out"
    assert main(["report", "--config", str(root), "--cq", "--term-coverage",
                 "--md", str(out / "{config}/report.md"),
                 "--ontology-fit-badge", str(out / "{config}/fit.svg")]) == 0
    # finance has no CQs, so no fit score and no badge.
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*.*")) == [
        f"{c}/{f}" for c in ("all", "claims") for f in ("fit.svg", "report.md")] + \
        ["finance/report.md"]
    # Only the pooled badge has the dark-blue label.
    assert label_colour(out / "all" / "fit.svg") == "#1e3a8a"
    assert label_colour(out / "claims" / "fit.svg") == "#555"
    printed = capsys.readouterr().out
    assert all(f"{c}: ontology fit: " in printed for c in ("claims", "all"))
    assert "finance: ontology fit: " not in printed
    assert f"wrote {out / 'all' / 'fit.svg'}" in printed


def test_each_config_has_its_own_specs_cqs_and_ontology(fit_suite, capsys):
    root, _ = fit_suite
    out = root / "out"
    main(["report", "--config", str(root), "--cq", "--term-coverage",
          "--md", str(out / "{config}.md")])
    finance, claims, pooled = ((out / f"{c}.md").read_text(encoding="utf-8")
                               for c in ("finance", "claims", "all"))
    # finance: one of its two terms used; claims: its one term; pooled: 1 of 2.
    assert "Overall: 1/2 terms" in finance
    assert "Overall: 1/1 terms" in claims
    assert "Overall: 1/2 terms" in pooled
    # The CQ is claims' own, and brings the finance spec it links.
    assert "Which values are there?" in claims and "Which values are there?" in pooled
    assert "Which values are there?" not in finance
    assert "missing test" not in claims and "finance.mustrd.ttl" in claims
    assert "claims.mustrd.ttl" not in finance


def test_static_coverage_per_config_writes_no_badges(fit_suite, capsys):
    root, _ = fit_suite
    out = root / "out"
    assert main(["coverage", "--config", str(root), "--md", str(out / "{config}.md"),
                 "--ontology-fit-badge", str(out / "{config}.svg")]) == 0
    assert sorted(p.name for p in out.iterdir()) == ["all.md", "claims.md", "finance.md"]
    assert "Overall: 1/2 terms" in (out / "finance.md").read_text(encoding="utf-8")


def test_a_config_named_all_is_an_error(suite):
    root, _ = suite
    domain(root, "policy", pytest_path="all")
    with pytest.raises(SystemExit, match="other than 'all'"):
        main(["report", "--config", str(root), "--viewer", "out/{config}/index.html"])
    # Without the placeholder, `all` is an ordinary name.
    assert main(["report", "--config", str(root)]) == 0


def test_pytest_writes_each_config_and_all(fit_suite):
    root, _ = fit_suite
    result = pytest_in(root, "--config", GLOB, "--ontology-fit-badge=out/{config}/fit.svg")
    assert result.returncode == 0, result.stdout + result.stderr
    # finance has no CQs, so no badge.
    assert sorted(p.parent.name for p in (root / "out").rglob("fit.svg")) == \
        ["all", "claims"]


CODE_SPEC = """import pytest


@pytest.fixture
def mustrd_spec_config():
    return "claims"


def test_value(mustrd_spec):
    mustrd_spec.cq("CQ-code", "Which values are in code?")
    mustrd_spec.given('<https://example.org/s> <https://example.org/value> "one" .')
    mustrd_spec.when("SELECT ?v WHERE { ?s <https://example.org/value> ?v }")
    mustrd_spec.then([("one",)])
"""


def test_a_spec_in_code_names_its_config(fit_suite):
    root, _ = fit_suite
    # Outside every spec path, so only the fixture puts it in claims.
    (root / "test_code.py").write_text(CODE_SPEC)
    result = pytest_in(root, "test_code.py", f"--config={GLOB}", "--cq",
                       "--md=out/{config}.md")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Which values are in code?" in (root / "out" / "claims.md").read_text(encoding="utf-8")
    assert "Which values are in code?" not in (root / "out" / "finance.md").read_text(encoding="utf-8")


def _two_configs_on_one_spec_path(root: Path):
    """finance, twice over its one spec path: `good` reads data that passes the
    spec, `bad` data that fails it — as two triple stores holding different data
    would."""
    (root / "ontology" / "bad-data").mkdir()
    (root / "ontology" / "bad-data" / "simple.ttl").write_text(
        DATA.replace('"one"', '"two"'))
    config = root / "ontology" / "finance" / "tests" / "mustrdconfig.ttl"
    config.write_text(CONFIG.format(name="good", pytest_path="good") + "\n"
                      + CONFIG.format(name="bad", pytest_path="bad")
                      .replace("../../shared", "../../bad-data")
                      .split("\n", 2)[2])     # one file: the prefixes once
    return config


def test_configs_sharing_a_spec_path_keep_their_own_results(suite):
    root, _ = suite
    config = _two_configs_on_one_spec_path(root)
    out = root / "out"
    assert main(["report", "--config", str(config), "--md", str(out / "{config}.md"),
                 "--results-rdf", str(out / "{config}.ttl")]) == 1
    from rdflib import Graph
    from mustrd.namespace import COV
    for name, outcome in (("good", COV.Passed), ("bad", COV.Failed)):
        g = Graph().parse(out / f"{name}.ttl")
        assert set(g.objects(None, COV.resultOutcome)) == {outcome}, name
    # The pooled report holds both.
    g = Graph().parse(out / "all.ttl")
    assert set(g.objects(None, COV.resultOutcome)) == {COV.Passed, COV.Failed}


def test_pytest_configs_sharing_a_spec_path_keep_their_own_results(suite):
    root, _ = suite
    config = _two_configs_on_one_spec_path(root)
    result = pytest_in(root, f"--config={config}", "--results-rdf=out/{config}.ttl")
    assert "1 failed, 1 passed" in result.stdout, result.stdout + result.stderr
    from rdflib import Graph
    from mustrd.namespace import COV
    for name, outcome in (("good", COV.Passed), ("bad", COV.Failed)):
        g = Graph().parse(root / "out" / f"{name}.ttl")
        assert set(g.objects(None, COV.resultOutcome)) == {outcome}, name


def test_the_config_a_spec_in_code_names_wins_over_its_folder(fit_suite):
    root, _ = fit_suite
    # Under finance's spec path, but it names claims: it counts for claims only.
    code = root / "ontology" / "finance" / "specs" / "test_code.py"
    code.write_text(CODE_SPEC)
    result = pytest_in(root, str(code), f"--config={GLOB}", "--cq",
                       "--md=out/{config}.md", "--results-rdf=out/{config}.ttl")
    assert result.returncode == 0, result.stdout + result.stderr
    out = root / "out"
    assert "Which values are in code?" in (out / "claims.md").read_text(encoding="utf-8")
    assert "Which values are in code?" not in (out / "finance.md").read_text(encoding="utf-8")
    assert "test_value" in (out / "claims.ttl").read_text(encoding="utf-8")
    # finance ran nothing, so it has no results graph at all.
    assert not (out / "finance.ttl").exists()


@pytest.mark.parametrize("pytest_path, problem", [
    ("All", "share a folder with 'all'"),           # one folder on macOS and Windows
    ("./all", "share a folder with 'all'"),
    ("all/", "share a folder with 'all'"),
    ("ALL/x", "share a folder with 'all'"),
    ("../../escape", "has a '..'"),
    ("a/../../b", "has a '..'"),
    ("/tmp/escape", "absolute path"),
    ("C:/escape", "absolute path"),
    ("all.", "ending in a dot or space"),            # Windows drops the dot: `all`
    ("all ", "ending in a dot or space"),
    ("x/y./z", "ending in a dot or space")])
def test_a_config_name_that_leaves_its_folder_is_an_error(suite, pytest_path, problem):
    root, _ = suite
    domain(root, "policy", pytest_path=pytest_path)
    with pytest.raises(SystemExit, match=re.escape(problem)):
        main(["report", "--config", str(root), "--md", str(root / "out/{config}/r.md")])
    assert not (root / "out").exists()


def test_a_nested_config_name_is_fine(suite):
    root, _ = suite
    domain(root, "policy", pytest_path="col1/test1/rdflib")
    assert main(["report", "--config", str(root), "--md", str(root / "out/{config}/r.md")]) == 0
    assert (root / "out" / "col1" / "test1" / "rdflib" / "r.md").exists()


def test_cli_ontology_reaches_a_config_with_none_of_its_own(suite, capsys):
    root, _ = suite     # neither config has a :hasOntologyPath
    ontology = root / "ontology.ttl"
    ontology.write_text("".join(ONTOLOGY.format(t) for t in ("value", "unused")))
    out = root / "out"
    assert main(["report", "--config", str(root), "--ontology", str(ontology),
                 "--term-coverage", "--md", str(out / "{config}.md")]) == 0
    for name in ("finance", "claims", "all"):
        assert "Overall: 1/2 terms" in (out / f"{name}.md").read_text(encoding="utf-8"), name


@pytest.mark.parametrize("pytest_path, clash", [("Finance", "finance"), ("./claims", "claims"),
                                                ("claims//", "claims")])
def test_two_config_names_on_one_folder_are_an_error(suite, pytest_path, clash):
    # One folder on macOS and Windows: one report would overwrite the other.
    root, _ = suite
    domain(root, "policy", pytest_path=pytest_path)
    with pytest.raises(SystemExit) as e:
        main(["report", "--config", str(root), "--md", str(root / "out/{config}/r.md")])
    assert f"'{pytest_path}'" in str(e.value) and f"'{clash}'" in str(e.value)
    assert "one folder" in str(e.value)


def test_a_fullwidth_all_is_another_name(suite):
    root, _ = suite
    domain(root, "policy", pytest_path="ａｌｌ")
    assert main(["report", "--config", str(root), "--md", str(root / "out/{config}/r.md")]) == 0
    assert (root / "out" / "ａｌｌ" / "r.md").exists()


@pytest.mark.parametrize("args", [["test_code.py"], ["ontology/finance"]])
def test_pytest_writes_no_badge_when_paths_leave_a_config_out(fit_suite, args):
    # A path argument collects only the configs under it (none, for test_code.py),
    # so the other configs' specs never run: the fit would read low.
    root, _ = fit_suite
    (root / "test_code.py").write_text(CODE_SPEC)
    result = pytest_in(root, *args, f"--config={GLOB}", "--ontology-fit-badge=out/fit.svg")
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (root / "out" / "fit.svg").exists()
    assert "the run was partial (the path arguments leave out" in result.stdout
