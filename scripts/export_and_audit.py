"""Export real SVG previews, audit delivery, and checkpoint case-native result fields."""
from pathlib import Path
from xml.etree import ElementTree as ET
import argparse
import copy
import json
import math
import re
import shutil
import subprocess
import tempfile
from common import SVG, cli, digest, glyph_font, intersects, log, read_json, safe_svg, text_width, write_json

def svg_size(root):
    view=[float(x) for x in re.split(r'[ ,]+',root.get('viewBox','').strip()) if x]
    if len(view)!=4 or view[2]<=0 or view[3]<=0:
        raise ValueError('Explicit, positive viewBox required; preserve existing SVG, add viewBox only with source-based justification')
    def physical(value,fallback):
        m=re.fullmatch(r'([\d.]+)(px|mm|cm|in|pt)?',value or '')
        if not m:
            return fallback
        return float(m[1])*{'px':1,'mm':96/25.4,'cm':96/2.54,'in':96,'pt':96/72,None:1}[m[2]]
    return view,physical(root.get('width'),view[2]),physical(root.get('height'),view[3])

def style(el,inherited):
    result={**inherited,**el.attrib}
    for entry in el.get('style','').split(';'):
        if ':' in entry:
            key,value=entry.split(':',1)
            result[key.strip()]=value.strip().replace('!important','').strip()
    return result

