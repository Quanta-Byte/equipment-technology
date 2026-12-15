"""Build editable charts directly from source rows; never supply synthetic values."""
from pathlib import Path
import argparse
import csv
import json
import math
import re
import statistics
from common import ROOT, check_source, cli, digest, glyph_font, log, read_json, resolve_file, write_json

def load_rows(binding, source_root):
    path=resolve_file(binding['file'],source_root)
    fmt=binding['format']
    if fmt in ('csv','tsv'):
        with path.open(encoding='utf-8-sig',newline='') as f:
            reader=csv.DictReader(f,delimiter='\t' if fmt=='tsv' else ',')
            if not reader.fieldnames or len(reader.fieldnames)!=len(set(reader.fieldnames)):
                raise ValueError('Missing or duplicate data columns')
            rows=list(reader)
    elif fmt=='json':
        rows=read_json(path)
        for key in binding.get('json_path','').strip('/').split('/'):
            if key:
                key=key.replace('~1','/').replace('~0','~')
                rows=rows[int(key)] if isinstance(rows,list) else rows[key]
        if not isinstance(rows,list) or not all(isinstance(r,dict) for r in rows):
            raise ValueError('JSON data must resolve to an array of row objects')
    elif fmt in ('xlsx','xlsm'):
        import openpyxl
        book=openpyxl.load_workbook(path,read_only=True,data_only=True)
        try:
            sheet=binding.get('sheet')
            if not sheet or sheet not in book.sheetnames:
                raise ValueError('Specify an existing worksheet explicitly')
            values=iter(book[sheet].values)
            names=list(next(values))
            if not all(isinstance(x,str) for x in names) or len(names)!=len(set(names)):
                raise ValueError('Worksheet header must contain unique text column names')
            rows=[dict(zip(names,row)) for row in values]
        finally:
            book.close()
    else:
        raise ValueError('Unsupported data format; convert legacy .xls explicitly with recorded provenance')
    lo,hi=binding['row_range']
    if not 1<=lo<=hi<=len(rows):
        raise ValueError('row_range is inclusive, 1-based DATA rows excluding the header, and must exist')
    selected=rows[lo-1:hi]
    columns=[binding['x_column']]+binding['y_columns']
    if any(any(k not in row for k in columns) for row in selected):
        raise ValueError('Requested columns absent in actual source rows')
    return path,rows,selected

def numeric(value, column):
    if isinstance(value,bool) or value is None or str(value).strip()=='':
        raise ValueError('Missing or nonnumeric value in '+column+'; no silent imputation')
    result=float(value)
    if not math.isfinite(result):
        raise ValueError('Non-finite value in '+column)
    return result

# Dimension, scale to the SI base for this small, explicit conversion table.
UNITS={'s':('time',1),'min':('time',60),'h':('time',3600),'ms':('time',.001),
       'V':('voltage',1),'mV':('voltage',.001),'µV':('voltage',1e-6),
       'm':('length',1),'cm':('length',.01),'mm':('length',.001),'µm':('length',1e-6),
       'g':('mass',1),'mg':('mass',.001),'kg':('mass',1000),
       'L':('volume',1),'mL':('volume',.001),'µL':('volume',1e-6),
       'Pa':('pressure',1),'kPa':('pressure',1000),'MPa':('pressure',1e6)}
