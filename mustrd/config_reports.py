"""One report per config.

A `{config}` placeholder in an output path (`--viewer 'build/{config}/index.html'`)
writes a report for each config, named by its :hasPytestPath, plus the pooled report
over all configs as `all`. Without it, there is one pooled report, as before.
"""
import logging
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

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


def config_scopes(config_files) -> dict:
    """{name: (spec paths, ontology paths)} for each config. Raises ValueError for a
    config with no :hasPytestPath, or one named `all`."""
    # MustrdTests in one file may share a pytest path: their paths are pooled.
    scopes = defaultdict(lambda: ([], []))
    for config_file in config_files:
        for test_config in parse_config(config_file):
            name = test_config.pytest_path
            if name in (None, ALL):
                raise ValueError(
                    f"{config_file}: a {{config}} report needs a mustrdTest:hasPytestPath "
                    f"to name it, other than '{ALL}' (the report over all configs).")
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
    return replace(opts, **paths, ontology_paths=tuple(ontology_paths),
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
        # A spec in code that names this config brings its file, so the file's
        # tests and competency questions count here too.
        spec_paths = spec_paths + [s["source_file"] for s in all_specs
                                   if s.get("config") == name]
        cqs = [c for c in cq_defs if _inside(c["source_file"], spec_paths)]
        # A config's CQs bring the specs they link, also from other configs, so the
        # report does not show their tests as missing.
        linked = {s["uri"] for c in cqs for s in c["specs"]}

        def mine(path, uri):
            return _inside(path, spec_paths) or uri in linked
        produce_report(
            [s for s in all_specs if mine(s.get("source_file"), s.get("uri"))],
            cqs,
            [t for t in test_results if _inside(t.source_file, spec_paths)],
            last_is_mustrd, config_opts,
            run_results=[r for r in run_results or [] if mine(r.source_file, r.spec_uri)],
            # The fit line says which config it is for.
            line_writer=lambda line: line_writer(f"{name}: {line}"))
    # The pooled fit line is named too, when there are per-config ones.
    pooled_writer = (lambda line: line_writer(f"{ALL}: {line}")) if configs else line_writer
    return produce_report(all_specs, cq_defs, test_results, last_is_mustrd, pooled,
                          terminal_writer=terminal_writer, run_results=run_results,
                          line_writer=pooled_writer)
