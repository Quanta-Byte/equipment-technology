"""Compile source-bound IR into layered, editable SVG using deterministic geometry."""
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
import argparse
import hashlib
import heapq
import json
import math
from common import ROOT, SVG, cli, configure_text_metrics, intersects, log, read_json, text_width, wrap_text, write_json
from ir_validator import validate

LAYERS = ['background', 'grid-or-stages', 'edges', 'nodes', 'labels', 'legend', 'annotations']
# Correct namespace used by Inkscape's layer editor.
INKSCAPE = 'http://www.inkscape.org/namespaces/inkscape'
ET.register_namespace('inkscape', INKSCAPE)

def el(parent, tag, **attrs):
    return ET.SubElement(parent, '{'+SVG+'}'+tag, {k.replace('_','-'): str(v) for k,v in attrs.items() if v is not None})

def box_attr(box):
    return ' '.join(f'{x:.2f}' for x in box)

def entity_name(ir,entity):
    name=entity['name']
    if ir['meta']['diagram_type']=='flowchart':
        stages=[s for s in ir['steps_or_stages'] if entity['id'] in s['entity_ids']]
        if len(stages)==1 and not name.startswith(str(stages[0]['number'])+'.'):
            name=str(stages[0]['number'])+'. '+name
    return name

def label(parent, ident, text, x, y, size=14, anchor='start', color='#233449', **attrs):
    width = text_width(text, size)
    left = x-width if anchor == 'end' else x-width/2 if anchor == 'middle' else x
    t = el(parent, 'text', id=ident, x=x, y=y, font_size=size, fill=color,
           text_anchor=anchor, data_bbox=box_attr([left, y-size, width, size*1.25]), **attrs)
    t.text = str(text)
    return t

def layout(ir):
    nodes = {e['id']:e for e in ir['entities']}
    leaf = [e for e in ir['entities'] if not e.get('container')]
    indegree = {e['id']:0 for e in leaf}
    edges = defaultdict(list)
    for r in ir['relations']:
        a,b = r['from'], r['to']
        if a in indegree and b in indegree and not r.get('loop') and r['flow_type'] != 'feedback_loop':
            edges[a].append(b)
            indegree[b] += 1
    ranks = defaultdict(int)
    ready = sorted(k for k,v in indegree.items() if not v)
    while ready:
        a = ready.pop(0)
        for b in sorted(edges[a]):
            ranks[b] = max(ranks[b], ranks[a]+1)
            indegree[b] -= 1
            if indegree[b] == 0:
                ready.append(b)
                ready.sort()
    stages = {s['id']:s for s in ir['steps_or_stages']}
    # Stages occupy explicit adjacent bands; roles become input/method/output rows.
    columns = defaultdict(list)
    for e in leaf:
        col = ranks[e['id']]
        if ir['meta']['diagram_type'] == 'technical_route' and e.get('stage_id') in stages:
            col = stages[e['stage_id']]['number']-1
        columns[col].append(e)
    boxes = {}
    order = {'input':0,'method':1,'other':2,'output':3,'milestone':4}
    for col, group in sorted(columns.items()):
        next_y=125
        for row,e in enumerate(sorted(group,key=lambda n:(n.get('parent_id',''),order.get(n.get('role','other'),2),n['id']))):
            name_lines = wrap_text(entity_name(ir,e), 142, 14)
            param_lines = sum(len(wrap_text(f'{k}: {v["value"]} {v["unit"] or ""}', 172, 11)) for k,v in e['params'].items())
            h = max(100, 26+len(name_lines)*19+param_lines*16+24+(16 if e['count'] and e['count']>1 else 0))
            boxes[e['id']] = [60+col*290, next_y, 210, h]
            next_y+=max(190,h+50)
            if e.get('box'):
                boxes[e['id']] = [e['box'][k] for k in ('x','y','width','height')]
    def container_box(key, seen=None):
        if key in boxes:
            return boxes[key]
        children = [e for e in ir['entities'] if e.get('parent_id') == key]
        if not children:
            raise ValueError(f'Container {key} has no children')
        child_boxes = [container_box(e['id']) for e in children]
        x,y = min(b[0] for b in child_boxes)-22,min(b[1] for b in child_boxes)-48
        w,h = max(b[0]+b[2] for b in child_boxes)-x+22,max(b[1]+b[3] for b in child_boxes)-y+22
        boxes[key] = [x,y,w,h]
        return boxes[key]
    for e in ir['entities']:
        if e.get('container'):
            container_box(e['id'])
    if boxes and not any(e.get('box') for e in ir['entities']):
        shift=max(0,82-min(b[1] for b in boxes.values()))
        for b in boxes.values():
            b[1]+=shift
    canvas=ir['meta']['canvas']
    scale=96/25.4 if canvas['unit']=='mm' else 1
    w,h=canvas['width']*scale,canvas['height']*scale
    needw=max([b[0]+b[2]+70 for b in boxes.values()]+[600])
    needh=max([b[1]+b[3]+130 for b in boxes.values()]+[400])
    if ir['meta'].get('allow_canvas_growth',True):
        w,h=max(w,needw),max(h,needh)
    return boxes,w,h

