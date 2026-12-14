---
name: source-bound-scientific-diagrams
description: Create or precisely edit experimental apparatus, process flows, research roadmaps, biological mechanisms and source-data charts from actual scientific files. Deliver editable SVG, rendered PDF/PNG and element-level provenance for apparatus_and_technical_route tasks.
---

# Source-bound scientific diagrams

Read the actual workorder and sources before drawing. The deliverable is an accurate,
editable scientific figure, not a prose plan. Use scripts for mechanical work and
your scientific reading for meaning. Never substitute the illustrative example for
a real case. Tools make no network/model API calls and never install dependencies
automatically. Do not invent unreported connections, values, machinery,
biological pathways, statistics or software state.

## Recommended v2 workflow

Read the actual workorder first. Use the command below once the IR and native
fields are ready. It checkpoints result.json, validates sources, builds the
figure, renders and audits it. The individual commands below are for diagnosis.

```bash
SKILL=/skills/weekly-skill
python -B "$SKILL/scripts/export_and_audit.py" --build \
  --case /input/case.json --ir /app/work/diagram_ir.json --source-root /input \
  --result-fields /app/work/result_fields.json --out-dir /app/output
```

For source_edit append `--original /input/original.svg --patch /app/work/patch.json`
using the actual original filename. For data_chart all bindings share one panel
figure by default. Use `--binding ID` for separate files. If the contract is
only in task.md, pass the transcribed `--contract` on every invocation.

After inspecting the PNG, independently rendered PDF and relevant source pages,
copy `svg_sha256` from export_audit.json into review.json together with the review
fields below. Repeat the same command with `--review /app/work/review.json` and
the updated native fields. Check delivery_checks.json for outstanding issues and
validate the exact written result.json against the original contract. A successful
render can still have a partial result. Each case needs its own clean output folder.

## Runtime and first checkpoint

The platform installs this folder at `/skills/weekly-skill`; locate it from this
file or the real tool path. In shell examples set `SKILL` to that installed folder.
Scripts use `Path(__file__).resolve().parent` for all bundled resources; do not
copy scripts away from their resources. Input is `/input/case.json`, `task.md`
and the files those documents actually specify. Work in `/app/work`; deliver under
`/app/output`. Inspect `environment/resources.yaml` if present, including tool
paths and usage conditions. Its absence is a recorded limitation, not evidence
that an untested tool exists.

1. Read case.json, the complete task.md and its **original output_contract**.
   List actual files and inspect the primary material (PDF pages/figures as well
   as extracted text, existing SVG, CSV/Excel data and metadata). Wrong domain
   labels never override the original files. For biological figure03 workorders,
   inspect the specified primary biological source and the original panel. Do
   not infer a mechanism from an equipment-oriented filename.
2. Run `python "$SKILL/scripts/env_probe.py" --out /app/work/env_capabilities.json`.
   If resources.yaml is elsewhere, pass `--resources /actual/path/resources.yaml`.
   Probe is discovery; successful rendering is separately tested during export.
   If a confirmed installed executable is outside PATH, prepend its actual listed
   directory to PATH for the invocation; a resource label alone proves nothing.
3. Create `/app/work/result_fields.json` containing **all native contract fields**,
   initially null where facts are unknown. If the contract is only in task.md,
   transcribe it without renaming fields to `/app/work/output_contract.json`.
   It may be a JSON Schema or a field-name list; use the original schema when
   available. Never replace the native schema with a convenient generic schema.
4. Write the partial checkpoint now:

```bash
python "$SKILL/scripts/export_and_audit.py" --initialize \
  --case /input/case.json --out-dir /app/output \
  --result-fields /app/work/result_fields.json
```

Use `--contract /app/work/output_contract.json` when transcribed. A checkpoint
does not assert that any artifact, source or export has been validated.

## Source-bound IR and mode selection

Write `/app/work/diagram_ir.json` following
[schemas/diagram_ir.schema.json](schemas/diagram_ir.schema.json). Inspect the
schema for field names instead of guessing. Keep all top-level arrays even if
empty. `source_ref` is `{file, location, quote}`: quote actual text at the specific
`lines:N-M`, `page:N`, `pages:N-M`, `json:/pointer`, `sheet:NAME!A1:C4` or
`document` location. File paths resolve relative to `--source-root`, default
`/input`. Source quotations must establish the actual relation, not just contain
its entity names. PDF OCR is a work file with a link to the original page; inspect
the rendered page before relying on OCR. Scanned PDF text extraction may fail;
record that limitation and use only verified OCR/visual evidence.

