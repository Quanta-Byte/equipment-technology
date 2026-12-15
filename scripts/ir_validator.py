"""Validate schema, source quotations, graph semantics, ports and visual encodings."""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import re
from common import ROOT, check_source, cli, finite, log, norm, read_json, resolve_file, write_json

def validate(ir, source_root, verify_sources=True):
    issues, provenance, cache = [], [], {}
    def issue(level, code, path, detail):
        issues.append({'level': level, 'code': code, 'path': path, 'detail': detail})
    schema = read_json(ROOT/'schemas/diagram_ir.schema.json')
    try:
        import jsonschema
        for err in sorted(jsonschema.Draft202012Validator(schema).iter_errors(ir), key=lambda e: str(list(e.path))):
            issue('error', 'schema', '/'.join(map(str, err.path)), err.message)
        schema_engine = 'jsonschema.Draft202012Validator'
    except ImportError:
        schema_engine = 'bundled-recursive-subset'
        def walk(value, spec, path=''):
            if '$ref' in spec:
                spec = schema['$defs'][spec['$ref'].split('/')[-1]]
            if 'anyOf' in spec:
                alternatives = []
                for branch in spec['anyOf']:
                    start = len(issues)
                    walk(value, branch, path)
                    branch_issues = issues[start:]
                    del issues[start:]
                    if not branch_issues:
                        return
                    alternatives.append(branch_issues)
                issue('error', 'schema_anyof', path, 'Value does not match any allowed schema')
                return
            kind = spec.get('type')
            tests = {'object': lambda x: isinstance(x, dict), 'array': lambda x: isinstance(x, list), 'string': lambda x: isinstance(x, str), 'number': finite, 'integer': lambda x: isinstance(x, int) and not isinstance(x, bool), 'boolean': lambda x: isinstance(x, bool), 'null': lambda x: x is None}
            if kind and not tests[kind](value):
                issue('error', 'schema_type', path, f'Expected {kind}')
                return
            if 'enum' in spec and value not in spec['enum']:
                issue('error', 'schema_enum', path, str(value))
            if isinstance(value, dict):
                for key in spec.get('required', []):
                    if key not in value:
                        issue('error', 'schema_required', path, key)
                for key, val in value.items():
                    if key in spec.get('properties', {}):
                        walk(val, spec['properties'][key], path+'/'+key)
                    elif spec.get('additionalProperties') is False:
                        issue('error', 'schema_extra', path, key)
                    elif isinstance(spec.get('additionalProperties'), dict):
                        walk(val, spec['additionalProperties'], path+'/'+key)
            if isinstance(value, list):
                if len(value) < spec.get('minItems', 0):
                    issue('error', 'schema_min_items', path, str(spec['minItems']))
                if len(value) > spec.get('maxItems', float('inf')):
                    issue('error', 'schema_max_items', path, str(spec['maxItems']))
                for i, val in enumerate(value):
                    walk(val, spec.get('items', {}), path+'/'+str(i))
            if isinstance(value, str):
                if len(value) < spec.get('minLength', 0) or ('pattern' in spec and not re.search(spec['pattern'], value)):
                    issue('error', 'schema_string', path, 'Invalid length or pattern')
            if finite(value):
                if value > spec.get('maximum', float('inf')):
                    issue('error', 'schema_maximum', path, 'Number above bound')
                if value < spec.get('minimum', float('-inf')) or value <= spec.get('exclusiveMinimum', float('-inf')):
                    issue('error', 'schema_minimum', path, 'Number below bound')
        walk(ir, schema)
    if any(i['code'].startswith('schema') for i in issues):
        return {'valid': False, 'issues': issues, 'provenance': [], 'source_coverage': 0, 'schema_engine': schema_engine}
    entities, relations = ir['entities'], ir['relations']
    if not entities and ir['meta']['diagram_type'] not in ('data_chart', 'source_edit'):
        issue('error', 'empty_diagram', 'entities', 'No entities extracted from the actual source')
    ids = [e['id'] for e in entities]
    allids = ids + [r['id'] for r in relations]
    for key, count in Counter(allids).items():
        if count > 1:
            issue('error', 'duplicate_id', key, count)
    nodes = {e['id']: e for e in entities}
    incident = Counter()
    adjacency = defaultdict(list)
    endpoint_flows = {}
    terminal_encodings = defaultdict(list)
    symbols = read_json(ROOT/'assets/symbol_library.json')['symbols']
    for ent in entities:
        key = ent['id']
        if ent['symbol'] not in symbols:
            issue('error', 'unknown_symbol', key, ent['symbol'])
        if ent['count'] is not None and ent['count'] > 1:
            issue('warning', 'aggregate_count', key, 'Expand identical physical components into distinguishable entities if separate connections matter')
        ports = [p['id'] for p in ent['ports']]
        if len(ports) != len(set(ports)):
            issue('error', 'duplicate_port', key, ports)
        if ent.get('parent_id') and ent['parent_id'] not in nodes:
            issue('error', 'unknown_parent', key, ent['parent_id'])
        seen, cursor = {key}, ent.get('parent_id')
        while cursor in nodes:
            if cursor in seen:
                issue('error', 'containment_cycle', key, cursor)
                break
            seen.add(cursor)
            cursor = nodes[cursor].get('parent_id')
        for param, value in ent['params'].items():
            if value.get('value') is None:
                issue('warning', 'parameter_missing', key, param)
            elif not value.get('unit'):
                issue('error', 'parameter_unit_missing', key, param)
        if ent['verification_status'] != 'verified':
            issue('warning', 'unverified_entity', key, ent['verification_status'])
    for rel in relations:
        key = rel['id']
        a, b = rel['from'], rel['to']
        if a not in nodes or b not in nodes:
            issue('error', 'undefined_endpoint', key, [a, b])
            continue
        incident.update([a, b])
        for side, node in [('from', a), ('to', b)]:
            portid = rel[side+'_port']
            port = next((p for p in nodes[node]['ports'] if p['id'] == portid), None)
            if port is None:
                issue('error', 'undefined_port', key, [node, portid])
            elif rel['direction'] != 'bidirectional' and ((side == 'from' and port.get('role') == 'in') or (side == 'to' and port.get('role') == 'out')):
                issue('error', 'port_role_conflict', key, [node, portid])
        reverse = (b, a, rel['flow_type'])
        if reverse in endpoint_flows and rel['flow_type'] != 'feedback_loop' and not rel.get('allow_reverse'):
            issue('error', 'reverse_flow_conflict', key, 'Separate reciprocal flows need allow_reverse=true and distinct source evidence')
        endpoint_flows[(a, b, rel['flow_type'])] = key
        if rel['direction'] != 'undirected':
            actual_port=next((p for p in nodes[b]['ports'] if p['id']==rel['to_port']),None)
            anchor=(actual_port['side']+':'+str(actual_port['offset'])) if actual_port else rel['to_port']
            terminal_encodings[(b, anchor)].append(rel)
        if rel['flow_type'] != 'feedback_loop' and not rel.get('loop'):
            adjacency[a].append(b)
        if rel.get('verification_status', 'verified') != 'verified':
            issue('warning', 'unverified_relation', key, rel['verification_status'])
    for (node, port), incoming in terminal_encodings.items():
        if len({r['marker'] for r in incoming}) > 1:
            issue('error', 'incompatible_terminal_markers', node+'/'+port, 'Activation and inhibition at one drawing anchor hide each other. Use distinct evidenced interfaces, or distinct graphical anchors for a conceptual mechanism; do not invent physical ports.')
        elif len({(r['color_token'], r['line_style']) for r in incoming}) > 1:
            issue('warning', 'shared_port_encoding', node+'/'+port, 'Multiple visual encodings meet the same anchor; inspect terminal overlap')
    colors = {}
    for e in entities:
        if len(entities) > 1 and not incident[e['id']] and not e.get('parent_id') and not any(n.get('parent_id') == e['id'] for n in entities) and not e.get('allow_isolated'):
            issue('error' if any(r['id'] in incident and incident[r['id']] and
                                      re.search(r'\bfrom\s+'+re.escape(r['id'])+r'\b.{0,50}\b(?:to|at)\s+'+re.escape(e['id'])+r'\b',
                                                (e.get('source_ref') or {}).get('quote',''),re.I)
                                      for r in entities) else 'warning', 'isolated_node', e['id'], 'Confirm intended standalone unit; no invented connection')
        colors.setdefault((e['category'], e['name']), []).append(e['id'])
    for key, group in colors.items():
        if len(group) > 1:
            issue('warning', 'duplicate_component_name', '/'.join(key), group)
    state = {}
    def dfs(node):
        state[node] = 1
        for nxt in adjacency[node]:
            if state.get(nxt) == 1:
                issue('error', 'unmarked_cycle', node, 'Mark evidenced return edge loop=true or feedback_loop')
            elif not state.get(nxt):
                dfs(nxt)
        state[node] = 2
    for node in nodes:
        if not state.get(node):
            dfs(node)
    legends = {x['id']: x for x in ir['legend_items']}
    if len(legends) != len(ir['legend_items']):
        issue('error', 'duplicate_legend', 'legend_items', 'IDs must be unique')
    encoding_meanings = {}
    for item in legends.values():
        enc = (item['color_token'], item['line_style'], item.get('marker', 'arrow'))
        if enc in encoding_meanings and encoding_meanings[enc] != item['meaning']:
            issue('error', 'ambiguous_legend', item['id'], 'Same visual encoding assigned different meanings')
        encoding_meanings[enc] = item['meaning']
    palette = {**read_json(ROOT/'assets/palettes.json')['colors'], **ir['meta'].get('palette', {})}
    for item in legends.values():
        if item['color_token'] not in palette:
            issue('error', 'unknown_legend_color', item['id'], item['color_token'])
        if item.get('symbol') and item['symbol'] not in symbols:
            issue('error', 'unknown_legend_symbol', item['id'], item['symbol'])
    for rel in relations:
        legend = legends.get(rel.get('legend_id'))
        if not legend or any(legend.get(k, 'arrow') != rel.get(k, 'arrow') for k in ('color_token', 'line_style', 'marker')):
            issue('error', 'legend_mismatch', rel['id'], 'Relation encoding must match legend color, line style and marker')
        if rel['color_token'] not in palette:
            issue('error', 'unknown_color_token', rel['id'], rel['color_token'])
    for ent in entities:
        if ent.get('legend_id'):
            legend = legends.get(ent['legend_id'])
            if not legend or legend['color_token'] != ent.get('color_token', 'material') or legend.get('symbol') != ent['symbol']:
                issue('error', 'entity_legend_mismatch', ent['id'], 'Entity legend must match its symbol and color token')
    steps = ir['steps_or_stages']
    numbers = [s['number'] for s in steps]
    if numbers and sorted(numbers) != list(range(1, len(numbers)+1)):
        issue('error', 'step_number_sequence', 'steps_or_stages', numbers)
    for step in steps:
        if not step['entity_ids'] or any(x not in nodes for x in step['entity_ids']):
            issue('error', 'step_entity_mapping', step['id'], step['entity_ids'])
        if not step.get('source_number'):
            issue('warning', 'source_number_unspecified', step['id'], 'Do not invent original numbering; use exact heading/location if unnumbered')
        elif norm(step['source_number']) not in norm((step.get('source_ref') or {}).get('quote','')):
            issue('warning', 'source_number_not_in_quote', step['id'], step['source_number'])
        for x in step.get('depends_on', []):
            if x not in {s['id'] for s in steps}:
                issue('error', 'unknown_stage_dependency', step['id'], x)
    for group in ('entities', 'relations', 'steps_or_stages', 'data_bindings', 'insets'):
        for i, item in enumerate(ir.get(group, [])):
            ref = item.get('source_ref')
            result = check_source(ref, source_root, cache) if verify_sources else {'ok': False, 'reason': 'source_check_disabled'}
            provenance.append({'id': item.get('id', str(i)), 'kind': group, 'source_ref': ref, **result})
            if not result['ok']:
                level = 'warning' if item.get('verification_status') in ('inferred', 'missing_in_source') else 'error'
                issue(level, 'source_unverified', item.get('id', str(i)), result.get('reason'))
            if group == 'entities':
                for name, param in item['params'].items():
                    if param.get('value') is not None:
                        pcheck = check_source(param.get('source_ref'), source_root, cache)
                        provenance.append({'id': item['id']+'.params.'+name, 'kind': 'parameter', 'source_ref': param.get('source_ref'), **pcheck})
                        if not pcheck['ok']:
                            issue('error', 'parameter_source_missing', item['id'], name)
                        else:
                            quote=param['source_ref']['quote']
                            value=param['value']
                            if finite(value):
                                matches=re.findall(r'(?<![A-Za-z0-9_.])[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?',quote.replace('−','-'))
                                present=any(float(m)==value for m in matches)
                            else:
                                present=norm(value) in norm(quote)
                            if not present or norm(param['unit']) not in norm(quote):
                                issue('error', 'parameter_value_or_unit_mismatch', item['id'], name+' must match its own quoted value/unit; record conversions explicitly outside the automatic compiler')
    for bind in ir['data_bindings']:
        if not resolve_file(bind['file'], source_root).is_file():
            issue('error', 'data_file_missing', bind['id'], bind['file'])
        if resolve_file(bind['file'], source_root) != resolve_file(bind['source_ref']['file'], source_root):
            issue('error', 'data_source_mismatch', bind['id'], 'Data binding and source_ref must name the same actual source file')
    if ir['meta']['diagram_type'] == 'data_chart' and not ir['data_bindings']:
        issue('error', 'missing_data_bindings', 'data_bindings', 'No actual source data mapped')
    for item in ir['uncertainties_and_conflicts']:
        if item.get('resolution_status') != 'resolved':
            issue('warning', 'unresolved_uncertainty', item['id'], item['description'])
    from integrity import semantic_checks
    inventory=semantic_checks(ir,source_root,issue,cache)
    verified = sum(p['ok'] for p in provenance)
    return {'valid': not any(x['level'] == 'error' for x in issues), 'issues': issues, 'inventory':inventory,'source_coverage': verified/len(provenance) if provenance else 0, 'source_verified': verified, 'source_total': len(provenance), 'provenance': provenance, 'schema_engine': schema_engine, 'limitation': 'Quote presence verifies citation location, not semantic entailment. Agent must inspect meaning, cardinality, direction, parameters and primary biological evidence.'}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('ir')
    p.add_argument('--source-root', default='/input')
    p.add_argument('--out', default='/app/work/ir_validation.json')
    args = p.parse_args()
    result = validate(read_json(args.ir), args.source_root)
    write_json(args.out, result)
    log('ir_validated', valid=result['valid'], source_coverage=result['source_coverage'], issues=len(result['issues']), out=args.out)
    return 0 if result['valid'] else 2

if __name__ == '__main__':
    cli(main)