def port_point(entity, box, portid):
    p=next(p for p in entity['ports'] if p['id']==portid)
    x,y,w,h=box
    f=p['offset']
    side=p['side']
    return {'left':(x,y+h*f),'right':(x+w,y+h*f),'top':(x+w*f,y),'bottom':(x+w*f,y+h)}[side], side

def route(start, startside, end, endside, obstacles, width, height, reserved=None):
    step=12
    reserved=reserved or set()
    vectors={'left':(-1,0),'right':(1,0),'top':(0,-1),'bottom':(0,1)}
    if start[1]==end[1] and startside in ('left','right') and endside in ('left','right'):
        lo,hi=sorted((start[0],end[0]))
        if hi>lo and not any(y<start[1]<y+h and max(lo,x)<min(hi,x+w) for x,y,w,h in obstacles):
            return [start,end]
    if start[0]==end[0] and startside in ('top','bottom') and endside in ('top','bottom'):
        lo,hi=sorted((start[1],end[1]))
        if hi>lo and not any(x<start[0]<x+w and max(lo,y)<min(hi,y+h) for x,y,w,h in obstacles):
            return [start,end]
    def outer(point,side):
        vx,vy=vectors[side]
        x,y=point[0]+vx*24,point[1]+vy*24
        return (round(x/step),round(y/step))
    a,b=outer(start,startside),outer(end,endside)
    bounds=(int(width/step)-1,int(height/step)-1)
    blocked=set()
    for x,y,w,h in obstacles:
        for ix in range(math.ceil((x-8)/step),math.floor((x+w+8)/step)+1):
            for iy in range(math.ceil((y-8)/step),math.floor((y+h+8)/step)+1):
                blocked.add((ix,iy))
    if a in blocked or b in blocked:
        raise ValueError('Port clearance intersects another node; move nodes or change ports')
    queue=[(0,0,a,None)]
    cost={(a,None):0}
    previous={}
    goal=None
    expanded=0
    while queue and expanded<150000:
        _,g,pos,last=heapq.heappop(queue)
        state=(pos,last)
        if g != cost.get(state):
            continue
        expanded+=1
        if pos==b:
            goal=state
            break
        for direction,(dx,dy) in enumerate(((1,0),(0,1),(-1,0),(0,-1))):
            nxt=(pos[0]+dx,pos[1]+dy)
            if nxt in blocked or not (1<=nxt[0]<=bounds[0] and 1<=nxt[1]<=bounds[1]):
                continue
            segment=tuple(sorted((pos,nxt)))
            ng=g+1+(0.35 if last is not None and last!=direction else 0)+(20 if segment in reserved else 0)
            ns=(nxt,direction)
            if ng<cost.get(ns,float('inf')):
                cost[ns]=ng
                previous[ns]=state
                heuristic=abs(nxt[0]-b[0])+abs(nxt[1]-b[1])
                heapq.heappush(queue,(ng+heuristic,ng,nxt,direction))
    if goal is None:
        raise ValueError('No collision-free orthogonal route within canvas; enlarge canvas or move nodes')
    path=[]
    while goal in previous:
        path.append((goal[0][0]*step,goal[0][1]*step))
        goal=previous[goal]
    path.append((a[0]*step,a[1]*step))
    path.reverse()
    # Port stubs stay axis-aligned, including fractional user-supplied boxes.
    first=path[0]
    last=path[-1]
    firstbend=(first[0],start[1]) if startside in ('left','right') else (start[0],first[1])
    lastbend=(last[0],end[1]) if endside in ('left','right') else (end[0],last[1])
    points=[start,firstbend]+path+[lastbend,end]
    compact=[]
    for point in points:
        if compact and point==compact[-1]:
            continue
        while len(compact)>1 and ((compact[-2][0]==compact[-1][0]==point[0]) or (compact[-2][1]==compact[-1][1]==point[1])):
            compact.pop()
        compact.append(point)
    return compact