- Before drawing, record source facts independently from the proposed geometry.
  Put these in the optional top-level `source_inventory` array. Each record has
  `kind` (entity, relation, stage or binding), `id`, `source_ref`, and `expect`
  containing exact IR fields to check, e.g. `{"from":"R1","to":"P1","direction":"forward"}`.
  Include the full inventory of each listed kind so omissions and additions
  are detectable. Do not derive expectations from the completed SVG. Compare
  inventory coverage with quote coverage and inspect geometry.readback.
- Entities: use `source_term` for a literal source name if a label is translated.
  Set `allow_isolated:true` only for a deliberately unconnected source item.
  Distinguish V1/V2 and P1/P2; count is explicit or null. Give each
  real interface a unique port ID, side, role and offset (0..1). Parameters need
  their own value/unit/source_ref. Unknown parameters stay null with uncertainty.
- Relations: `from` is the evidenced origin and `to` the destination; direction
  is forward, bidirectional or undirected. Use explicit feedback_loop/loop for
  return edges and separate waste endpoints. Inhibition is `marker: bar`,
  activation `marker: arrow`. Never silently reverse a connection to aid layout.
  Keep activation and inhibition markers at distinct graphical anchors in a
  conceptual mechanism; one can hide the other at a shared anchor. This never
  authorizes inventing an unreported physical port on experimental equipment.
- Stages: keep source numbering/location, parallel/loop semantics, objectives,
  inputs, outputs and dependencies. The compiler does not invent stage edges.
- `parent_id` + `container: true` represent membranes, cells or compartments.
  Give each containment relationship primary-source evidence in the entity
  reference. Cross-membrane connections remain explicit relations.
- Bind every legend encoding by `legend_id`, color_token, line_style and marker.
  Use optional entity symbol legends when they add meaning. Color is redundant
  with line style/labels; no palette alone is a journal-compliance guarantee.
- Explicit `box` coordinates are an optional repair control in SVG viewBox units,
  not a substitute for the initial graph layout. `insets` are editable schematic
  detail symbols, never an inferred physical cross-section.

```bash
python "$SKILL/scripts/ir_validator.py" /app/work/diagram_ir.json \
  --source-root /input --out /app/work/ir_validation.json
```

Stop mechanical compilation on errors. Resolve them from the original material;
when evidence is absent, remove unsupported claims and deliver the supported
portion with explicit uncertainty. A quote match is not scientific entailment.
Inspect counts, ports, units, source chronology and biological meaning yourself.

Choose the route that matches the workorder:

1. **New apparatus / flow / roadmap / mechanism**: run
   `python "$SKILL/scripts/svg_compiler.py" /app/work/diagram_ir.json --source-root /input --out /app/output/diagram.svg`.
   This writes seven semantic layers, stable element IDs, native editable text,
   provenance and layout coordinates. It uses topological bands, explicit phase
   bands, compartment boxes, port snapping and orthogonal obstacle-aware routes.
   Relations and condition labels always derive from IR. Inspect container bounds
   and loop routing; simplify or split panels if a figure is too dense.
2. **Real source-data chart**: read actual rows first; use `data_bindings` with
   exact file, worksheet/JSON pointer, columns, units and inclusive **data-row**
   range (header excluded). Run
   `python "$SKILL/scripts/chart_builder.py" /app/work/diagram_ir.json --binding B1 --source-root /input --out-dir /app/output`.
   It reads CSV/TSV/JSON or xlsx/xlsm, writes chart.svg/pdf/png and a mapping
   report including source hash, selected rows and plotted values. Mean/sum is
   allowed only if the task specifies it. It rejects missing/nonfinite values;
   do not impute or fabricate error bars. See README.md for unit conversions,
   chart types, panel names, uncertainty columns and source-row mappings.
   For unsupported chart types, author
   a small case-specific script in `/app/work` using the verified source data,
   preserve its code, and audit its real editable outputs.
