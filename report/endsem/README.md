# End-semester PS-II report (LaTeX)

Structure mirrors the mid-semester report: cover and information page, abstract, acknowledgements,
contents and lists, six chapters, appendices, references.

```
main.tex                 entry point (preamble + \input of every part)
chapters/00_cover.tex    title page and Practice School information page
chapters/00_abstract.tex, 00_ack.tex
chapters/01_introduction.tex ... 06_recommendations.tex
chapters/A_vocabulary.tex, B_reproduce.tex, C_timeline.tex
chapters/references.tex  bibliography (thebibliography, no BibTeX needed)
figures/                 empty; add screenshots here (see below)
```

## Build

Overleaf: upload this folder as a zip, set the main document to `main.tex`.
Local: `pdflatex main.tex` twice (contents and cross-references need two passes).

Uses only standard packages (geometry, amsmath, booktabs, longtable, tikz, hyperref, fancyhdr, lmodern).
This file set was written but **not compiled** on the machine that produced it (no LaTeX installed there);
if a compile error appears, send the first error line.

## Fill in before submitting

- `chapters/00_cover.tex`: month/year and the date of submission (marked in square brackets).
- `chapters/00_ack.tex`: check the names and add anyone else.
- `chapters/references.tex`: the CISLR entry is marked "check" - confirm authors, title, venue.
  Confirm the other entries against the sources before submission.
- Sections 4.8 (coverage) and 4.10 (lecture) quote numbers measured in this project (see the changelog); re-run
  `offline/tools/coverage.py` on the 61-sign library if you want a current coverage figure.

## Suggested figures (not included; add with `\includegraphics`)

1. A screenshot of the Signs tab with the avatar signing.
2. The Studio sign page showing the Clips / Motion / Live progress.
3. The Lecture tab with the transcript and sign tags.