def matplotlib_render(svg,pdf,png,dpi,font):
    """Strict simple-SVG renderer. Reject unsupported features instead of dropping them."""
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import pyplot as plt
    from matplotlib import patches, font_manager
    from matplotlib.lines import Line2D
    root=safe_svg(svg)
    supported={'svg','g','metadata','title','desc','rect','circle','ellipse','line','polyline','polygon','text'}
    allowed={'id','xmlns','width','height','viewBox','version','font-family','font-size','font-weight','font-style','fill','fill-opacity','stroke','stroke-width','stroke-opacity','stroke-dasharray','stroke-linecap','stroke-linejoin','text-anchor','x','y','x1','y1','x2','y2','cx','cy','r','rx','ry','points','style','opacity','display','visibility','data-compiler'}
    for e in root.iter():
        tag=e.tag.split('}')[-1]
        if tag not in supported:
            raise ValueError('Matplotlib subset cannot render <'+tag+'>; use a full SVG backend')
        for k,v in e.attrib.items():
            local=k.split('}')[-1]
            if local not in allowed and not k.startswith('data-') and not k.startswith('{http://www.inkscape.org/'):
                raise ValueError('Matplotlib subset cannot guarantee attribute '+k)
            if 'url(' in v:
                raise ValueError('Matplotlib subset cannot render paint servers or clipping')
        if tag=='text' and len(list(e)):
            raise ValueError('Nested text requires a full SVG backend')
        if e.get('style'):
            for key in [x.split(':',1)[0].strip() for x in e.get('style').split(';') if ':' in x]:
                if key not in allowed or key in ('display','visibility'):
                    raise ValueError('Unsupported CSS property '+key)
    view,pw,ph=svg_size(root)
    plt.rcParams.update({'pdf.fonttype':42,'svg.fonttype':'none','axes.unicode_minus':False})
    fig=plt.figure(figsize=(pw/96,ph/96),dpi=96)
    ax=fig.add_axes([0,0,1,1])
    ax.set_xlim(view[0],view[0]+view[2])
    ax.set_ylim(view[1]+view[3],view[1])
    ax.set_axis_off()
    fp=font_manager.FontProperties(fname=font['path'])
    unit_to_pt=pw/view[2]*72/96
    def draw(e,inherited):
        st=style(e,inherited)
        tag=e.tag.split('}')[-1]
        if st.get('display')=='none' or st.get('visibility')=='hidden':
            return
        if tag in ('metadata','title','desc'):
            return
        fill=st.get('fill','#000000')
        stroke=st.get('stroke','none')
        alpha=float(st.get('opacity',1))
        if st.get('fill-opacity') or st.get('stroke-opacity'):
            if st.get('fill-opacity')!=st.get('stroke-opacity'):
                raise ValueError('Independent stroke/fill opacity requires a full SVG backend')
            alpha*=float(st.get('fill-opacity',1))
        kw={'facecolor':fill if fill!='none' else 'none','edgecolor':stroke,'linewidth':float(st.get('stroke-width',1))*unit_to_pt,'alpha':alpha,'zorder':2}
        if st.get('stroke-dasharray') and st['stroke-dasharray']!='none':
            kw['linestyle']=(0,[float(n)*unit_to_pt for n in re.split(r'[ ,]+',st['stroke-dasharray'])])
        num=lambda key,default=0: float(st.get(key,default))
        if tag=='rect':
            x,y,w,h=num('x'),num('y'),num('width'),num('height')
            radius=num('rx')
            if radius:
                ax.add_patch(patches.FancyBboxPatch((x,y),w,h,boxstyle=f'round,pad=0,rounding_size={radius}',**kw))
            else:
                ax.add_patch(patches.Rectangle((x,y),w,h,**kw))
        elif tag in ('ellipse','circle'):
            ax.add_patch(patches.Ellipse((num('cx'),num('cy')),2*num('r' if tag=='circle' else 'rx'),2*num('r' if tag=='circle' else 'ry'),**kw))
        elif tag=='line':
            ax.add_line(Line2D([num('x1'),num('x2')],[num('y1'),num('y2')],color=stroke,linewidth=kw['linewidth'],linestyle=kw.get('linestyle','-'),alpha=alpha,zorder=2))
        elif tag in ('polyline','polygon'):
            numbers=[float(x) for x in re.split(r'[ ,\s]+',st['points'].strip())]
            if len(numbers)%2:
                raise ValueError('Invalid SVG points')
            points=list(zip(numbers[::2],numbers[1::2]))
            ax.add_patch(patches.Polygon(points,closed=tag=='polygon',**kw))
        elif tag=='text':
            if st.get('font-weight','normal') not in ('normal','400') or st.get('font-style','normal')!='normal':
                raise ValueError('Styled font needs full SVG backend to preserve exact face')
            ax.text(num('x'),num('y'),e.text or '',fontproperties=fp,fontsize=num('font-size',14)*unit_to_pt,ha={'start':'left','middle':'center','end':'right'}[st.get('text-anchor','start')],va='baseline',color=fill,alpha=alpha,zorder=2)
        for child in e:
            draw(child,st)
    try:
        draw(root,{'fill':'#000000','stroke':'none'})
        fig.savefig(pdf,metadata={'CreationDate':None,'ModDate':None,'Creator':'source-bound-simple-svg-renderer'})
        fig.savefig(png,dpi=dpi)
    finally:
        plt.close(fig)