def units_for(b):
    factors={}
    axes={}
    for axis,columns in [('x',[b['x_column']]),('y',b['y_columns'])]:
        targets=set()
        for col in columns:
            if not b['units'].get(col):raise ValueError('Missing source unit for '+col)
            source=b['units'][col].replace('μ','µ')
            target=b.get('display_units',{}).get(col,source).replace('μ','µ')
            suffix=col.rsplit('_',1)[-1] if '_' in col else ''
            if suffix in UNITS and source in UNITS and suffix!=source and UNITS[suffix][0]==UNITS[source][0]:
                raise ValueError('Source header unit disagrees with declared unit for '+col)
            if source!=target and (source not in UNITS or target not in UNITS or UNITS[source][0]!=UNITS[target][0]):
                raise ValueError('Unsupported unit conversion '+source+' -> '+target)
            factors[col]=UNITS[source][1]/UNITS[target][1] if source!=target else 1
            targets.add(target)
        if len(targets)!=1:raise ValueError('Mixed displayed units require separate axes/panels')
        unit=targets.pop()
        label=b[axis+'_label']
        # A source label may contain a qualifier after the unit, e.g. (s) (elapsed).
        parts=[part.strip().replace('μ','µ') for part in re.findall(r'[\[(（]([^\[\]()（）]+)[\])）]',label)]
        recognized=[part for part in parts if part in UNITS or part in ('%','°C','K','Hz','kHz','MHz','nm','A','mA','W','kW')]
        if any(part!=unit for part in recognized):
            raise ValueError('Axis unit mismatch: '+label+' expected '+unit)
        axes[axis]=label if unit in parts or unit=='1' else f'{label} ({unit})'
    return factors,axes

def prepare(b,base):
    provenance=check_source(b['source_ref'],base)
    if not provenance['ok']:raise ValueError('Unverified table: '+str(provenance))
    path,allrows,rows=load_rows(b,base)
    if path!=resolve_file(b['source_ref']['file'],base):raise ValueError('Data source file mismatch')
    if b.get('sheet') and not b['source_ref']['location'].startswith('sheet:'+b['sheet']+'!'):
        raise ValueError('Source sheet does not match the binding')
    factors,axes=units_for(b)
    xkey=b['x_column']
    ys=b['y_columns']
    if len(set(ys))!=len(ys):raise ValueError('Duplicate mapped series')
    kind=b['chart_type']
    raw_x=[r[xkey] for r in rows]
    if any(x is None or not str(x).strip() for x in raw_x):raise ValueError('Missing x value')
    if kind in ('line','scatter','combo') or factors[xkey]!=1:
        xs=[numeric(x,xkey)*factors[xkey] for x in raw_x]
    else:xs=list(raw_x)
    vals={c:[numeric(r[c],c)*factors[c] for r in rows] for c in ys}
    errors={}
    for c,ec in b.get('error_columns',{}).items():
        if c not in ys or not b.get('error_kind') or b['aggregation']!='none' or kind in ('box','heatmap'):
            raise ValueError('Specify original error_kind and raw error columns for unaggregated series')
        if b['units'].get(ec)!=b['units'][c]:raise ValueError('Error column unit mismatch')
        errors[c]=[numeric(r[ec],ec)*factors[c] for r in rows]
        if min(errors[c])<0:raise ValueError('Negative error magnitude')
    if kind=='heatmap' and b.get('axis_limits'):
        raise ValueError('Heatmap axes index cells. Select the source range instead of numeric axis limits')
    if kind=='box' and b['aggregation']!='none':raise ValueError('Boxplots require raw observations')
    groups={}
    for i,x in enumerate(xs):groups.setdefault(x,[]).append(i)
    indices=[[i] for i in range(len(rows))]
    if b['aggregation']!='none':
        indices=list(groups.values())
        fun=statistics.mean if b['aggregation']=='mean' else sum
        vals={c:[fun(v[i] for i in idx) for idx in indices] for c,v in vals.items()}
        xs=list(groups)
    if kind=='combo' and not (set(b.get('bar_columns',[]))<set(ys) and b.get('bar_columns')):
        raise ValueError('combo requires bar_columns and at least one line series')
    if kind=='combo' and len(set(xs))!=len(xs):raise ValueError('Duplicate numeric x positions overlap combo bars')
    return {'binding_id':b['id'],'source_file':str(path),'source_sha256':digest(path),'source_ref':b['source_ref'],
            'provenance':provenance,'original_row_count':len(allrows),'selected_data_row_range':b['row_range'],
            'selected_row_count':len(rows),'columns':[xkey]+ys,'units':b['units'],'scale_factors':factors,
            'axes':axes,'aggregation':b['aggregation'],'x_values':xs,'series':vals,'errors':errors,
            'error_kind':b.get('error_kind'),'plotted_point_source_rows':[[i+b['row_range'][0] for i in idx] for idx in indices],
            'raw_selected_rows':[{k:str(v) if not isinstance(v,(int,float,str,bool,type(None))) else v for k,v in r.items() if k in [xkey]+ys+list(b.get('error_columns',{}).values())} for r in rows],
            'raw_x_values':[str(x) if not isinstance(x,(int,float,str)) else x for x in raw_x],
            'summary':{c:{'n':len(v),'min':min(v),'max':max(v),'mean':statistics.mean(v)} for c,v in vals.items()}}

