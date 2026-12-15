# Source-bound scientific diagrams · v3.0.0

A relocatable, text-only Skill for apparatus_and_technical_route. It reads actual
research files, makes a source-bound JSON IR, creates or patches editable SVG,
and verifies genuine PDF/PNG exports. Scientific interpretation belongs to the
Agent; deterministic tools handle geometry, file checks and change tracking.

## Install and run

Keep this directory intact. Harbor authors submit its contents as
`/app/submission/`; Harbor installs them at `/skills/weekly-skill`. The local
Windows directory named submission contains the same tree. Python 3.10+ is the
supported syntax baseline. Nothing uses the author's home directory or credentials.
All six commands support `--help`; operational logs are JSON on stdout.
Exit 0 means the requested mechanical stage finished, not a scientific pass;
exit 2 means an error or failed export QA. Inspect JSON reports and partial files.

Start at [SKILL.md](SKILL.md), or execute the
[illustrative example](examples/minimal_example_usage.md). No installation
commands or downloads run automatically. Probe the evaluation machine every time.

## Dependency and backend policy

| Capability | Dependencies | Failure behavior |
|---|---|---|
| JSON/XML, graph checks, new SVG, exact-span SVG patches | Python standard library | Retain partial JSON and report invalid/missing source |
| Full Draft 2020-12 schema validation | jsonschema (optional) | Bundled recursive schema subset; engine recorded |
| Source PDF text verification | PyMuPDF (`fitz`) | Citation unverified; use inspected OCR transcript with original page link |
| Source xlsx/xlsm | openpyxl | Explicit unsupported input, no silent conversion |
| Charts and strict primitive renderer | Matplotlib, numpy, font with all actual glyphs | Editable SVG may remain; no claimed preview |
| General SVG export | Inkscape / rsvg-convert / CairoSVG / WeasyPrint + PyMuPDF | Tries installed alternatives; rejects unsupported subset features |
| PNG content, dimensions and DPI audit | Pillow | Cannot certify preview; status partial |
| Vector PDF, font embedding and render probe | PyMuPDF | Unknown check recorded; independent PDF-tool check required |
| Font glyph coverage | Matplotlib FreeType or fontconfig charset | Unknown coverage blocks export certification |

Discovery records tool paths, versions, resources.yaml and available fonts.
Importability does not prove a renderer works (e.g. Cairo DLL failure): exports
test each backend and record failures. No external dependency is silently assumed.
The fallback chain improves availability; arbitrary machines cannot be guaranteed
100% rendering success without a suitable installed backend and font.

## Interfaces

| Script | Main input | Main output |
|---|---|---|
| env_probe.py | optional --resources | env_capabilities.json |
| ir_validator.py | IR + --source-root | validation and file/location/quote/hash provenance |
| svg_compiler.py | valid IR | seven-layer SVG, layout.json, provenance.json |
| chart_builder.py | IR --binding ID | chart.svg/pdf/png, exact row/column data_mapping.json |
| source_patch_editor.py | original.svg patch.json | edited.svg, byte-span change_log.json |
| export_and_audit.py | SVG + optional case/IR/native fields | vector PDF, >=300 DPI PNG, export_audit.json, result.json |

`common.py` and `integrity.py` support the six commands. Sources resolve from the
explicit source root; chart row ranges are inclusive 1-based data rows, excluding
the header. IR box coordinates use viewBox units (px at 96 dpi), even when the
physical canvas is in millimeters. Auto growth changes canvas size and is reported;
set allow_canvas_growth=false if the workorder fixes dimensions, then repair
overflow instead of quietly resizing. A strict-size layout may need explicit boxes.

Each semantic element has source_ref and stable IDs. Default layouts are graph
bands/orthogonal routing; phase membership and explicit dependencies construct
roadmaps; parent containers express compartments; source-based arrow/bar markers
express activation/inhibition. Insets are schematic detail symbols only. Colors
use an Okabe-Ito-inspired palette with redundant line encodings; neither Nature nor
Science has certified this library. Text wrapping is a mixed-width estimate;
rendered visual review is required.

## Building and checking a figure