def render(svg,out,dpi=300,forced=None):
    root=safe_svg(svg)
    _,pw,ph=svg_size(root)
    width,height=round(pw*dpi/96),round(ph*dpi/96)
    if width*height>80000000:
        raise ValueError('PNG would exceed 80 million pixels; reduce canvas or split panels')
    text=''.join(''.join(e.itertext()) for e in root.iter() if e.tag.split('}')[-1]=='text')
    font=glyph_font(text,root.get('font-family'))
    if not font['coverage']:
        return {'ok':False,'attempts':[],'font':font,'reason':'no_font_covers_actual_labels'}
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    pdf=out/(Path(svg).stem+'.pdf')
    png=out/(Path(svg).stem+'.png')
    attempts=[]
    candidates=[forced] if forced else ['inkscape','rsvg-convert','cairosvg','weasyprint','matplotlib']
    with tempfile.TemporaryDirectory(prefix='source-bound-svg-') as temp:
        temp=Path(temp)
        copyroot=copy.deepcopy(root)
        is_compiled=bool(root.get('data-compiler'))
        for e in copyroot.iter():
            if is_compiled and e.tag.split('}')[-1]=='text':
                e.set('font-family',font['family'])
                old=e.get('style','')
                e.set('style',old+';font-family:'+font['family']+' !important')
        rendered=temp/'render.svg'
        if is_compiled:ET.ElementTree(copyroot).write(rendered,encoding='utf-8',xml_declaration=True)
        else:shutil.copyfile(svg,rendered)
        for backend in candidates:
            tp,tn=temp/'trial.pdf',temp/'trial.png'
            for p in (tp,tn):
                p.unlink(missing_ok=True)
            try:
                if backend=='inkscape':
                    exe=shutil.which('inkscape')
                    if not exe:
                        raise ImportError('inkscape not found')
                    for ext,target in [('pdf',tp),('png',tn)]:
                        subprocess.run([exe,str(rendered),'--export-type='+ext,'--export-filename='+str(target),'--export-area-page','--export-dpi='+str(dpi)],check=True,capture_output=True,timeout=90)
                elif backend=='rsvg-convert':
                    exe=shutil.which('rsvg-convert')
                    if not exe:
                        raise ImportError('rsvg-convert not found')
                    subprocess.run([exe,'-f','pdf','-o',str(tp),str(rendered)],check=True,capture_output=True,timeout=90)
                    subprocess.run([exe,'-f','png','-w',str(width),'-h',str(height),'-o',str(tn),str(rendered)],check=True,capture_output=True,timeout=90)
                elif backend=='cairosvg':
                    import cairosvg
                    cairosvg.svg2pdf(url=str(rendered),write_to=str(tp))
                    cairosvg.svg2png(url=str(rendered),write_to=str(tn),output_width=width,output_height=height)
                elif backend=='weasyprint':
                    from weasyprint import HTML, CSS
                    HTML(string='<html><body>'+ET.tostring(copyroot,encoding='unicode')+'</body></html>',base_url=str(temp)).write_pdf(tp,stylesheets=[CSS(string=f'@page {{ size:{pw/96}in {ph/96}in; margin:0 }} body {{margin:0}} svg {{display:block}}')])
                    import fitz
                    with fitz.open(tp) as doc:
                        doc[0].get_pixmap(dpi=dpi).save(tn)
                elif backend=='matplotlib':
                    # Render original SVG; our own font path is applied directly.
                    matplotlib_render(svg,tp,tn,dpi,font)
                else:
                    raise ValueError('Unknown backend '+str(backend))
                if not tp.is_file() or not tn.is_file() or tp.stat().st_size<100 or tn.stat().st_size<100:
                    raise ValueError('Backend failed to produce complete PDF/PNG')
                from PIL import Image
                with Image.open(tn) as im:
                    im.save(tn.with_name('dpi.png'),dpi=(dpi,dpi))
                tn.with_name('dpi.png').replace(tn)
                qa=pixel_pdf_audit(tp,tn,width,height,dpi)
                if qa['errors']:
                    raise ValueError('Backend output QA failed: '+str(qa['errors']))
                shutil.copyfile(tp,pdf)
                shutil.copyfile(tn,png)
                attempts.append({'backend':backend,'ok':True})
                return {'ok':True,'backend':backend,'pdf':str(pdf),'png':str(png),'font':font,'attempts':attempts,'pixel_pdf':qa,'render_font_override':font['family'] if is_compiled or backend=='matplotlib' else None}
            except Exception as exc:
                attempts.append({'backend':backend,'ok':False,'reason':str(exc)[:2000]})
    return {'ok':False,'attempts':attempts,'font':font,'reason':'no_backend_produced_verified_exports'}

