# Drawing and layout rules

1. Keep a stable ID for every physical unit and semantic relation. Expand a count
   into distinct V1/V2 units where ports differ; aggregating units is a scientific
   choice, not a space-saving default. Unknown quantities remain unspecified.
2. Apparatus: compare source inventory, ports, upstream/downstream paths, return
   and waste routes. Graph rank puts forward nodes in columns; grid A* routes
   snap to real port sides with clearance. Route failures require layout repair,
   not a disconnected or reversed arrow. Feedback/waste edges use explicit
   perimeter ports when the workorder supplies them; A* does not infer ports.
3. Sequence: preserve numbered steps, evidenced branches, merges and stopping
   conditions. Use decision symbols and condition labels. Parallel steps share a
   rank or explicit stage band. Mark an actual return edge rather than rejecting
   all scientific cycles. Source sequence IDs and drawn sequence are both checked.
4. Roadmap: stages use numbered phase bands. Encode inputs/methods/outputs and
   milestones as entity role/name, with explicit dependencies. Objectives and
   acceptance criteria belong in card labels/params only when actually sourced;
   there are no automatically invented stage arrows. Long stage goals may be
   placed as a source-grounded annotation during the review pass.
5. Biology: original primary source and actual panel determine entities, molecular
   states and direction. Put compartments in parent containers. Activation has an
   arrowhead, inhibition a bar. A flow_type names the semantics of the edge, not a
   permission to reinterpret biology as plumbing. Distinguish intracellular
   localization, transport and inferred mechanisms. Show uncertainty visibly.
   Activation and inhibition must not terminate on one indistinguishable drawing
   anchor: a bar can otherwise disappear under an arrow. Conceptual molecular
   diagrams may use distinct graphical anchors; equipment diagrams must retain
   the actual evidenced physical interfaces. The validator rejects mixed markers
   at the same target port and warns on different encodings sharing one anchor.
6. Charts: read actual rows, verify headers and units, keep x order unless task
   requests sorting, retain numeric x spacing for line/scatter, preserve raw rows
   and exact plotted values. No inferred control group, baseline or error bars.
7. Styling: neutral white/pale panels, dark readable labels, adequate margins;
   redundant color + line style + label encoding. Default palette is a useful
   accessibility starting point, not proof of all color-vision/printing conditions.
8. Text: editable text stays text in SVG. Mixed full/half-width wrapping estimates
   size; no label may overflow its owner. Check the actual CJK glyphs in both PNG
   and independently rendered PDF. Native font fallback is detected for actual
   characters. Any export font override is recorded and applies only to a render
   copy for source-edit tasks.
9. Canvas: user-specified physical dimensions/DPI take precedence. Allow automatic
   growth only when dimensions are flexible. A 300 DPI PNG must have both enough
   pixels for the physical size and DPI metadata. PDF must retain vector paths;
   file extension alone proves nothing. Embedding is checked when PyMuPDF exists.
10. Source-preserving edits: compare target IDs, unchanged bytes, CSS, original
    viewBox and untouched annotations. A correct new picture does not satisfy an
    edit request if it discarded the supplied source structure.

Compiler layers: background; grid-or-stages; edges; nodes; labels; legend;
annotations. Existing sources and Matplotlib charts retain their own hierarchy.
Data attributes carry entity/relation IDs, source references and approximate QA
boxes. Precise transforms/path bounds in arbitrary SVG require a full backend
query and/or documented visual review. Do not report those as automatically proven.
