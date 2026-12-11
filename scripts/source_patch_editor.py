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

def patch(source,patches,out,source_root):
    source=Path(source)
    out=Path(out)
    if source.resolve()==out.resolve():
        raise ValueError('Write a new SVG; preserve original source')
    safe_svg(source)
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
            attributes=re.finditer(rb'\s+([A-Za-z_:][\w:.-]*)\s*=\s*([\'\"])(.*?)\2',tag,re.S)
            match=next((m for m in attributes if m[1]==name.encode()),None)
            value=escape(str(op['value']),{'"':'&quot;',"'":'&apos;'}).encode()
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
        changes.append({'index':i,'op':action,'target_id':target,'reason':op.get('reason'),'source_ref':op['source_ref'],'provenance':provenance,'before_element':before,'replaced_byte_range':[start,end],'before_span':raw[start:end].decode('utf-8'),'after_span':replacement.decode('utf-8'),'untouched_prefix_equal':candidate[:start]==raw[:start],'untouched_suffix_equal':candidate[start+len(replacement):]==raw[end:]})
        raw=candidate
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