def pixel_pdf_audit(pdf,png,expected_width,expected_height,dpi):
    result={'errors':[],'warnings':[]}
    try:
        from PIL import Image, ImageStat
        with Image.open(png) as original:
            result['pixels']=list(original.size)
            result['dpi']=list(original.info.get('dpi',(0,0)))
            rgba=original.convert('RGBA')
            rgb=Image.new('RGBA',rgba.size,'white')
            rgb.alpha_composite(rgba)
            small=rgb.convert('RGB')
            small.thumbnail((1000,1000))
            stat=ImageStat.Stat(small)
            result['pixel_variance']=sum(stat.var)/3
            pixels=list(small.getdata())
            result['nonwhite_fraction']=sum(min(p)<245 for p in pixels)/len(pixels)
        if any(abs(a-b)>2 for a,b in zip(result['pixels'],(expected_width,expected_height))):
            result['errors'].append('png_dimensions_mismatch')
        if min(result['dpi'])<dpi-1:
            result['errors'].append('png_dpi_missing_or_too_low')
        if result['pixel_variance']<.1 or result['nonwhite_fraction']<.0001:
            result['errors'].append('blank_or_near_blank_png')
    except Exception as exc:
        result['errors'].append('png_unreadable: '+str(exc))
    try:
        import fitz
        with fitz.open(pdf) as doc:
            if len(doc)!=1:
                result['errors'].append('expected_one_page_pdf')
            page=doc[0]
            result['pdf_page_size_pt']=list(page.rect)[2:]
            expected=[expected_width/dpi*72,expected_height/dpi*72]
            if any(abs(a-b)>1 for a,b in zip(result['pdf_page_size_pt'],expected)):
                result['errors'].append('pdf_physical_dimensions_mismatch')
            result['pdf_vector_paths']=len(page.get_drawings())
            images=page.get_images(full=True)
            result['pdf_image_count']=len(images)
            fullpage=False
            for image in images:
                for rect in page.get_image_rects(image[0]):
                    if rect.get_area()>.9*page.rect.get_area():
                        fullpage=True
            result['fullpage_raster']=fullpage
            if fullpage or not result['pdf_vector_paths']:
                result['errors'].append('pdf_not_verified_vector')
            fonts=page.get_fonts(full=True)
            result['pdf_fonts']=[{'name':f[3],'xref':f[0],'embedded':bool(doc.extract_font(f[0])[3])} for f in fonts]
            if any(not f['embedded'] for f in result['pdf_fonts']):
                result['errors'].append('pdf_font_not_embedded')
            # Actually render the vector PDF as another corruption/availability check.
            pix=page.get_pixmap(matrix=fitz.Matrix(.5,.5))
            result['pdf_render_probe_pixels']=[pix.width,pix.height]
            result['pdf_text_sample']=page.get_text()[:160]
    except ImportError:
        result['warnings'].append('pdf_vector_fonts_unverified_without_PyMuPDF; inspect with pdffonts and a PDF renderer')
    except Exception as exc:
        result['errors'].append('pdf_unreadable: '+str(exc))
    return result

