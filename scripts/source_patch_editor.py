"""Patch identified SVG elements while preserving all bytes outside targeted spans."""
from pathlib import Path
from xml.parsers import expat
from xml.sax.saxutils import escape
import argparse
import re
from common import check_source, cli, digest, log, read_json, safe_svg, write_json

def tag_end(raw,start):
    quote=None
    for i in range(start,len(raw)):
        c=raw[i:i+1]
        if quote:
            if c==quote:
                quote=None
        elif c in (b'"',b"'"):
            quote=c
        elif c==b'>':
            return i+1
    raise ValueError('Unterminated XML tag')

def index_elements(raw):
    parser=expat.ParserCreate()
    stack=[]
    indexed={}
    def start(name,attrs):
        begin=parser.CurrentByteIndex
        end=tag_end(raw,begin)
        record={'name':name,'attrs':attrs,'start':begin,'open_end':end,'self_closing':raw[begin:end].rstrip().endswith(b'/>'),'children':[]}
        if stack:
            stack[-1]['children'].append(record)
        stack.append(record)
        if attrs.get('id'):
            if attrs['id'] in indexed:
                raise ValueError('Duplicate SVG ID '+attrs['id'])
            indexed[attrs['id']]=record
    def end(name):
        record=stack.pop()
        record['close_start']=record['open_end'] if record['self_closing'] else parser.CurrentByteIndex
        record['end']=record['open_end'] if record['self_closing'] else tag_end(raw,parser.CurrentByteIndex)
    parser.StartElementHandler=start
    parser.EndElementHandler=end
    parser.Parse(raw,True)
    return indexed

PRESENTATION={'fill','stroke','stroke-width','font-size','font-family','font-weight',
              'opacity','stroke-dasharray','stroke-opacity','fill-opacity','text-anchor',
              'color','marker-end','marker-start','visibility','display'}

def replace_style(css,name,value):
    """Preserve neighboring declarations. Resolve repeated properties and !important."""
    if re.search(r'[;{}]|/\*',value) or re.search(r'/\*|url\([^)]*;',css):
        raise ValueError('Complex CSS requires an inspected set_attr style patch')
    matches=list(re.finditer(r'(?:^|;)\s*'+re.escape(name)+r'\s*:\s*([^;]*)',css,re.I))
    if not matches:
        return css.rstrip() + (';' if css.strip() and not css.rstrip().endswith(';') else '') + name+':'+value
    important=[m for m in matches if re.search(r'!\s*important\s*$',m[1],re.I)]
    match=(important or matches)[-1]
    return css[:match.start(1)]+value+(' !important' if important else '')+css[match.end(1):]

def local_references(root):
    refs=set()
    for e in root.iter():
        for k,v in e.attrib.items():
            if k.split('}')[-1]=='href' and v.startswith('#'):refs.add(v[1:])
            refs.update(re.findall(r'url\(\s*["\']?#([-\w.:]+)',v))
    return refs-{e.get('id') for e in root.iter()}

