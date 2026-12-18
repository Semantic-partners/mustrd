"""One report per config.

A `{config}` placeholder in an output path (`--viewer 'build/{config}/index.html'`)
writes a report for each config, named by its :hasPytestPath, plus the pooled report
over all configs as `all`. Without it, there is one pooled report, as before.
"""
import logging
import re
from collections import defaultdict
from dataclasses import replace
from pathlib import Path, PurePosixPath, PureWindowsPath

from mustrd.config import parse_config
from mustrd.reporting import VIEWER_TITLE, produce_report

logger = logging.getLogger(__name__)

ALL = "all"                     # the name of the pooled report
ALL_TITLE = "All ontologies"    # its viewer title

# The output path options that may take `{config}`.
OUTPUT_PATHS = ("md_path", "term_coverage_rdf", "term_coverage_jsonld", "results_rdf",
                "results_jsonld", "viewer", "fit_badge")


def per_config(opts) -> bool:
    """Whether an output path takes `{config}`."""
    return any("{config}" in (getattr(opts, name) or "") for name in OUTPUT_PATHS)


def _parts(name):
    """The folders `name` names, without empty and `.` components."""
    return [p for p in re.split(r"[/\\]", name) if p not in ("", ".")]


def _folder_key(name):
    """The folder `name` lands on where case does not count (macOS, Windows):
    `Finance`, `./finance` and `finance/` are one folder."""
    return "/".join(_parts(name)).casefold()


def _name_problem(name):
    """Why `name` cannot name a report folder, or None. It goes into output paths,
    so it must stay under them and must not land on the pooled report: no absolute
    path, no `..`, no folder ending in a dot or space (Windows drops them, so
    `all.` is `all`), and no first folder `all` in any case (`All`, `./all`,
    `all/`), since macOS and Windows file systems do not tell `All` from `all`."""
    if name is None:
        return "a {config} report needs a mustrdTest:hasPytestPath to name it"
    if PurePosixPath(name).anchor or PureWindowsPath(name).anchor:
        return f"'{name}' is an absolute path; a {{config}} name must stay under the output path"
    parts = _parts(name)
    if ".." in parts:
        return f"'{name}' has a '..'; a {{config}} name must stay under the output path"
    if not parts:
        return f"'{name}' names no folder"
    if any(p.endswith((".", " ")) for p in parts):
        return (f"'{name}' has a folder ending in a dot or space, which Windows "
                f"drops; a {{config}} name must not")
    if parts[0].casefold() == ALL:
        return (f"'{name}' would share a folder with '{ALL}' (the report over all "
                f"configs); give it another mustrdTest:hasPytestPath, other than '{ALL}'")
    return None


def config_scopes(config_files) -> dict:
    """{name: (spec paths, ontology paths)} for each config. Raises ValueError for a
    config whose :hasPytestPath cannot name a report (see _name_problem)."""
    # MustrdTests in one file may share a pytest path: their paths are pooled.
    scopes = defaultdict(lambda: ([], []))
    folders = {}    # _folder_key -> (name, config file) that first took it
    for config_file in config_files:
        for test_config in parse_config(config_file):
            name = test_config.pytest_path
            problem = _name_problem(name)
            if problem:
                raise ValueError(f"{config_file}: {problem}.")
            other, other_file = folders.setdefault(_folder_key(name), (name, config_file))
            if other != name:
                raise ValueError(
                    f"{config_file}: '{name}' and '{other}' ({other_file}) write their "
                    f"{{config}} reports to one folder where case does not count "
                    f"(macOS, Windows); give one of them another mustrdTest:hasPytestPath.")
            spec_paths, ontology_paths = scopes[name]
            spec_paths.append(test_config.spec_path)
            ontology_paths.extend(test_config.ontology_paths)
    return dict(scopes)


def check_names(opts, config_files):
    """With `{config}`, raise ValueError when a config cannot be named, before any
    spec runs."""
    if per_config(opts):
        config_scopes(config_files)