def geometry_audit(root,layer_policy='compiler',ir=None):
    view,_,_=svg_size(root)
    result={'errors':[],'warnings':[],'violations':[]}
    if root.get('data-compile-status','complete')!='complete':
        result['errors'].append('incomplete_svg_compilation')
    ids=[e.get('id') for e in root.iter() if e.get('id')]
    if len(ids)!=len(set(ids)):
        result['errors'].append('duplicate_svg_ids')
    if layer_policy=='compiler':
        from svg_compiler import LAYERS
        from integrity import readback
        result['readback']=readback(root,ir)
        if result['readback']['errors']:
            result['errors'].append('semantic_svg_mismatch')
            result['violations'].extend(result['readback']['errors'])
        missing=['layer-'+x for x in LAYERS if 'layer-'+x not in ids]
        if missing:
            result['errors'].append('missing_layers:'+','.join(missing))
    texts=[e for e in root.iter() if e.tag.split('}')[-1]=='text']
    result['editable_text_count']=len(texts)
    if not texts:
        result['warnings'].append('no_editable_text_found; confirm label-free source or outlined text')
    boxes={e.get('id'): [float(x) for x in e.get('data-node-box').split()] for e in root.iter() if e.get('data-node-box') and e.get('data-container')!='true'}
    def violation(code,ident,bbox,**details):
        result['violations'].append({'code':code,'element_id':ident,'bbox':bbox,**details})
    for i,(aid,a) in enumerate(boxes.items()):
        for bid,b in list(boxes.items())[i+1:]:
            if intersects(a,b):
                violation('node_overlap',aid,a,other_id=bid,other_bbox=b)
    textboxes=[]
    transforms=any(e.get('transform') for e in root.iter())
    for e in root.iter():
        bbox=e.get('data-bbox') or e.get('data-node-box')
        if bbox:
            box=[float(x) for x in bbox.split()]
            left,top=box[0]-view[0],box[1]-view[1]
            delta={'left':min(0,left),'top':min(0,top),'right':max(0,left+box[2]-view[2]),'bottom':max(0,top+box[3]-view[3])}
            if any(delta.values()):
                violation('canvas_overflow',e.get('id'),box,overflow=delta)
            if e.tag.split('}')[-1]=='text':
                owner=e.get('data-owner')
                if owner in boxes:
                    b=boxes[owner]
                    if box[0]<b[0] or box[1]<b[1] or box[0]+box[2]>b[0]+b[2] or box[1]+box[3]>b[1]+b[3]:
                        violation('label_outside_owner',e.get('id'),box,owner=owner,owner_bbox=b)
                for nid,nb in boxes.items():
                    if nid!=owner and intersects(box,nb):
                        violation('text_node_overlap',e.get('id'),box,other_id=nid)
                for tid,tb in textboxes:
                    if intersects(box,tb):
                        violation('text_text_overlap',e.get('id'),box,other_id=tid)
                textboxes.append((e.get('id'),box))
    if not boxes or transforms:
        result['warnings'].append('general_svg_geometry_unknown; transforms/curves/clips require visual review or full-renderer bounding-box query')
    if result['violations']:
        result['errors'].append('geometry_violations')
    result['limitation']='Compiler annotation boxes are conservative text estimates, not a complete glyph/collision proof. Source/chart SVG transforms are not flattened. Visually inspect all previews.'
    return result

def contract_keys(contract):
    if not contract:
        return []
    if isinstance(contract,list):
        return [x if isinstance(x,str) else x.get('name',x.get('field')) for x in contract]
    if not isinstance(contract,dict):
        return []
    if 'properties' in contract:
        return list(contract['properties'])
    if 'fields' in contract:
        f=contract['fields']
        return list(f) if isinstance(f,dict) else contract_keys(f)
    if 'required_fields' in contract:
        return contract_keys(contract['required_fields'])
    return [k for k in contract if k not in ('$schema','type','required','description','additionalProperties')]