The v1 illustrated card layout is the default for apparatus, flows and steps.
Set meta.layout to cards or symbols for a preferred first candidate. Compartment
and phase layouts use dedicated lanes. If geometry fails the compiler tries
alternative spacing and retains the best complete SVG for inspection. A layout
with unresolved audit errors remains partial. Fixed physical dimensions use
a scaled viewBox, so inspect label size after export.

The optional source_inventory is an array of records. Each has kind (entity,
relation, stage or binding), id, a separate source_ref and expect containing
the exact factual fields to compare. For instance a relation may specify
`{"from":"feed","to":"inlet","direction":"forward","marker":"arrow"}`.
Read these facts from the source independently. A missing expected item is
an error. Other unlisted claims need review. Names can be translated with
source_term. The validator protects explicit direction and polarity while
unrecognized phrasing is flagged for a reader. No automatic check can
establish that the source inventory itself is complete.

For a single binding expect chart.svg, chart.pdf, chart.png and data_mapping.json.
Multiple bindings use chart_ID.* and chart_ID.mapping.json when selected by ID.
Use chart_builder.py --panels or --build without a binding to produce panels.*
and panels.mapping.json together. Provide the physical dimensions of the full
figure. Set title and series_labels per panel. Supported chart_type values are
line, scatter, bar, box, heatmap and combo. A combo needs bar_columns and at
least one line series. Boxplots use raw observations grouped by x, 1.5 IQR
whiskers and visible outliers. Heatmaps use y columns as rows and x as ticks.
For supplied symmetric errors map each y column to its error column in
error_columns, declare matching units and state error_kind. Use display_units
to request a supported conversion, e.g. {"time_s":"min","signal_mV":"V"}.
Every source column keeps its original unit in units. Unsupported conversions fail.

Source edits retain unmodified spans and apply inline CSS precedence. For
complex CSS verify the rendered effect. Supply each operation's region in root
viewBox coordinates. The audit records changed pixels inside and outside the
regions and flags no visible change. Check the rendered target yourself.
Use --finalize after actually inspecting the output. The program compares
the source and artifact hashes itself. --review-evidence records the inspection
and --warnings-checked confirms that flagged items were examined. A review
JSON via --review is also supported. Contract-specific fields take priority.
Empty source and artifact array placeholders are populated from actual files.
Inspect delivery_checks.json for open issues. It remains separate from the native
contract even when additionalProperties is false.

## Integrity and scope

Primary material overrides inferred topic labels. Quotations are checked at their
declared page/line/cell/pointer and hashes record versions. Presence of a phrase
does not establish its scientific meaning. Do not claim data fitting, significance,
experimental validity or journal-format adaptation. Charts support the types above and task-authorized none/mean/sum; unsupported chart features require
an actual source-reading script in the case work directory, not hand-entered data.

SVG source edits preserve exact bytes outside declared target spans. They do not
guarantee that changing text leaves its rendered width unchanged; inspect both
the original and edited renders. Unsupported active content, external resources,
non-UTF-8 source or rich-text parent replacements are rejected. Generic source
editing does not force a new layer structure. SVG can be edited in Inkscape,
Illustrator and SVG-capable editors; Draw.io import may retain SVG as an image
rather than convert it to individually editable native diagram objects.

Partial checkpoints never fabricate native result fields. A final completed state
requires filled contract fields, verified exports/sources, no unresolved issues,
and an honest visual/source review record. Machine checks cannot replace that
review. Synthetic local tests are neither platform cases nor benchmark scores.

## Sharing and maintenance

Maintainer: repository contributors. Version: 3.0.0. Review changes to the schema
and scripts together and rerun example plus source-edit/chart/failure tests.
Only text resources belong in this submission tree: at most 50 files, 500KB each,
2MB total; this implementation targets fewer than 20. Test artifacts and archives
belong outside the tree. The public work repository is
[Quanta-Byte/equipment-technology](https://github.com/Quanta-Byte/equipment-technology).
GITHUB_URL.txt identifies this repository and the root SKILL.md. Verify public
access to the actual files before claiming the +5 link credit; publication alone
does not establish a platform score or bonus award.
