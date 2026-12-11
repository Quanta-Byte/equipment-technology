"""Build editable charts directly from source rows; never supply synthetic values."""
from pathlib import Path
import argparse
import csv
import json
import math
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

def build(ir,binding_id,source_root,out_dir):
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import pyplot as plt, font_manager
    binding=next((b for b in ir['data_bindings'] if b['id']==binding_id),None)
    if binding is None:
        raise ValueError('Specify --binding from data_bindings')
    provenance=check_source(binding['source_ref'],source_root)
    if not provenance['ok']:
        raise ValueError('Data source_ref not verified: '+str(provenance))
    path,allrows,rows=load_rows(binding,source_root)
    cols=[binding['x_column']]+binding['y_columns']
    if any(c not in binding['units'] for c in cols):
        raise ValueError('Declare units for each mapped column; use 1 for dimensionless')
    xs=[r[binding['x_column']] for r in rows]
    values={col:[numeric(r[col],col) for r in rows] for col in binding['y_columns']}
    aggregation=binding['aggregation']
    raw_x=list(xs)
    if aggregation!='none':
        order=list(dict.fromkeys(xs))
        values={c:[(statistics.mean if aggregation=='mean' else sum)([v for xx,v in zip(xs,yy) if xx==x]) for x in order] for c,yy in values.items()}
        xs=order
    # Quantitative lines/scatters require numeric x values. Bars retain categories.
    if binding['chart_type']!='bar':
        xs=[numeric(x,binding['x_column']) for x in xs]
    text=''.join([ir['meta']['title'],binding['x_label'],binding['y_label']]+cols+[str(v) for v in xs])+ '0123456789.−'
    font=glyph_font(text,ir['meta']['font_family'])
    if not font['coverage']:
        raise ValueError('No installed font covers the actual chart labels')
    font_manager.fontManager.addfont(font['path'])
    plt.rcParams.update({'svg.fonttype':'none','pdf.fonttype':42,'font.family':font['family'],'axes.unicode_minus':False,'svg.hashsalt':'source-bound-chart-v1','font.size':10})
    canvas=ir['meta']['canvas']
    factor=1/25.4 if canvas['unit']=='mm' else 1/96
    size=(canvas['width']*factor,canvas['height']*factor)
    if size[0]*size[1]*canvas['dpi']**2>80000000:
        raise ValueError('Requested PNG exceeds 80 million pixels; split panels')
    fig,ax=plt.subplots(figsize=size,layout='constrained')
    colors=read_json(ROOT/'assets/palettes.json')['series']
    for i,(column,ys) in enumerate(values.items()):
        color=colors[i%len(colors)]
        if binding['chart_type']=='bar':
            positions=list(range(len(xs)))
            width=.8/len(values)
            ax.bar([x-.4+width*(i+.5) for x in positions],ys,width=width,color=color,label=column)
            ax.set_xticks(positions,[str(x) for x in xs])
        elif binding['chart_type']=='scatter':
            ax.scatter(xs,ys,color=color,label=column,marker=['o','s','^','D'][i%4])
        else:
            ax.plot(xs,ys,color=color,label=column,marker=['o','s','^','D'][i%4],linestyle=['-','--',':','-.'][i%4],linewidth=1.5)
    ax.set_xlabel(binding['x_label'])
    ax.set_ylabel(binding['y_label'])
    ax.set_title(ir['meta']['title'],loc='left',pad=14)
    ax.spines[['top','right']].set_visible(False)
    ax.grid(axis='y',alpha=.2)
    ax.legend(frameon=False)
    out=Path(out_dir)
    out.mkdir(parents=True,exist_ok=True)
    stem=out/'chart'
    fig.savefig(stem.with_suffix('.svg'),metadata={'Date':None,'Creator':'source-bound-chart-v1'})
    fig.savefig(stem.with_suffix('.pdf'),metadata={'CreationDate':None,'ModDate':None,'Creator':'source-bound-chart-v1'})
    fig.savefig(stem.with_suffix('.png'),dpi=canvas['dpi'])
    # Keep the SVG output untouched by generic compiler logic; Matplotlib's own
    # axes/series/text groups are the editable source hierarchy for charts.
    plt.close(fig)
    report={'case_id':ir['meta']['case_id'],'binding_id':binding_id,'source_file':str(path),'source_sha256':digest(path),'source_ref':binding['source_ref'],'provenance':provenance,'original_row_count':len(allrows),'selected_data_row_range':binding['row_range'],'selected_row_count':len(rows),'columns':cols,'units':binding['units'],'aggregation':aggregation,'x_values':xs,'series':values,'raw_selected_rows':rows,'raw_x_values':raw_x,'summary':{col:{'n':len(ys),'min':min(ys),'max':max(ys),'mean':statistics.mean(ys)} for col,ys in values.items()},'font':font,'exports':{ext:str(stem.with_suffix('.'+ext)) for ext in ('svg','pdf','png')},'limitation':'Statistics are descriptive. No inferred error bars, significance, missing values, normalization or units.'}
    write_json(out/'data_mapping.json',report)
    write_json(out/'diagram_ir.json',ir)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('ir')
    p.add_argument('--binding',required=True)
    p.add_argument('--source-root',default='/input')
    p.add_argument('--out-dir',default='/app/output')
    args=p.parse_args()
    from ir_validator import validate
    ir=read_json(args.ir)
    validation=validate(ir,args.source_root)
    if not validation['valid']:
        write_json(Path(args.out_dir)/'chart_validation.json',validation)
        raise ValueError('IR validation failed before chart rendering')
    report=build(ir,args.binding,args.source_root,args.out_dir)
    log('chart_built',binding=args.binding,source_rows=report['selected_row_count'],exports=report['exports'])

if __name__=='__main__':
    cli(main)