def edit_audit(svg,png,rendering,base):
    from export_and_audit import render,svg_size
    import tempfile,math
    from PIL import Image,ImageChops
    folder=Path(svg).parent
    info=read_json(folder/'change_log.json')
    original=folder/'frozen_original.svg'
    if not original.exists():original=Path(info['source'])
    if digest(original)!=info['source_sha256'] or digest(svg)!=info['output_sha256']:
        raise ValueError('Source or edited SVG no longer matches the patch log')
    checks=[]
    for op in info['operations']:
        ref=op['source_ref']
        if base is None:ref=dict(ref,file=op['provenance']['file'])
        checks.append(check_source(ref,base or '.'))
    if any(not x['ok'] or x.get('sha256')!=op['provenance'].get('sha256') for x,op in zip(checks,info['operations'])):
        raise ValueError('Patch evidence changed or is missing')
    report={'source_checks':checks,'errors':[],'warnings':[]}
    with tempfile.TemporaryDirectory() as tmp:
        source_render=render(original,tmp,round(rendering['pixel_pdf']['dpi'][0]),rendering['backend'])
        if not source_render['ok']:
            report['warnings'].append('original_preview_unavailable')
            return report
        def rgb(path):
            with Image.open(path) as im:
                rgba=im.convert('RGBA')
                bg=Image.new('RGBA',im.size,'white')
                bg.alpha_composite(rgba)
                return bg.convert('RGB')
        before,after=rgb(source_render['png']),rgb(png)
        if before.size!=after.size:
            report['warnings'].append('canvas_changed_check_registration')
            return report
        diff=ImageChops.difference(before,after)
        channels=diff.split()
        peak=ImageChops.lighter(ImageChops.lighter(*channels[:2]),channels[2])
        mask=peak.point(lambda c:255 if c>5 else 0)
        report.update(changed_px=mask.histogram()[255],pixel_bounds=mask.getbbox())
        if not report['changed_px']:
            report['errors'].append('no_visible_change')
        view,_,_=svg_size(safe_svg(svg))
        outside=mask.copy()
        regions=[]
        for op in info['operations']:
            if not op.get('region'):continue
            x,y,w,h=map(float,op['region'])
            x0,y0,vw,vh=view
            box=(max(0,math.floor((x-x0)*after.width/vw)),max(0,math.floor((y-y0)*after.height/vh)),
                 min(after.width,math.ceil((x+w-x0)*after.width/vw)),min(after.height,math.ceil((y+h-y0)*after.height/vh)))
            if box[0]>=box[2] or box[1]>=box[3]:raise ValueError('Invalid patch audit region')
            m=mask.crop(box)
            n=m.histogram()[255]
            if not n:report['errors'].append('unchanged_target:'+op['target_id'])
            value=op.get('value')
            if op.get('attribute') in ('fill','stroke') and re.fullmatch(r'#[0-9a-fA-F]{6}',str(value)) and n:
                color=tuple(bytes.fromhex(value[1:]))
                if not any(on and max(abs(a-b) for a,b in zip(px,color))<=8 for px,on in zip(after.crop(box).getdata(),m.getdata())):
                    report['warnings'].append('check_composited_color:'+op['target_id'])
            regions.append({'target_id':op['target_id'],'changed_px':n,'box_px':box})
            outside.paste(0,box)
        report['regions']=regions
        if len(regions)==len(checks):
            report['outside_changed_px']=outside.histogram()[255]
            if report['outside_changed_px']:report['errors'].append('unexpected_changes_outside_regions')
        else:report['warnings'].append('review_unbounded_patch_regions')
    return report

