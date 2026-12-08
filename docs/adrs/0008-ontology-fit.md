# ADR 0008: Ontology Fit

## Context
The coverage report has many numbers: term coverage by tests, by queries and by
competency questions, and the competency questions verified. A README badge needs one.
That one number should say how well the ontology matches its competency questions,
which are its requirements: does every term serve a question (lean), and is every
question answered (complete)?

## Decision
**Ontology fit** = √(term coverage by competency questions × competency questions
verified).

- Term coverage by competency questions measures lean. Competency questions verified
  measures complete: a question is verified when it has at least one linked test and
  all of them pass.
- The geometric mean, not the average, so neither side can hide the other: 100% and
  0% average to 50%, but their fit is 0.
- "Ontology fit" names what the score is about: the match between an ontology and
  its requirements.

mustrd calculates it during the run and stores it in the coverage graph, with the
share of questions verified (`cov:ontologyFit`, `cov:competencyQuestionsVerified`).

## Consequences
- Static coverage (`mustrd coverage`, `--coverage-only`) runs no specs, so it writes
  neither figure.
- Duplicate competency questions count as not verified, as in the HTML report.
