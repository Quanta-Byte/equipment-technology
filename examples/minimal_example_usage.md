# Illustrative local invocation, not a formal case or benchmark

For the shortest run set SKILL to the deployed folder. Then run

```bash
python -B "$SKILL/scripts/export_and_audit.py" --build --ir "$SKILL/examples/minimal_example_ir.json" --source-root "$SKILL/examples" --out-dir /app/work/demo
```

Inspect the two water arrows, volume and temperature against lines 3 to 6.
Expect the graph and real renders, plus a partial status because this example
has no formal case contract. For a real job follow the finalization steps
in SKILL.md. Individual commands are shown below.

Run with Python 3.10+, Matplotlib, Pillow and a covering CJK font. PyMuPDF verifies
PDF vectors/embedding; jsonschema provides full schema checks. The environment
probe tells you what is actually present; nothing is installed automatically.

POSIX shell, set SKILL to the **actual** installed folder:

```bash
SKILL=/skills/weekly-skill
mkdir -p /app/work /app/output
python "$SKILL/scripts/env_probe.py" --out /app/work/env_capabilities.json
python "$SKILL/scripts/ir_validator.py" "$SKILL/examples/minimal_example_ir.json" \
  --source-root "$SKILL/examples" --out /app/work/example_validation.json
python "$SKILL/scripts/svg_compiler.py" "$SKILL/examples/minimal_example_ir.json" \
  --source-root "$SKILL/examples" --out /app/output/diagram.svg
python "$SKILL/scripts/export_and_audit.py" /app/output/diagram.svg --dpi 300 \
  --out-dir /app/output
```

Windows PowerShell from the parent of this submission tree:

```powershell
python submission/scripts/ir_validator.py submission/examples/minimal_example_ir.json --source-root submission/examples --out development/example_validation.json
python submission/scripts/svg_compiler.py submission/examples/minimal_example_ir.json --source-root submission/examples --out development/example/diagram.svg
python submission/scripts/export_and_audit.py development/example/diagram.svg --out-dir development/example --backend matplotlib
```

Expected **types of outputs**, not precomputed formal answers: layered diagram.svg,
diagram.pdf with vector paths and embedded font, diagram.png with 300 DPI pixel
size/metadata, diagram.layout.json, provenance.json, export_audit.json and a partial
result.json (the example has no official native contract or case file).

The example IR maps each unit/parameter/connection to a literal line in this
directory's input. Layout and hashes are computed on each run. A real case must
instead use its own actual materials and original output_contract. To complete
a result, follow SKILL.md to pass --case, --ir, --source-root, --result-fields,
--contract (if needed) and an honest post-inspection --review record.
