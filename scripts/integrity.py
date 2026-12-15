"""Independent evidence inventory, semantic checks and SVG readback for v2."""
import json
import math
import re
from collections import Counter
from common import check_source, norm, read_json, ROOT, intersects

def terms(e):
    return [x for x in (e.get('source_term'),e['name'],e['id']) if x]

def present(s,word):
    return bool(re.search(r'(?<![A-Za-z0-9_])'+re.escape(word)+r'(?![A-Za-z0-9_])',s,re.I))

def semantic_checks(ir,base,issue,cache):
    nodes={e['id']:e for e in ir['entities']}
    relations={r['id']:r for r in ir['relations']}
    stages={s['id']:s for s in ir['steps_or_stages']}
    data={b['id']:b for b in ir['data_bindings']}
    by_kind={'entity':nodes,'relation':relations,'stage':stages,'binding':data}
    inventory=ir.get('source_inventory',[])
    records=[]
    for kind,group in by_kind.items():
        facts=[f for f in inventory if f['kind']==kind]
        if not facts:continue
        if len(set(f['id'] for f in facts))!=len(facts):
            issue('error','duplicate_source_fact',kind,'One assertion map per ID')
        for fact in facts:
            key=fact['id']
            check=check_source(fact['source_ref'],base,cache)
            item=group.get(key)
            failed=[k for k,v in fact['expect'].items() if not item or k not in item or item[k]!=v]
            if not check['ok'] or not item or failed or not fact['expect']:
                issue('error','source_fact_mismatch',key,{'missing':not item,'fields':failed,'quote_ok':check['ok']})
            records.append({'kind':kind,'id':key,'source':check,'matches':bool(check['ok'] and item and not failed and fact['expect'])})
        for extra in sorted(set(group)-{f['id'] for f in facts}):
            issue('warning','not_in_source_inventory',extra,kind)
    for key,e in nodes.items():
        if e.get('parent_id') in nodes and not nodes[e['parent_id']].get('container'):
            issue('error','parent_is_not_container',key,e['parent_id'])
        if e.get('container') and not any(n.get('parent_id')==key for n in nodes.values()):
            issue('error','empty_container',key,'Use a standalone symbol if nothing is inside')
        quote=(e.get('source_ref') or {}).get('quote','')
        term=e.get('source_term') or e['name']
        if quote and norm(term).casefold() not in norm(quote).casefold():
            # Detect a contradictory equipment code, while allowing reordering,
            # translated names and expansion of an abbreviation.
            codes=lambda text:set(re.findall(r'(?<![A-Za-z0-9])[A-Za-z]{1,5}[-_]?\d{1,5}(?![A-Za-z0-9])',text.upper()))
            conflict=bool(codes(term) and codes(quote) and not (codes(term)&codes(quote)))
            issue('error' if conflict and e['verification_status']=='verified' else 'warning',
                  'conflicting_equipment_id' if conflict else 'check_display_alias',key,[term,quote[:120]])
        elif e.get('source_term') and norm(term)!=norm(e['name']):
            issue('warning','check_display_alias',key,[term,e['name']])
    for key,r in relations.items():
        if any(r[k] not in nodes for k in ('from','to')):continue
        a,b=nodes[r['from']],nodes[r['to']]
        q=(r.get('source_ref') or {}).get('quote','')
        if not q:continue
        if r['direction']=='bidirectional':
            for entity,k in [(a,'from_port'),(b,'to_port')]:
                if any(p['id']==r[k] and p['role']!='both' for p in entity['ports']):
                    issue('error','bidirectional_one_way_port',key,r[k])
            if not re.search(r'双向|互相|相互|⇌|↔|<->|bidirectional|both directions|reversible',q,re.I):
                issue('warning','bidirectionality_needs_review',key,q)
        if (r['direction']=='undirected')!=(r['marker']=='none'):
            issue('error','direction_marker_conflict',key,r['direction'])
        if not all(any(present(q,x) for x in terms(n)) for n in [a,b]):
            issue('warning','endpoint_not_literal',key,'Verify endpoint aliases or visual evidence')
        def pattern(e):
            return r'(?<![A-Za-z0-9_])(?:'+'|'.join(re.escape(t) for t in terms(e))+r')(?![A-Za-z0-9_])'
        def direction(x,y):
            start,end=pattern(x),pattern(y)
            verb=r'(?:→|->|activates?|inhibits?|feeds?|supplies|drives?|激活|抑制|流向|进入|输送至|连接至|流入)'
            return bool(re.search(start+r'\s*'+verb+r'\s*'+end,q,re.I) or
                        re.search(r'(?:\bfrom\s+|从|由)'+start+r'[^.;。；]{0,40}?(?:\bto\b|\bat\b|至|到|流向|进入)\s*'+end,q,re.I))
        if a!=b and r['direction']=='forward' and direction(b,a) and not direction(a,b):
            issue('error','source_direction_reversed',key,q)
        if a!=b and r['direction']=='forward' and not direction(a,b) and not direction(b,a):
            issue('warning','direction_needs_review',key,'No unambiguous literal direction recognized')
        for verb,marker in [(r'inhibits?|抑制','bar'),(r'activates?|激活','arrow')]:
            if re.search(pattern(a)+r'\s*(?:'+verb+r')\s*'+pattern(b),q,re.I) and r['marker']!=marker:
                issue('error','source_polarity_conflict',key,marker)
    for group in ('steps_or_stages','legend_items','data_bindings','insets'):
        for key,n in Counter(x['id'].casefold() for x in ir.get(group,[])).items():
            if n>1:issue('error','duplicate_resource_id',key,group)
    done=set()
    def visit(key,trail):
        if key in trail:
            issue('error','stage_dependency_cycle',key,trail+[key])
            return
        if key not in stages or key in done:return
        s=stages[key]
        for parent in s['depends_on']:
            visit(parent,trail+[key])
            if parent in stages and stages[parent]['number']>=s['number']:
                issue('error','stage_order_conflict',key,parent)
        done.add(key)
    for key,s in stages.items():
        visit(key,[])
        if ir['meta']['diagram_type']=='technical_route':
            for node in s['entity_ids']:
                if node in nodes and nodes[node].get('stage_id') not in (None,key):
                    issue('error','stage_membership_conflict',key,node)
    for e in nodes.values():
        if e.get('stage_id') and (e['stage_id'] not in stages or e['id'] not in stages[e['stage_id']]['entity_ids']):
            issue('error','unknown_stage_assignment',e['id'],e['stage_id'])
    for b in data.values():
        from chart_builder import units_for
        try:units_for(b)
        except ValueError as exc:issue('error','unit_mapping',b['id'],str(exc))
    return {'checks':records,'matched':sum(x['matches'] for x in records),'total':len(records),
            'coverage':sum(x['matches'] for x in records)/len(records) if records else None}