3. **Source-preserving edit**: inspect source element IDs and presentation first.
   Write `/app/work/patch.json` with `operations`: each has `op`, `target_id`,
   `source_ref`, `reason`; set_text adds value, set_attr adds attribute/value,
   add_child adds xml, delete removes the selected element. Supply a `region`
   [x,y,width,height] in root viewBox units for each expected change, allowing
   for stroke width and both old and new text bounds. Inspect edit_diff for
   unchanged targets and differences outside the approved regions. Example operation:
   `{"op":"set_text","target_id":"label1","value":"25 °C","reason":"correct value from source","source_ref":{"file":"method.txt","location":"line:2","quote":"25 °C"}}`.
   Run `python "$SKILL/scripts/source_patch_editor.py" /input/original.svg /app/work/patch.json --source-root /input --out /app/output/edited.svg`.
   The tool preserves every byte outside each targeted span; it refuses missing
   IDs, duplicate IDs, active/external content, non-UTF-8 source, root deletion
   and ID mutation. Patch individual tspans for rich text. Do not regenerate an
   existing figure with the compiler; that would destroy its original structure.
   For other editable formats, use only a verified installed native tool, preserve
   the original, and report unsupported portions honestly.

## Render, audit, inspect, repair

Export early, then improve one targeted pass:

```bash
python "$SKILL/scripts/export_and_audit.py" /app/output/diagram.svg \
  --case /input/case.json --ir /app/work/diagram_ir.json \
  --result-fields /app/work/result_fields.json --out-dir /app/output --dpi 300
```

For charts use `chart.svg --layer-policy chart --existing-exports`; for patched
sources use `edited.svg --layer-policy source`. Source/Matplotlib chart group
structure is preserved rather than forcing compiler layers onto existing SVG.
Optional `--source-root` handles real materials outside /input.

Fallback order: Inkscape → librsvg → CairoSVG → WeasyPrint + PyMuPDF → strict
Matplotlib simple-SVG renderer. Backends are tried only when installed. The last
backend supports the compiler's simple primitives, not arbitrary SVG paths/CSS,
gradients/transforms/clipping. It fails explicitly on unsupported features. Never
rasterize a PNG into a PDF and call it vector. No backend/covering font means
partial delivery with the editable SVG retained. A machine without any suitable
renderer cannot be promised 100% PDF/PNG success.

Read export_audit.json: overflow and overlap violations report element IDs,
boxes and overflow deltas. Repair only the affected box, label, port or route;
rerun validation, compilation and audit once. Font checking uses the **actual
label characters**, not just a font's family name. PDF embedding/vector tests
require PyMuPDF; without it, that check remains unknown. PNG checks require
Pillow. The source SVG stays native text; a temporary render copy may use an
available covering font, recorded in the audit. Inspect that typography change.

Open the real PNG **and** render the final PDF independently for visual review.
Confirm panel order, CJK glyph shapes, legibility, relation directions, inhibition
bars, loop junctions, whitespace, source preservation, units and legends. Pixel
variance, valid XML, quote matching and compilation alone do not establish
scientific correctness. For generic SVG, automated transform/path bounding-box
coverage is incomplete; document a full-renderer query or visual check.

Update native result_fields.json with actual result and artifact paths. Write an
honest `/app/work/review.json` with `svg_sha256`, `source_reviewed`, `visual_reviewed`,
`evidence` (actual files/pages/panels inspected), and `acknowledged_warnings`
(exact warnings resolved by that review). Re-run export with `--review` and the
native contract. Never create a review record without performing those checks.
`result.json` retains case_id and the native fields with their original types.
For closed schemas keep extra checks and artifact hashes in delivery_checks.json
and provenance.json. Unknown fields remain null;
failed/partial runs must identify why and where useful artifacts exist. Preserve
case-specific plotting/edit code with the artifacts when needed for rerunning.

## Budget and final six-element gate

Budget is 64 model requests, 900 seconds, 16384 tokens/response. Suggested use:
first 120s read/probe/partial JSON; by 400s make IR + first editable artifact;
by 600s get real PDF/PNG + audit; reserve the remainder for source/visual review,
one focused repair and result completion. Save after each stage; do not burn the
whole budget on an elaborate layout or dependency install. There are three cases
and repeated runs, not a participant-supplied hidden test suite.

Before finalizing, check all six dimensions: scientific entities; spatial and
connection relations; source-data encoding; legends/labels; editable sources;
target exports. Verify the native contract, artifact existence and honest status.
Do not invent benchmark scores, whiteboards, improvements or golden answers.
Read [layout rules](docs/DESIGN_AND_LAYOUT_RULES.md) for dense/biological layouts
and [failure playbook](docs/FAILURE_PLAYBOOK.md) for recovery. The
[minimal example](examples/minimal_example_usage.md) is illustrative only.
