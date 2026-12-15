---
name: source-bound-scientific-diagrams
description: Create and edit experimental apparatus diagrams, material flows, numbered workflows, research roadmaps, biological mechanism figures and scientific charts from primary sources. Preserve editable originals and deliver evidence, SVG, vector PDF and high-resolution PNG for apparatus_and_technical_route.
---

# Draw from the source

The user's requested figure and original output contract determine the design. Work in /app/work. Deliver real files in /app/output. Locate this folder from SKILL.md (normally /skills/weekly-skill). Use actual filenames, language, dimensions and panel names specified by the workorder. Keep internal IDs and process notes out of the visible figure unless requested.

## First read, then save an early result

1. Inspect /input/case.json, task.md, referenced materials and environment/resources.yaml when present. Open original figures, relevant PDF pages and captions, table headers and units, SVG layers and styles. Resolve conflicting topic labels in favor of primary evidence. Record what is missing, ambiguous or unreadable separately.
2. List required deliverables and native output_contract keys, types and paths. In /app/work/fields.json put their real values as they become known. Use null for unknowns, never a guessed answer. If only task.md gives the contract, transcribe it into a JSON schema or field list and add --contract to every call. Keep case_id exact. For nested structures copy the contract's shape, including array item types.
3. Make a first editable figure early. Prefer the supplied source editor for edits, the chart tool for tables and the compiler for ordinary graphs. For a specialized figure, custom SVG, an unusual table layout or native Office format, use an appropriate available tool or small case-specific script directly. Preserve its editable source and reproducible script. The helper schema describes the built-in compiler only. A real workorder may require a different solution.

```bash
S=/skills/weekly-skill/scripts
W=/app/work
O=/app/output
mkdir -p "$W" "$O"
python -B "$S/env_probe.py" --out "$W/env_capabilities.json"
python -B "$S/export_and_audit.py" --initialize --case /input/case.json --out-dir "$O"
```

Budget 64 requests, 900 seconds, 16384 tokens per response. Aim for an inspectable first figure by 400s, rendered exports by 600s, then one targeted repair and completion. Save each usable panel. If a helper cannot represent the case, switch promptly to a suitable local drawing method. Avoid repeated retries, installs and unverified claims.

## Match the mode to the workorder

**Apparatus and flows.** Trace each named part, quantity, connection, port, arrow direction, return path and discharge against the actual description. Keep distinct units separate. Use the original illustrated cards for parameter-rich devices. Set meta.layout to symbols for larger apparatus glyphs. Separate material, energy and control by line style and meaning. Mark inferred elements, omit unsupported connections. A schematic provides no evidence for unreported internal construction.

**Workflow and roadmap.** Preserve original step numbers or provide their crosswalk. Label conditions, alternative branches, parallel work, joins, feedback and stopping criteria. Use steps_or_stages for goals, inputs, outputs, milestones and depends_on. Make the progression explicit. Use an actual loop relation for a documented return.

**Biological mechanism or figure03.** Inspect the primary figure and methods/results passages, including the panel legend. Map the named entities, states, compartment boundaries, experimental conditions and observed vs proposed relations. Keep the original panel structure when editing. Draw activation as an arrow and inhibition as a terminal bar only when supported. Do not convert correlation into causation. For detailed shapes, use native editable paths and text, grouping by compartment and panel. Prefer an accurate custom drawing over forcing a specialized illustration into boxes.

**Source data.** Read CSV, TSV, JSON or Excel directly. Verify raw row count, worksheet, missing values, denominators, groups, replicates, units and transformation before plotting. Preserve irregular numeric spacing and meaningful source order. Bind exact columns, units, header-excluded 1-based inclusive row_range and aggregation. Use none unless instructed otherwise. Specify display_units for real conversions. Never estimate values from images if a table is provided. Keep the original data, transformation and plotted rows linked. Only use supplied or explicitly justified uncertainties. See README.md for panels, chart types and error bars.

**Source-preserving edit.** Identify the smallest target in the actual original. Use source_patch_editor.py through --build with --original and --patch. Each operations entry has target_id, op, source_ref and reason. set_text takes value on a leaf, set_attr takes attribute and value, add_child takes xml, delete removes the target. A region [x,y,width,height] in root viewBox units bounds the old and new render including strokes. Check the applied style, unchanged areas and all other IDs. For missing IDs, complex CSS or unsupported source formats, edit a copy of the original with a native tool and document precise before/after differences. Never discard the supplied structure to make the edit easier.

## Built-in workflow

For a new graph adapt the structure in [the illustrative example](examples/minimal_example_ir.json), replacing every example fact. Use [the schema](schemas/diagram_ir.schema.json) as needed. Keep unused arrays empty. A source_ref contains file, location and a literal quote from lines:N-M, page:N, pages:N-M, json:/pointer, sheet:NAME!A1:C4, svg:ID or document. For scans record page/region and visually verified transcription alongside the original. Literal matching checks location only. Inspect the scientific meaning.

Use source_term for translated display names and allow_isolated for a documented standalone item. Each parameter needs a value, unit and source_ref, or null with an explanation. Give real ports a side, role and offset from 0 to 1. Each relation must name both ports, direction, flow_type, label, condition, marker and matching legend_id, color_token and line_style. For conceptual graphs keep opposing markers on distinct anchors. An optional source_inventory records independent expectations before layout (see README). Do not duplicate the whole graph just to fill it.

```bash
python -B "$S/export_and_audit.py" --build --ir "$W/diagram_ir.json" \
  --case /input/case.json --source-root /input --result-fields "$W/fields.json" --out-dir "$O"
```

For source_edit append --original /input/original.svg --patch "$W/patch.json" with the real path. For data_chart use data_bindings. One binding writes chart.*, several produce panels.* or use --binding ID separately. The build preserves a partial result, checks source locations, compiles, renders and audits. Use different work folders for attempts and retain only final requested files and useful evidence in output.

## Inspect and deliver

Open the real PNG and render the final PDF independently. Check original scope and all six dimensions (entities, spatial relations, data encoding, legends, editability and exports). Inspect small labels, glyphs, crossings, arrowheads, units, polarity, edits and physical size. Read export_audit.json, provenance.json and delivery_checks.json. Resolve warnings from the source. Repair the offending element and re-audit if needed. Cross-check every required filename and every native field. Complete the native fields in fields.json.

After actual inspection use the following command with a short factual account of the checked pages, files, findings and limitations. Include --warnings-checked only if all warnings are resolved by your inspection. A changed source or drawing needs a fresh audit.

```bash
python -B "$S/export_and_audit.py" --finalize --ir "$W/diagram_ir.json" \
  --case /input/case.json --result-fields "$W/fields.json" --out-dir "$O" \
  --review-evidence "$ACTUAL_REVIEW"
```

For custom outputs, follow the original contract directly. Retain original/native sources, actual vector PDF and ≥300 DPI PNG, element-to-source references, versions, edits, uncertainty and QA. Use --layer-policy chart --existing-exports for independent chart audits or --layer-policy source for edited SVG. Check native result.json manually if the original contract has custom semantics. Partial delivery must identify what failed and what remains usable. Never fabricate hidden answers, scientific data, review evidence, scores or tool availability.

[Layout rules](docs/DESIGN_AND_LAYOUT_RULES.md) · [Failure recovery](docs/FAILURE_PLAYBOOK.md) · [Worked invocation](examples/minimal_example_usage.md)