def endpoint(parent, ident, prev, tip, marker, color):
    if marker=='none':
        return
    dx,dy=tip[0]-prev[0],tip[1]-prev[1]
    length=math.hypot(dx,dy)
    if not length:
        return
    ux,uy=dx/length,dy/length
    if marker=='bar':
        el(parent,'line',id=ident,x1=tip[0]-uy*7,y1=tip[1]+ux*7,x2=tip[0]+uy*7,y2=tip[1]-ux*7,stroke=color,stroke_width=2)
    else:
        points=[tip,(tip[0]-ux*9-uy*4,tip[1]-uy*9+ux*4),(tip[0]-ux*9+uy*4,tip[1]-uy*9-ux*4)]
        el(parent,'polygon',id=ident,points=' '.join(f'{x},{y}' for x,y in points),fill=color,stroke='none')

def symbol(parent, primitive, x,y,w,h, color, ident):
    attrs={'id':ident,'stroke':color,'stroke_width':1.5,'fill':'#ffffff'}
    if primitive in ('ellipse','pump'):
        el(parent,'ellipse',cx=x+w/2,cy=y+h/2,rx=w/2,ry=h/2,**attrs)
        if primitive=='pump':
            el(parent,'polygon',points=f'{x+w*.35},{y+h*.2} {x+w*.35},{y+h*.8} {x+w*.8},{y+h*.5}',fill=color,stroke='none')
    elif primitive in ('diamond','bowtie'):
        points=[(x+w/2,y),(x+w,y+h/2),(x+w/2,y+h),(x,y+h/2)] if primitive=='diamond' else [(x,y),(x+w,y+h),(x+w,y),(x,y+h)]
        el(parent,'polygon',points=' '.join(f'{a},{b}' for a,b in points),**attrs)
    elif primitive=='vessel':
        el(parent,'rect',x=x,y=y,width=w,height=h,rx=5,**attrs)
        el(parent,'ellipse',cx=x+w/2,cy=y+4,rx=w/2,ry=4,fill='none',stroke=color,stroke_width=1)
    else:
        el(parent,'rect',x=x,y=y,width=w,height=h,rx=6 if primitive=='rounded' else 2,**attrs)