def draw(ax,b,r,colors):
    kind=b['chart_type']
    xs,vals=r['x_values'],r['series']
    names=b.get('series_labels',{})
    def name(c):
        if c in names:return names[c]
        old=b['units'][c]
        return c.removesuffix('_'+old) if r['scale_factors'][c]!=1 else c
    labels=[name(c) for c in vals]
    if kind=='heatmap':
        im=ax.imshow(list(vals.values()),aspect='auto',interpolation='nearest',cmap='viridis')
        ax.set_yticks(range(len(vals)),labels)
        ax.set_xticks(range(len(xs)),[str(x) for x in xs])
        ax.figure.colorbar(im,ax=ax,shrink=.8,label=r['axes']['y'])
    elif kind=='box':
        groups=list(dict.fromkeys(xs))
        samples=[[v[i] for i,x in enumerate(xs) if x==g] for g in groups for v in vals.values()]
        ticks=[str(g)+'\n'+s for g in groups for s in labels]
        artists=ax.boxplot(samples,patch_artist=True,medianprops={'color':'#132B40','linewidth':1.5},whis=1.5)
        for i,box in enumerate(artists['boxes']):box.set_facecolor(colors[(i%len(vals))%len(colors)]+'70')
        ax.set_xticks(range(1,len(samples)+1),ticks)
        r['box_definition']='Matplotlib quartiles, median, 1.5 IQR whiskers, all fliers shown'
        r['box_source_rows']={str(g):[i+b['row_range'][0] for i,x in enumerate(xs) if x==g] for g in groups}
    else:
        bars=list(vals) if kind=='bar' else b.get('bar_columns',[]) if kind=='combo' else []
        positions=list(range(len(xs))) if kind=='bar' else xs
        spacing=min((z-a for a,z in zip(sorted(positions),sorted(positions)[1:])),default=1) if bars else 1
        width=.72*spacing/max(1,len(bars))
        for i,(c,v) in enumerate(vals.items()):
            color=colors[i%len(colors)]
            error=r['errors'].get(c)
            if c in bars:
                center=[x+width*(bars.index(c)-(len(bars)-1)/2) for x in positions]
                ax.bar(center,v,width=width,color=color,label=name(c),yerr=error,capsize=3)
            else:
                ax.errorbar(xs,v,yerr=error,color=color,label=name(c),marker=['o','s','^','D'][i%4],
                            linestyle='none' if kind=='scatter' else ['-','--',':','-.'][i%4],capsize=3,linewidth=1.6)
        if kind=='bar':ax.set_xticks(positions,[str(x) for x in xs])
        ax.legend(frameon=False,title=r['error_kind'] if r['errors'] else None)
    if kind!='heatmap':
        ax.set_ylabel(r['axes']['y'])
        ax.grid(axis='y',alpha=.18)
        ax.set_axisbelow(True)
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)
    ax.set_xlabel(r['axes']['x'])
    for axis,limits in b.get('axis_limits',{}).items():
        if axis not in ('x','y') or limits[0]>=limits[1]:raise ValueError('Expected increasing x/y limits')
        if axis=='x' and kind in ('line','scatter','combo') and any(x<limits[0] or x>limits[1] for x in xs):
            raise ValueError('Requested axis limits clip x values')
        if axis=='y' and any(v-err<limits[0] or v+err>limits[1] for col,vs in vals.items() for v,err in zip(vs,r['errors'].get(col,[0]*len(vs)))):
            raise ValueError('Requested axis limits clip plotted values')
        getattr(ax,'set_'+axis+'lim')(limits)
    r['axis_limits']={'x':list(ax.get_xlim()),'y':list(ax.get_ylim())}