def edge_text(r):
    text=' / '.join(s for s in [r['label'],r['condition']] if s)
    if r.get('verification_status','verified')!='verified':
        text='? '+r['verification_status']+(' / '+text if text else '')
    return text

def manifest(ir):
    return {'nodes':{e['id']:{'name':e['name'],'parent':e.get('parent_id'),'count':e['count'],
             'params':{k:[v['value'],v['unit']] for k,v in e['params'].items()},
             'ports':{p['id']:[p['side'],p['offset']] for p in e['ports']}} for e in ir['entities']},
            'dependencies':[[dep,s['id']] for s in ir['steps_or_stages'] for dep in s['depends_on']] if ir['meta']['diagram_type']=='technical_route' else [],
            'edges':{r['id']:{**{k:r[k] for k in ('from','to','from_port','to_port','marker','direction','color_token','line_style')},'label':edge_text(r)} for r in ir['relations']},
            'palette':{**read_json(ROOT/'assets/palettes.json')['colors'],**ir['meta']['palette']},
            'legend':{i['id']:i for i in ir['legend_items']}}

def points(e):
    nums=[float(x) for x in re.split(r'[\s,]+',e.get('points','').strip()) if x]
    return list(zip(nums[::2],nums[1::2]))

def readback(root,ir=None):
    """Check actual text, primitives and arrow geometry against the supplied IR."""
    ids={e.get('id'):e for e in root.iter() if e.get('id')}
    metadata=ids.get('diagram-metadata')
    expected=manifest(ir) if ir else json.loads(metadata.text).get('expected') if metadata is not None else None
    errors=[]
    def fail(key,reason):
        errors.append({'element_id':key,'code':reason})
    if not expected:
        return {'errors':[],'coverage':{},'limitation':'No embedded graph. Check against the original source.'}
    boxes={}
    def visible(e):
        return e is not None and e.get('display')!='none' and e.get('visibility')!='hidden' and e.get('opacity')!='0'
    for name in ('nodes','labels','edges'):
        if not visible(ids.get('layer-'+name)):fail('layer-'+name,'missing_or_hidden_layer')
    def text_of(owner):
        return ''.join(e.text or '' for e in root.iter() if e.get('data-owner')==owner and visible(e))
    for key,exp in expected['nodes'].items():
        group=ids.get(key)
        if not visible(group) or group.get('data-entity-id')!=key or not any(visible(e) and e.tag.split('}')[-1] in ['rect','polygon','ellipse','circle'] for e in group.iter()):
            fail(key,'missing_node_shape')
            continue
        boxes[key]=list(map(float,group.get('data-node-box').split()))
        label=norm(text_of(key))
        if norm(exp['name']) not in label:fail(key,'node_label_mismatch')
        if exp['count'] and exp['count']>1 and 'count:'+str(exp['count']) not in label:fail(key,'count_mismatch')
        for name,(v,u) in exp['params'].items():
            if v is not None and norm(f'{name}:{v}{u}') not in label:fail(key,'parameter_label_mismatch')
    for dep,stage in expected.get('dependencies',[]):
        key='dependency-'+dep+'-'+stage
        if not visible(ids.get(key)) or not visible(ids.get(key+'-arrow')):fail(key,'missing_stage_dependency')
    for key,b in boxes.items():
        parent=expected['nodes'][key]['parent']
        if parent in boxes:
            pb=boxes[parent]
            if b[0]<pb[0] or b[1]<pb[1] or b[0]+b[2]>pb[0]+pb[2] or b[1]+b[3]>pb[1]+pb[3]:fail(key,'outside_compartment')
        if ids[key].get('data-container')=='true':
            for other,ob in boxes.items():
                if key!=other and expected['nodes'][other]['parent']==parent and intersects(b,ob):
                    fail(key,'overlapping_sibling:'+other)
    def point(key,port):
        x,y,w,h=boxes[key]
        side,f=expected['nodes'][key]['ports'][port]
        return {'left':(x,y+h*f),'right':(x+w,y+h*f),'top':(x+w*f,y),'bottom':(x+w*f,y+h)}[side]
    def linecheck(line,exp,key):
        if not visible(line) or line.get('stroke')!=expected['palette'].get(exp['color_token']) or line.get('stroke-dasharray')!={'solid':None,'dotted':'2,4','dashed':'7,4'}[exp['line_style']]:
            fail(key,'stroke_or_style_mismatch')
    for key,exp in expected['edges'].items():
        g=ids.get(key)
        line=ids.get(key+'-line')
        if not visible(g) or not visible(line) or line not in list(g) or len(points(line))<2:
            fail(key,'missing_edge')
            continue
        path=points(line)
        linecheck(line,exp,key)
        label=''.join(e.text or '' for e in root.iter() if e.get('data-relation-id')==key and e.tag.endswith('}text') and visible(e))
        if norm(exp['label'])!=norm(label):fail(key,'edge_label_mismatch')
        for a,b in zip(path,path[1:]):
            if a[0]!=b[0] and a[1]!=b[1]:fail(key,'non_orthogonal_segment')
            for n,box in boxes.items():
                if ids[n].get('data-container')=='true':continue
                if intersects([min(a[0],b[0]),min(a[1],b[1]),abs(a[0]-b[0]),abs(a[1]-b[1])],box,-0.5):
                    fail(key,'wire_through_node:'+n)
        for side,idx,other,suffix in [('from',0,1,'-start'),('to',-1,-2,'-end')]:
            dest=exp[side]
            if dest not in boxes:
                fail(key,'missing_endpoint')
                continue
            tip=path[idx]
            marker=ids.get(key+suffix)
            wanted=exp['marker'] if exp['direction']=='bidirectional' or (side=='to' and exp['direction']=='forward') else 'none'
            if math.dist(tip,point(dest,exp[side+'_port']))>(6.1 if wanted=='bar' else .1):fail(key,'wrong_port_'+side)
            if wanted=='none':
                if marker is not None:fail(key,'unexpected_marker')
                continue
            if not visible(marker) or marker not in list(g):
                fail(key,'missing_marker')
                continue
            if wanted=='arrow':
                triangle=points(marker)
                if len(triangle)!=3 or math.dist(triangle[0],tip)>.1 or marker.get('fill')!=line.get('stroke') or sum((tip[i]-path[other][i])*(tip[i]-(triangle[1][i]+triangle[2][i])/2) for i in range(2))<=0:
                    fail(key,'wrong_arrowhead')
            else:
                coords=[float(marker.get(k,'nan')) for k in ('x1','y1','x2','y2')]
                if not marker.tag.endswith('}line') or not all(map(math.isfinite,coords)) or math.dist(tip,[(coords[i]+coords[i+2])/2 for i in (0,1)])>.1 or math.dist(coords[:2],coords[2:])<5 or abs(sum((coords[i]-coords[i+2])*(tip[i]-path[other][i]) for i in (0,1)))>.1:
                    fail(key,'wrong_inhibition_bar')
    for key,item in expected['legend'].items():
        group=ids.get('legend-'+key)
        caption=ids.get('legend-'+key+'-text')
        if not visible(group) or not visible(caption) or caption.text!=item['meaning']:
            fail(key,'legend_text_missing')
        else:
            linecheck(next((e for e in group if e.tag.endswith('}line')),None),item,key)
            mark=ids.get('legend-'+key+'-marker')
            if item['marker']!='none' and (not visible(mark) or not mark.tag.endswith('}'+('line' if item['marker']=='bar' else 'polygon'))):
                fail(key,'legend_marker_mismatch')
    for tag,kind in [('data-entity-id','nodes'),('data-relation-id','edges')]:
        extras={e.get(tag) for e in root.iter() if e.get(tag)}-set(expected[kind])
        for key in sorted(extras):fail(key,'extra_'+kind)
    bad={e['element_id'] for e in errors}
    return {'errors':errors,'coverage':{k:{'matched':len(set(expected[k])-bad),'expected':len(expected[k])} for k in ('nodes','edges','legend')}}