def compile_svg(ir, out, validation):
    if ir['meta']['diagram_type'] in ('source_edit','data_chart'):
        raise ValueError('Use source_patch_editor.py or chart_builder.py for this diagram_type')
    strings=[ir['meta']['title'],ir['meta']['case_id'],' | source-bound editable diagram 0123456789: ? unspecified count inferred missing_in_source']
    for e in ir['entities']:
        strings.append(entity_name(ir,e))
        strings.extend(f'{k}: {v["value"]} {v["unit"]}' for k,v in e['params'].items())
    for r in ir['relations']:
        strings.extend([r['label'],r['condition'] or ''])
    for s in ir['steps_or_stages']:
        strings.extend([s['title'],s['goal'],s['milestone'] or '','Goal Input Output Milestone']+s['inputs']+s['outputs'])
    strings.extend(i['meaning'] for i in ir['legend_items'])
    strings.extend(i['title'] for i in ir.get('insets',[]))
    font=configure_text_metrics(''.join(strings),ir['meta']['font_family'])
    boxes,w,h=layout(ir)
    insets=ir.get('insets',[])
    inset_height=sum(180 for _ in insets)
    if insets and ir['meta'].get('allow_canvas_growth',True):
        w=max(w,max(40+230*len(i['entity_ids']) for i in insets))
    title_lines=wrap_text(ir['meta']['title'],w-72,22)
    title_shift=max(0,len(title_lines)-1)*27
    if title_shift:
        for b in boxes.values():
            b[1]+=title_shift
        if ir['meta'].get('allow_canvas_growth',True):
            h+=title_shift
    stage_captions={}
    if ir['meta']['diagram_type']=='technical_route':
        for stage in ir['steps_or_stages']:
            lines=[]
            for heading,value in [('Goal',stage['goal']),('Input',', '.join(stage['inputs'])),('Output',', '.join(stage['outputs'])),('Milestone',stage['milestone'])]:
                if value:
                    lines.extend(wrap_text(heading+': '+value,205,11))
            stage_captions[stage['id']]=lines
            members=[boxes[k] for k in stage['entity_ids'] if k in boxes]
            if members and lines and ir['meta'].get('allow_canvas_growth',True):
                h=max(h,max(b[1]+b[3] for b in members)+len(lines)*16+155)
    h+=inset_height
    if w*h>30000000:
        raise ValueError('Canvas exceeds 30M SVG units; split the figure into panels')
    root=ET.Element('{'+SVG+'}svg',{'width':f'{w*25.4/96:.4f}mm','height':f'{h*25.4/96:.4f}mm','viewBox':f'0 0 {w} {h}','font-family':font['family'] or ir['meta']['font_family'],'data-compiler':'source-bound-diagram-v1'})
    meta=el(root,'metadata',id='diagram-metadata')
    meta.text=json.dumps({'case_id':ir['meta']['case_id'],'ir_sha256':hashlib.sha256(json.dumps(ir,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),'source_coverage':validation['source_coverage'],'note':'Editable text and semantic IDs; renderer profile: simple SVG primitives.'},ensure_ascii=False)
    layers={}
    for name in LAYERS:
        layers[name]=el(root,'g',id='layer-'+name)
        layers[name].set('{'+INKSCAPE+'}groupmode','layer')
        layers[name].set('{'+INKSCAPE+'}label',name)
    palette={**read_json(ROOT/'assets/palettes.json')['colors'],**ir['meta']['palette']}
    symbols=read_json(ROOT/'assets/symbol_library.json')['symbols']
    el(layers['background'],'rect',id='canvas',x=0,y=0,width=w,height=h,fill=palette['paper'],stroke='none')
    for i,line in enumerate(title_lines):
        label(layers['labels'],'figure-title-'+str(i),line,36,36+i*27,22)
    label(layers['labels'],'figure-subtitle',ir['meta']['case_id']+' | source-bound editable diagram',36,59+title_shift,11,color=palette['muted'])
    nodes={e['id']:e for e in ir['entities']}
    if ir['meta']['diagram_type']=='technical_route':
        for stage in ir['steps_or_stages']:
            members=[boxes[k] for k in stage['entity_ids'] if k in boxes]
            if not members:
                continue
            sx=min(b[0] for b in members)-16
            sw=max(b[0]+b[2] for b in members)-sx+16
            sy=82+title_shift
            sh=max(b[1]+b[3] for b in members)-sy+20+len(stage_captions[stage['id']])*16
            el(layers['grid-or-stages'],'rect',id='phase-'+stage['id'],x=sx,y=sy,width=sw,height=sh,rx=10,fill=palette['panel'],stroke='#d2dce5',stroke_width=1)
            label(layers['labels'],'phase-title-'+stage['id'],f'{stage["number"]}. {stage["title"]}',sx+12,sy+24,13)
            caption_y=max(b[1]+b[3] for b in members)+24
            for j,line in enumerate(stage_captions[stage['id']]):
                label(layers['labels'],f'phase-{stage["id"]}-detail-{j}',line,sx+12,caption_y+j*16,11,data_source_ref=json.dumps(stage['source_ref'],ensure_ascii=False))
    def depth(e):
        d=0
        while e.get('parent_id') in nodes:
            d+=1
            e=nodes[e['parent_id']]
        return d
    for ent in sorted(ir['entities'],key=lambda e: (not e.get('container',False),depth(e),e['id'])):
        x,y,nw,nh=boxes[ent['id']]
        src=json.dumps(ent['source_ref'],ensure_ascii=False,separators=(',',':'))
        container=ent.get('container',False)
        layer=layers['grid-or-stages'] if container else layers['nodes']
        group=el(layer,'g',id=ent['id'],data_entity_id=ent['id'],data_source_ref=src,data_node_box=box_attr([x,y,nw,nh]),data_container='true' if container else 'false')
        color=palette.get(ent.get('color_token','material'),palette['material'])
        el(group,'rect',id=ent['id']+'-card',x=x,y=y,width=nw,height=nh,rx=10,fill=palette['panel'] if container else '#ffffff',stroke=color,stroke_width=1.5,stroke_dasharray='6,4' if container else None)
        if container:
            label(layers['labels'],ent['id']+'-name',ent['name'],x+12,y+23,14,data_owner=ent['id'])
            continue
        symbol(group,symbols[ent['symbol']]['primitive'],x+12,y+14,30,23,color,ent['id']+'-symbol')
        lines=wrap_text(entity_name(ir,ent),nw-66,14)
        for i,line in enumerate(lines):
            label(layers['labels'],ent['id']+f'-name-{i}',line,x+54,y+29+i*19,14,data_owner=ent['id'],data_source_ref=src)
        yy=y+max(50,30+len(lines)*19)
        if ent['count'] is not None and ent['count']>1:
            label(layers['labels'],ent['id']+'-count',f'count: {ent["count"]}',x+14,yy,11,data_owner=ent['id'])
            yy+=16
        for k,v in ent['params'].items():
            text=f'{k}: '+('unspecified' if v['value'] is None else f'{v["value"]} {v["unit"] or ""}')
            for line in wrap_text(text,nw-26,11):
                label(layers['labels'],ent['id']+f'-param-{int(yy)}',line,x+14,yy,11,data_owner=ent['id'])
                yy+=16
        if ent['verification_status']!='verified':
            label(layers['annotations'],ent['id']+'-uncertain','? '+ent['verification_status'],x+14,y+nh-10,10,color='#a64b00',data_owner=ent['id'])
    obstacles=[b for key,b in boxes.items() if not nodes[key].get('container')]
    obstacles += [[float(x) for x in e.get('data-bbox').split()] for layer in (layers['labels'],layers['annotations']) for e in layer.iter() if e.get('data-bbox')]
    # Useful source file survives an expensive/failed routing pass; status stays
    # partial until all relations and labels have been compiled.
    path=Path(out)
    path.parent.mkdir(parents=True,exist_ok=True)
    root.set('data-compile-status','partial-routing')
    ET.ElementTree(root).write(path,encoding='utf-8',xml_declaration=True)
    all_routes={}
    reserved=set()
    for r in sorted(ir['relations'],key=lambda r:r['id']):
        a,aside=port_point(nodes[r['from']],boxes[r['from']],r['from_port'])
        b,bside=port_point(nodes[r['to']],boxes[r['to']],r['to_port'])
        points=route(a,aside,b,bside,obstacles,w,h-inset_height-55,reserved)
        all_routes[r['id']]=points
        # Occupied tracks discourage accidental shared wires between unrelated
        # relations. True common-source branches retain their short port stub.
        for pa,pb in zip(points,points[1:]):
            ga=(round(pa[0]/12),round(pa[1]/12))
            gb=(round(pb[0]/12),round(pb[1]/12))
            if ga[0]==gb[0]:
                for yy in range(min(ga[1],gb[1]),max(ga[1],gb[1])):
                    reserved.add(((ga[0],yy),(ga[0],yy+1)))
            elif ga[1]==gb[1]:
                for xx in range(min(ga[0],gb[0]),max(ga[0],gb[0])):
                    reserved.add(((xx,ga[1]),(xx+1,ga[1])))
    segment_boxes=[]
    for points in all_routes.values():
        for a,b in zip(points,points[1:]):
            segment_boxes.append([min(a[0],b[0])-2,min(a[1],b[1])-2,abs(a[0]-b[0])+4,abs(a[1]-b[1])+4])
    label_boxes=[]
    routed=[]
    for r in sorted(ir['relations'],key=lambda r:r['id']):
        a,aside=port_point(nodes[r['from']],boxes[r['from']],r['from_port'])
        b,bside=port_point(nodes[r['to']],boxes[r['to']],r['to_port'])
        points=all_routes[r['id']]
        color=palette[r['color_token']]
        group=el(layers['edges'],'g',id=r['id'],data_relation_id=r['id'],data_source_ref=json.dumps(r['source_ref'],ensure_ascii=False))
        dash={'solid':None,'dashed':'7,4','dotted':'2,4'}[r['line_style']]
        display_points=list(points)
        if r['marker']=='bar' and r['direction']!='undirected':
            # Keep inhibition bars outside the card stroke; otherwise the later
            # node layer paints over the entire bar on the boundary.
            def inset_terminal(tip,previous):
                dx,dy=tip[0]-previous[0],tip[1]-previous[1]
                length=math.hypot(dx,dy)
                clearance=min(6,length/3)
                return (tip[0]-dx/length*clearance,tip[1]-dy/length*clearance) if length else tip
            display_points[-1]=inset_terminal(points[-1],points[-2])
            if r['direction']=='bidirectional':
                display_points[0]=inset_terminal(points[0],points[1])
            group.set('data-terminal-clearance','6')
        el(group,'polyline',id=r['id']+'-line',points=' '.join(f'{x},{y}' for x,y in display_points),fill='none',stroke=color,stroke_width=1.8,stroke_dasharray=dash)
        if r['direction']!='undirected':
            endpoint(group,r['id']+'-end',display_points[-2],display_points[-1],r['marker'],color)
        if r['direction']=='bidirectional':
            endpoint(group,r['id']+'-start',display_points[1],display_points[0],r['marker'],color)
        edge_label=' / '.join(x for x in [r['label'],r['condition']] if x)
        if r.get('verification_status','verified')!='verified':
            edge_label='? '+r['verification_status']+(' / '+edge_label if edge_label else '')
        if edge_label:
            segments=sorted(zip(points,points[1:]),key=lambda ab:-(abs(ab[1][0]-ab[0][0])+abs(ab[1][1]-ab[0][1])))
            found=None
            tw=text_width(edge_label,11)
            for aa,bb in segments:
                mx,my=(aa[0]+bb[0])/2,(aa[1]+bb[1])/2
                for dx,dy in [(0,-14),(0,27),(tw/2+12,0),(-tw/2-12,0),(0,-32)]:
                    candidate=[mx+dx-tw/2,my+dy-11,tw,14]
                    if candidate[0]>=20 and candidate[0]+tw<w-20 and candidate[1]>65+title_shift and not any(intersects(candidate,ob,3) for ob in obstacles+label_boxes+segment_boxes):
                        found=(mx+dx,my+dy,candidate)
                        break
                if found:
                    break
            if not found:
                raise ValueError(f'No collision-free label position for {r["id"]}; shorten label or adjust boxes')
            lx,ly,lb=found
            el(layers['labels'],'rect',x=lb[0]-3,y=lb[1]-1,width=lb[2]+6,height=lb[3]+2,fill='#ffffff',stroke='none')
            label(layers['labels'],r['id']+'-label',edge_label,lx,ly,11,anchor='middle',color=color,data_relation_id=r['id'])
            label_boxes.append(lb)
        routed.append({'id':r['id'],'points':points})
    yy=h-inset_height-65
    xx=36
    for item in ir['legend_items']:
        text=item['meaning']
        sw=60+text_width(text,11)
        if xx+sw>w-30:
            xx=36
            yy+=25
        color=palette[item['color_token']]
        group=el(layers['legend'],'g',id='legend-'+item['id'],data_legend_id=item['id'])
        el(group,'line',x1=xx,y1=yy,x2=xx+30,y2=yy,stroke=color,stroke_width=2,stroke_dasharray={'solid':None,'dashed':'7,4','dotted':'2,4'}[item['line_style']])
        endpoint(group,'legend-'+item['id']+'-marker',(xx+20,yy),(xx+30,yy),item['marker'],color)
        if item.get('symbol'):
            symbol(group,symbols[item['symbol']]['primitive'],xx,yy-8,30,16,color,'legend-'+item['id']+'-symbol')
        label(group,'legend-'+item['id']+'-text',text,xx+42,yy+4,11)
        xx+=sw
    for i,inset in enumerate(insets):
        # Independently editable detail cards; never infer hidden apparatus geometry.
        top=h-inset_height+i*180+12
        label(layers['annotations'],inset['id']+'-title',inset['title'],36,top+16,13)
        for j,key in enumerate(inset['entity_ids']):
            if key not in nodes:
                raise ValueError('Inset references undefined entity '+key)
            ent=nodes[key]
            x=40+j*230
            y=top+30
            width=min(60*inset['scale'],120)
            symbol(layers['annotations'],symbols[ent['symbol']]['primitive'],x,y,width,50,palette['material'],inset['id']+'-'+key)
            label(layers['annotations'],inset['id']+'-'+key+'-name',ent['name'],x,y+73,12,data_source_ref=json.dumps(inset['source_ref'],ensure_ascii=False))
    root.set('data-compile-status','complete')
    def annotate(e,inherited):
        current={**inherited,**{k:v for k,v in e.attrib.items() if k in ('data-entity-id','data-relation-id','data-source-ref')}}
        for k,v in current.items():
            e.set(k,v)
        if e.get('data-owner') in nodes:
            e.set('data-entity-id',e.get('data-owner'))
            e.set('data-source-ref',json.dumps(nodes[e.get('data-owner')]['source_ref'],ensure_ascii=False))
        for child in e:
            annotate(child,current)
    annotate(root,{})
    ET.ElementTree(root).write(path,encoding='utf-8',xml_declaration=True)
    report={'canvas':{'width_px':w,'height_px':h,'dpi':ir['meta']['canvas']['dpi']},'font':font,'requested_font':ir['meta']['font_family'],'text_metrics':'font metrics + 2% margin when Matplotlib is available, otherwise mixed-width estimate','node_boxes':boxes,'routes':routed,'layers':['layer-'+x for x in LAYERS],'source_coverage':validation['source_coverage'],'warnings':[x for x in validation['issues'] if x['level']=='warning']}
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('ir')
    p.add_argument('--out',default='/app/output/diagram.svg')
    p.add_argument('--source-root',default='/input')
    p.add_argument('--report')
    args=p.parse_args()
    ir=read_json(args.ir)
    validation=validate(ir,args.source_root)
    report_path=args.report or str(Path(args.out).with_suffix('.layout.json'))
    if not validation['valid']:
        write_json(report_path,validation)
        raise ValueError('IR validation failed; inspect '+report_path)
    write_json(Path(args.out).parent/'provenance.json',validation)
    write_json(Path(args.out).parent/'diagram_ir.json',ir)
    report=compile_svg(ir,args.out,validation)
    write_json(report_path,report)
    write_json(Path(args.out).parent/'provenance.json',validation)
    log('svg_compiled',out=args.out,report=report_path,canvas=report['canvas'])

if __name__=='__main__':
    cli(main)