def _config_options(opts, name, ontology_paths):
    """`opts` for one report: `{config}` filled in, its own ontology and title."""
    paths = {a: getattr(opts, a).replace("{config}", name)
             for a in OUTPUT_PATHS if getattr(opts, a)}
    # A title the user set gets the name; the default title becomes the name.
    if opts.viewer_title != VIEWER_TITLE:
        title = f"{opts.viewer_title} ({name})"
    else:
        title = ALL_TITLE if name == ALL else name
    # A config with no ontology of its own takes --ontology's, if it was given.
    return replace(opts, **paths,
                   ontology_paths=tuple(ontology_paths) or opts.cli_ontology_paths,
                   viewer_title=title, overall=name == ALL)


def report_runs(opts, config_files):
    """The reports to write, as (name, opts, spec paths), the pooled one last."""
    if not per_config(opts):
        return [(None, opts, None)]
    runs = [(name, _config_options(opts, name, ontology_paths), spec_paths)
            for name, (spec_paths, ontology_paths) in config_scopes(config_files).items()]
    return runs + [(ALL, _config_options(opts, ALL, opts.ontology_paths), None)]


def _inside(path, spec_paths):
    """Whether a file lies under one of the spec paths."""
    return bool(path) and any(Path(path).resolve().is_relative_to(Path(p).resolve())
                              for p in spec_paths)


def _belongs(config, path, name, spec_paths):
    """Whether a spec, result or competency question counts towards config `name`.
    The config it carries decides: the one that ran it, or the one a spec in code
    names. Two configs may share a spec path (one per triple store, say), so the
    file alone cannot tell their results apart. Only what carries no config falls
    back to where its file lies."""
    return config == name if config else _inside(path, spec_paths)


def _scoped(name, spec_paths, all_specs, cq_defs, test_results, run_results):
    """(specs, cq defs, test results, run results) for one config's report."""
    specs = [s for s in all_specs
             if _belongs(s.get("config"), s.get("source_file"), name, spec_paths)]
    own = {s["uri"]: s for s in specs if s.get("uri")}
    cqs = [c for c in cq_defs
           if _belongs(c.get("config"), c.get("source_file"), name, spec_paths)]
    # A CQ's linked specs were resolved over the whole run, where a spec two
    # configs share is whichever ran last: link this config's own run instead.
    cqs = [{**c, "specs": [own.get(s.get("uri"), s) for s in c["specs"]]} for c in cqs]
    # A config's CQs bring the specs they link from other configs, so the report
    # does not show their tests as missing.
    linked = {s["uri"]: s for c in cqs for s in c["specs"]
              if s.get("uri") and s["uri"] not in own}
    specs += [s for s in all_specs if s.get("uri") in linked and s is linked[s["uri"]]]
    tests = [t for t in test_results
             if _belongs(getattr(t, "config", None), t.source_file, name, spec_paths)]
    runs = [r for r in run_results
            if _belongs(r.config, r.source_file, name, spec_paths)
            or (r.spec_uri in linked and r.config == linked[r.spec_uri].get("config"))]
    return specs, cqs, tests, runs


def produce_reports(all_specs, cq_defs, test_results, last_is_mustrd, opts,
                    config_files, terminal_writer=None, run_results=None,
                    line_writer=print):
    """produce_report for each config, then for the pooled one, which alone goes to
    the terminal. Returns what the pooled produce_report returns."""
    *configs, (_, pooled, _) = report_runs(opts, config_files)
    names = [name for name, _, _ in configs]
    for s in all_specs:
        if configs and s.get("config") and s["config"] not in names:
            logger.error(f"{s['name']}: mustrd_spec_config '{s['config']}' is not a config; "
                         f"known: {', '.join(names)}")
    for name, config_opts, spec_paths in configs:
        specs, cqs, tests, runs = _scoped(name, spec_paths, all_specs, cq_defs,
                                          test_results, run_results or [])
        produce_report(
            specs, cqs, tests, last_is_mustrd, config_opts, run_results=runs,
            # The fit line says which config it is for.
            line_writer=lambda line: line_writer(f"{name}: {line}"))
    # The pooled fit line is named too, when there are per-config ones.
    pooled_writer = (lambda line: line_writer(f"{ALL}: {line}")) if configs else line_writer
    return produce_report(all_specs, cq_defs, test_results, last_is_mustrd, pooled,
                          terminal_writer=terminal_writer, run_results=run_results,
                          line_writer=pooled_writer)