def build(ir,binding_id,source_root,out_dir):
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import pyplot as plt,font_manager
    bindings=ir['data_bindings']
    selected=bindings if binding_id=='*' else [b for b in bindings if b['id']==binding_id]
    if not selected:raise ValueError('Unknown or empty binding selection')
    maps=[prepare(b,source_root) for b in selected]
    meta=ir['meta']
    text=meta['title']+' 0123456789.−ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    for b,m in zip(selected,maps):
        text+=''.join(m['axes'].values())+b.get('title','')+''.join(b.get('series_labels',{}).values())+''.join(m['columns'])+(b.get('error_kind') or '')+''.join(map(str,m['x_values']))
    font=glyph_font(text,meta['font_family'])
    if not font['coverage']:raise ValueError('No installed font covers chart labels')
    font_manager.fontManager.addfont(font['path'])
    canvas=meta['canvas']
    scale=1/25.4 if canvas['unit']=='mm' else 1/96
    size=(canvas['width']*scale,canvas['height']*scale)
    if size[0]*size[1]*canvas['dpi']**2>80000000:raise ValueError('Split image larger than 80 million pixels')
    out=Path(out_dir)
    out.mkdir(parents=True,exist_ok=True)
    stem='chart' if len(bindings)==1 else 'panels' if binding_id=='*' else 'chart_'+binding_id
    exports={k:str(out/(stem+'.'+k)) for k in ('svg','pdf','png')}
    cols=1 if len(selected)==1 or size[1]>size[0] else 2
    with plt.rc_context({'svg.fonttype':'none','pdf.fonttype':42,'font.family':font['family'],'axes.unicode_minus':False,'svg.hashsalt':'source-bound-chart-v3','font.size':10}):
        fig,axes=plt.subplots(math.ceil(len(selected)/cols),cols,figsize=size,squeeze=False,layout='constrained')
        try:
            for ax in list(axes.flat)[len(selected):]:ax.remove()
            for i,(b,m,ax) in enumerate(zip(selected,maps,axes.flat)):
                draw(ax,b,m,read_json(ROOT/'assets/palettes.json')['series'])
                title=b.get('title',b['id'] if len(selected)>1 else meta['title'])
                ax.set_title((chr(65+i)+'   ' if len(selected)>1 else '')+title,loc='left',pad=12)
            if len(selected)>1:fig.suptitle(meta['title'],fontsize=14)
            fig.savefig(exports['svg'],metadata={'Date':None,'Creator':'source-bound-chart-v3'})
            fig.savefig(exports['pdf'],metadata={'CreationDate':None,'ModDate':None,'Creator':'source-bound-chart-v3'})
            fig.savefig(exports['png'],dpi=canvas['dpi'])
        finally:plt.close(fig)
    report=maps[0] if len(maps)==1 else {'panels':maps}
    report.update(case_id=meta['case_id'],font=font,exports=exports,hashes={k:digest(v) for k,v in exports.items()})
    write_json(out/('data_mapping.json' if stem=='chart' else stem+'.mapping.json'),report)
    write_json(out/'diagram_ir.json',ir)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('ir')
    select=p.add_mutually_exclusive_group(required=True)
    select.add_argument('--binding')
    select.add_argument('--panels',action='store_true',help='Draw all bindings on a common figure')
    p.add_argument('--source-root',default='/input')
    p.add_argument('--out-dir',default='/app/output')
    args=p.parse_args()
    from ir_validator import validate
    ir=read_json(args.ir)
    validation=validate(ir,args.source_root)
    if not validation['valid']:
        write_json(Path(args.out_dir)/'chart_validation.json',validation)
        raise ValueError('IR validation failed before chart rendering')
    report=build(ir,'*' if args.panels else args.binding,args.source_root,args.out_dir)
    log('chart_built',binding=args.binding,source_rows=sum(m['selected_row_count'] for m in report.get('panels',[report])),exports=report['exports'])

if __name__=='__main__':
    cli(main)