def result_checkpoint(case,out,fields=None,contract=None,report=None,ir=None,review=None,initialize=False):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    contract=contract if contract is not None else case.get('output_contract')
    path=out/'result.json'
    data=read_json(path) if path.exists() else {}
    incoming_id=case.get('case_id',case.get('id',ir['meta']['case_id'] if ir else None))
    if incoming_id and data.get('case_id') not in (None,incoming_id):
        data={}
    if fields:
        data.update(fields)
    keys=[x for x in contract_keys(contract) if x]
    for key in keys:
        data.setdefault(key,None)
    data['case_id']=case.get('case_id',case.get('id',ir['meta']['case_id'] if ir else None))
    data['status']='partial'
    props=contract.get('properties',{}) if isinstance(contract,dict) else {}
    closed=isinstance(contract,dict) and contract.get('additionalProperties') is False
    native={k:v for k,v in data.items() if k in keys and k not in ('status','case_id') and v is not None}
    if data.get('uncertainty') is None:data['uncertainty']=[]
    if not isinstance(data['uncertainty'],list):
        data['uncertainty']=[data['uncertainty']]
    if data.get('change_log') is None:data['change_log']=[]
    if data.get('sources') is None:data['sources']=[]
    if ir:
        uncertainty=ir['uncertainties_and_conflicts']
        data['uncertainty']=[x for x in data['uncertainty'] if not isinstance(x,dict) or x.get('origin')!='ir']+[dict(x,origin='ir') for x in uncertainty if x.get('resolution_status')!='resolved']
    if (out/'provenance.json').exists():
        data['sources']=read_json(out/'provenance.json').get('provenance',[])
    if (out/'change_log.json').exists():
        data['change_log']=read_json(out/'change_log.json')
    artifacts=[]
    for artifact in sorted(out.iterdir()):
        if artifact.is_file() and artifact.suffix in ('.svg','.pdf','.png','.json') and artifact.name not in ('result.json','export_audit.json','delivery_checks.json'):
            artifacts.append({'path':artifact.name,'bytes':artifact.stat().st_size,'sha256':digest(artifact)})
    data['artifacts']=artifacts
    data.update(native)
    if closed:
        data={k:v for k,v in data.items() if k in props or k=='case_id'}
    unresolved=[x for x in (ir or {}).get('uncertainties_and_conflicts',[]) if x.get('resolution_status')!='resolved']
    issues=[]
    if data['case_id'] is None:
        issues.append('case_id_missing')
    if not keys:
        issues.append('output_contract_not_machine_readable; Agent must transcribe all task.md fields into --result-fields and --contract')
    missing=[k for k in keys if data.get(k) is None]
    if missing:
        issues.append('native_fields_unfilled:'+','.join(missing))
    if not initialize and report:
        if review and review.get('svg_sha256')!=report.get('svg_sha256'):
            issues.append('review_missing_or_stale_svg_sha256')
        if not ir and report.get('layer_policy')=='compiler':
            issues.append('source_ir_required_for_final_verification')
        acknowledged=set(review.get('acknowledged_warnings',[])) if review else set()
        if report.get('errors') or any(w not in acknowledged for w in report.get('warnings',[])):
            issues.append('export_QA_errors_or_unverified_checks')
        if not report.get('render',{}).get('ok'):
            issues.append('exports_incomplete')
    else:
        issues.append('checkpoint_only')
    if not review or not review.get('source_reviewed') or not review.get('visual_reviewed'):
        issues.append('agent_source_and_visual_review_pending')
    elif not review.get('evidence'):
        issues.append('review_evidence_missing')
    if unresolved or (data.get('uncertainty') and 'uncertainty' not in native):
        issues.append('unresolved_uncertainty')
    # Candidate status must satisfy the native schema too. Never replace unknowns
    # with plausible scientific values just to satisfy required fields.
    def set_status():
        outcome='completed' if not issues else ('failed' if not initialize and not any(a['path'].endswith(('.svg','.png','.pdf')) for a in artifacts) else 'partial')
        if not closed or 'status' in props:data['status']=outcome
        return outcome
    set_status()
    if isinstance(contract,dict) and 'properties' in contract:
        try:
            import jsonschema
            for err in jsonschema.Draft202012Validator(contract).iter_errors(data):
                issues.append('native_schema:'+str(list(err.path))+':'+err.message)
        except ImportError:
            issues.append('native_schema_types_unverified_without_jsonschema')
    checks={'status':set_status(),'contract_fields':keys,'unfilled_fields':missing,'issues':issues,'review':review,'artifacts':artifacts,'open_questions':unresolved}
    write_json(out/'delivery_checks.json',checks)
    write_json(path,data)
    return data

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('svg',nargs='?')
    p.add_argument('--out-dir',default='/app/output')
    p.add_argument('--dpi',type=int)
    p.add_argument('--backend',choices=['inkscape','rsvg-convert','cairosvg','weasyprint','matplotlib'])
    p.add_argument('--existing-exports',action='store_true',help='Audit chart/native renderer PDF and PNG with the same stem')
    p.add_argument('--layer-policy',choices=['compiler','source','chart'],default='compiler')
    p.add_argument('--case')
    p.add_argument('--ir')
    p.add_argument('--source-root',help='Actual material root; defaults to case.json parent or /input')
    p.add_argument('--contract',help='Native output_contract JSON transcribed from task.md when needed')
    p.add_argument('--result-fields',help='Agent-populated native result field JSON; preserved without flattening')
    p.add_argument('--review',help='Honest Agent review: source_reviewed, visual_reviewed, evidence')
    p.add_argument('--build',action='store_true',help='Checkpoint, validate, dispatch IR, export and audit in one call')
    p.add_argument('--original',help='Original editable SVG for --build source_edit')
    p.add_argument('--patch',help='Operations JSON for --build source_edit')
    p.add_argument('--binding',help='Select one chart binding, otherwise create all panels')
    p.add_argument('--initialize',action='store_true',help='Write partial result checkpoint before compilation')
    args=p.parse_args()
    if args.dpi is not None and args.dpi<300:
        raise ValueError('Use at least 300 DPI')
    out=Path(args.out_dir)
    out.mkdir(parents=True,exist_ok=True)
    case=read_json(args.case) if args.case else {}
    ir=read_json(args.ir) if args.ir else None
    args.dpi=args.dpi or (ir['meta']['canvas']['dpi'] if ir else 300)
    kwargs={'fields':read_json(args.result_fields) if args.result_fields else None,'contract':read_json(args.contract) if args.contract else None,'ir':ir,'review':read_json(args.review) if args.review else None}
    result_checkpoint(case,out,initialize=True,**kwargs)
    if args.initialize:
        log('result_checkpointed',out=str(out/'result.json'),status='partial')
        return
    source_root=args.source_root or case.get('source_root',str(Path(args.case).parent) if args.case else '/input')
    if ir and case.get('case_id') and case['case_id']!=ir['meta']['case_id']:
        raise ValueError('IR case_id must equal case.json case_id')
    if args.build:
        if not ir or args.svg:raise ValueError('Supply --ir and omit positional SVG for --build')
        from ir_validator import validate
        valid=validate(ir,source_root)
        write_json(out/'provenance.json',valid)
        if not valid['valid']:
            raise ValueError('Correct IR first: '+str(valid['issues'][:3]))
        write_json(out/'diagram_ir.json',ir)
        kind=ir['meta']['diagram_type']
        if kind=='source_edit':
            from source_patch_editor import patch
            if not args.original or not args.patch:raise ValueError('Source edit requires --original and --patch')
            args.svg=out/'edited.svg'
            patch(args.original,read_json(args.patch),args.svg,source_root)
            args.layer_policy='source'
        elif kind=='data_chart':
            from chart_builder import build
            made=build(ir,args.binding or '*',source_root,out)
            args.svg=made['exports']['svg']
            args.existing_exports=True
            args.layer_policy='chart'
        else:
            from svg_compiler import compile_svg
            args.svg=out/'diagram.svg'
            args.layer_policy='compiler'
            layout=compile_svg(ir,args.svg,valid)
            write_json(out/'diagram.layout.json',layout)
    if not args.svg:raise ValueError('Supply SVG, --build or --initialize')
    root=safe_svg(args.svg)
    final_svg=out/Path(args.svg).name
    if final_svg.resolve()!=Path(args.svg).resolve():
        shutil.copyfile(args.svg,final_svg)
    geometry=geometry_audit(root,args.layer_policy,ir)
    _,pw,ph=svg_size(root)
    text=''.join(''.join(e.itertext()) for e in root.iter() if e.tag.split('}')[-1]=='text')
    if args.existing_exports:
        stem=Path(args.svg)
        pdf,png=stem.with_suffix('.pdf'),stem.with_suffix('.png')
        if stem.resolve()!=final_svg.resolve():
            for path in (pdf,png):shutil.copyfile(path,out/path.name)
            pdf,png=final_svg.with_suffix('.pdf'),final_svg.with_suffix('.png')
        qa=pixel_pdf_audit(pdf,png,round(pw*args.dpi/96),round(ph*args.dpi/96),args.dpi)
        font=glyph_font(text,root.get('font-family'))
        rendering={'ok':not qa['errors'],'backend':'existing-native-exports','pdf':str(pdf),'png':str(png),'pixel_pdf':qa,'font':font}
    else:
        rendering=render(args.svg,out,args.dpi,args.backend)
    report={'svg':str(Path(args.svg).resolve()),'svg_sha256':digest(args.svg),'layer_policy':args.layer_policy,'geometry':geometry,'render':rendering,'errors':list(geometry['errors']),'warnings':list(geometry['warnings'])}
    if ir and ir['meta'].get('allow_canvas_growth') is False:
        c=ir['meta']['canvas']
        factor=96/25.4 if c['unit']=='mm' else 1
        if abs(c['width']*factor-pw)>.1 or abs(c['height']*factor-ph)>.1:
            report['errors'].append('fixed_canvas_mismatch')
    if not rendering['ok']:
        report['errors'].append('render_failed')
    if not rendering.get('font',{}).get('coverage'):
        report['errors'].append('font_glyph_coverage_unverified')
    if rendering.get('ok') and rendering.get('backend')=='matplotlib' and args.layer_policy=='source':
        report['warnings'].append('check_source_font_substitution')
    report['errors']+=rendering.get('pixel_pdf',{}).get('errors',[])
    report['warnings']+=rendering.get('pixel_pdf',{}).get('warnings',[])
    source_root=args.source_root or case.get('source_root',str(Path(args.case).parent) if args.case else '/input')
    if args.layer_policy=='source' and rendering['ok']:
        from source_patch_editor import edit_audit
        try:
            diff=edit_audit(args.svg,rendering['png'],rendering,source_root if args.source_root or args.case else None)
            report['edit_diff']=diff
            report['errors'].extend(diff['errors'])
            report['warnings'].extend(diff['warnings'])
        except Exception as exc:
            report['errors'].append('patch_verification_failed:'+str(exc))
    if args.layer_policy=='chart':
        from chart_builder import prepare
        stem=Path(args.svg)
        mapping=stem.parent/('data_mapping.json' if stem.stem=='chart' else stem.stem+'.mapping.json')
        if mapping.exists():
            rec=read_json(mapping)
            for ext,sha in rec['hashes'].items():
                if digest(stem.with_suffix('.'+ext))!=sha:report['errors'].append('chart_export_changed:'+ext)
            if ir:
                for panel in rec.get('panels',[rec]):
                    b=next((x for x in ir['data_bindings'] if x['id']==panel['binding_id']),None)
                    if not b:report['errors'].append('unknown_panel')
                    else:
                        fresh=prepare(b,source_root)
                        for key in ['source_sha256','series','x_values','errors','axes','plotted_point_source_rows']:
                            if panel.get(key)!=fresh[key]:report['errors'].append('mapping_mismatch:'+key)
        else:report['warnings'].append('custom_chart_mapping_needs_review')
    if ir:
        from ir_validator import validate
        source_root=args.source_root or case.get('source_root',str(Path(args.case).parent) if args.case else '/input')
        validation=validate(ir,source_root)
        if args.layer_policy=='source' and report.get('edit_diff'):
            checks=report['edit_diff']['source_checks']
            operations=read_json(Path(args.svg).parent/'change_log.json')['operations']
            for op,check in zip(operations,checks):
                validation['provenance'].append(dict(check,id=op['target_id'],kind='patch',source_ref=op['source_ref']))
            validation['source_total']+=len(checks)
            validation['source_verified']+=sum(c['ok'] for c in checks)
            validation['source_coverage']=validation['source_verified']/max(1,validation['source_total'])
        write_json(out/'provenance.json',validation)
        if not validation['valid'] or validation['source_coverage']<1:
            report['errors'].append('IR_or_source_validation_incomplete')
        for item in validation['issues']:
            if item['level']=='warning':
                report['warnings'].append(item['code']+':'+item['path'])
    write_json(out/(Path(args.svg).stem+'.audit.json'),report)
    write_json(out/'export_audit.json',report)
    result=result_checkpoint(case,out,report=report,**kwargs)
    log('exports_audited',out=str(out/'export_audit.json'),errors=report['errors'],warnings=report['warnings'],result_status=read_json(out/'delivery_checks.json')['status'])
    return 0 if not report['errors'] else 2

if __name__=='__main__':
    cli(main)