def patch(source,patches,out,source_root):
    source=Path(source)
    out=Path(out)
    if source.resolve()==out.resolve():
        raise ValueError('Write a new SVG; preserve original source')
    original_root=safe_svg(source)
    original_dangling=local_references(original_root)
    if out.name=='frozen_original.svg':raise ValueError('Reserved output name')
    raw=source.read_bytes()
    if re.search(br'<\?xml[^>]*encoding=[\'\"](?!utf-8)[^\'\"]+',raw,re.I):
        raise ValueError('Byte-preserving editor supports UTF-8 SVG only')
    raw.decode('utf-8-sig')
    original=raw
    changes=[]
    ops=patches.get('operations',[])
    if not ops:
        raise ValueError('Patch has no operations')
    for i,op in enumerate(ops):
        provenance=check_source(op.get('source_ref'),source_root)
        if not provenance['ok']:
            raise ValueError(f'Patch {i}: invalid source_ref {provenance}')
        indexed=index_elements(raw)
        target=op.get('target_id')
        if target not in indexed:
            raise ValueError('Patch target does not exist: '+str(target))
        record=indexed[target]
        before=raw[record['start']:record['end']].decode('utf-8')
        action=op['op']
        if action=='set_text':
            if record['children'] or record['self_closing']:
                raise ValueError('set_text requires a leaf with explicit closing tag; target the individual tspan')
            start,end=record['open_end'],record['close_start']
            replacement=escape(str(op['value'])).encode('utf-8')
        elif action=='set_attr':
            name=op['attribute']
            if not re.fullmatch(r'[A-Za-z_][\w:.-]*',name) or name.lower().startswith('on') or name in ('id','xmlns') or name.startswith('xmlns:'):
                raise ValueError('Cannot change IDs/namespaces/events; use a safe visual attribute')
            tag=raw[record['start']:record['open_end']]
            requested=str(op['value'])
            if name in PRESENTATION:
                old_css=record['attrs'].get('style','')
                if re.search(r'(?:^|;)\s*'+re.escape(name)+r'\s*:',old_css,re.I) or b'<style' in raw or b':style' in raw:
                    requested=replace_style(old_css,name,requested)
                    name='style'
            attributes=re.finditer(rb'\s+([A-Za-z_:][\w:.-]*)\s*=\s*([\'\"])(.*?)\2',tag,re.S)
            match=next((m for m in attributes if m[1]==name.encode()),None)
            value=escape(requested,{'"':'&quot;',"'":'&apos;'}).encode()
            if match:
                start=record['start']+match.start(3)
                end=record['start']+match.end(3)
                replacement=value
            else:
                start=record['open_end']-(2 if record['self_closing'] else 1)
                end=start
                replacement=b' '+name.encode()+b'="'+value+b'"'
        elif action=='delete':
            if record['name'].split(':')[-1]=='svg':
                raise ValueError('Cannot delete the SVG root')
            start,end=record['start'],record['end']
            replacement=b''
        elif action=='add_child':
            if record['self_closing']:
                raise ValueError('add_child requires a non-self-closing parent')
            start=end=record['close_start']
            replacement=str(op['xml']).encode('utf-8')
        else:
            raise ValueError('Supported ops: set_text, set_attr, delete, add_child')
        candidate=raw[:start]+replacement+raw[end:]
        safe_svg(candidate.decode('utf-8'),text=True)
        index_elements(candidate)  # Duplicate IDs and malformed inserts fail before write.
        changes.append({'index':i,'region':op.get('region'),'value':op.get('value'),'attribute':op.get('attribute'),'op':action,'target_id':target,'reason':op.get('reason'),'source_ref':op['source_ref'],'provenance':provenance,'before_element':before,'replaced_byte_range':[start,end],'before_span':raw[start:end].decode('utf-8'),'after_span':replacement.decode('utf-8'),'untouched_prefix_equal':candidate[:start]==raw[:start],'untouched_suffix_equal':candidate[start+len(replacement):]==raw[end:]})
        raw=candidate
    dangling=local_references(safe_svg(raw.decode('utf-8'),text=True))-original_dangling
    if dangling:raise ValueError('Patch breaks internal SVG references: '+str(sorted(dangling)))
    if raw==original:raise ValueError('Patch left the source unchanged')
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_bytes(raw)
    frozen=out.parent/'frozen_original.svg'
    if frozen.resolve() not in (source.resolve(),out.resolve()):
        frozen.write_bytes(original)
    write_json(out.parent/'applied_patch.json',patches)
    report={'source':str(source.resolve()),'output':str(out.resolve()),'source_sha256':digest(source),'output_sha256':digest(out),'input_bytes':len(original),'output_bytes':len(raw),'preservation':'Each operation preserves every byte outside its declared replaced_byte_range. Text escaping may change only the selected span. No re-layout or XML reserialization. External fonts/images are not bundled automatically.','operations':changes}
    write_json(out.parent/'change_log.json',report)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source')
    p.add_argument('patch')
    p.add_argument('--out',default='/app/output/edited.svg')
    p.add_argument('--source-root',default='/input')
    args=p.parse_args()
    report=patch(args.source,read_json(args.patch),args.out,args.source_root)
    log('source_patched',out=args.out,operations=len(report['operations']),sha256=report['output_sha256'])

if __name__=='__main__':
    cli(main)
