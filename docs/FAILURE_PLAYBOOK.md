# Failure and recovery

| Observed condition | Required action | Honest status |
|---|---|---|
| Missing input parameter | Keep null, omit unsupported numeric claim, list missing field | partial if required for requested result |
| Ambiguous connection/direction | Cite competing passages; leave unknown edge out or visibly uncertain | partial until resolved from source |
| Port role conflict | Recheck original interface and naming; never flip arrows for layout | partial |
| Original PDF scanned | Use available OCR and page render; retain transcript provenance | partial for unreadable claims |
| Quote exists but meaning differs | Correct IR after scientific reading; quote check is insufficient | partial until corrected |
| Irregular source numbering | Preserve source_number; use local continuous numbers with explicit mapping | completed only if mapping is unambiguous |
| Duplicate/missing SVG IDs | Inspect original, choose an actual leaf ID; do not rebuild source | partial |
| set_text on rich text | Patch individual tspans; keep style/position | partial until rendered |
| Unsupported source SVG feature | Try installed full backend; retain exact edit and log unsupported preview | partial, no fake raster PDF |
| No font covers actual text | Check resources/fontconfig, select an installed covering font; record substitution | partial if unavailable |
| General source transforms | Use Inkscape bbox query if available or inspect original/edited renders | unresolved geometry warning until reviewed |
| Data has blanks/NaN/formulas without cache | Inspect actual workbook/source; explain missing data, no imputation | partial |
| Geometry overflow | Read element_id + bbox + overflow deltas; adjust that box/text once | partial until repaired |
| Route cannot avoid nodes | Recheck ports, spread nodes or split panels; retain first SVG if it exists | partial |
| Empty PNG | Inspect actual backend error, dimensions, fonts and layers; try next backend | partial |
| Font/PDF audit unavailable | Mark that check unknown; use verified independent native tool if available | partial until evidence supplied |
| Unfilled output_contract field | Read actual contract again; populate from real result or keep null with reason | partial |
| Approaching runtime budget | Save SVG, native fields and source/uncertainty record immediately | partial with useful artifacts |

Scripts write JSON logs and return 2 for actionable failures. They never claim
synthetic local tests are official cases. Save partial results early, then make
one focused repair supported by evidence. Do not install software, download fonts,
fabricate source state or spend the remaining budget chasing an unavailable tool.
