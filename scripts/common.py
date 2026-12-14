"""Shared standard-library primitives. All bundled paths are relocatable."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parent.parent
SVG = 'http://www.w3.org/2000/svg'
ET.register_namespace('', SVG)
_TEXT_METRICS = None

def configure_text_metrics(text, preferred=None):
    global _TEXT_METRICS
    font = glyph_font(text, preferred)
    _TEXT_METRICS = None
    if font['coverage']:
        try:
            from matplotlib.font_manager import FontProperties
            from matplotlib.textpath import TextToPath
            _TEXT_METRICS = (TextToPath(), FontProperties(fname=font['path']))
        except ImportError:
            pass
    _measured_width.cache_clear()
    return font

@lru_cache(maxsize=4096)
def _measured_width(text, size):
    engine, prop = _TEXT_METRICS
    prop = prop.copy()
    prop.set_size(size)
    return engine.get_text_width_height_descent(text, prop, ismath=False)[0]

def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    tmp.replace(path)

def log(event, **data):
    print(json.dumps({'event': event, **data}, ensure_ascii=False, allow_nan=False))

def cli(main):
    try:
        code = main()
        raise SystemExit(code or 0)
    except Exception as exc:
        log('error', type=type(exc).__name__, message=str(exc))
        raise SystemExit(2)

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def resolve_file(value, base):
    p = Path(value)
    return p.resolve() if p.is_absolute() else (Path(base) / p).resolve()

def norm(s):
    return re.sub(r'\s+', '', str(s))

def source_text(path, location):
    suffix = path.suffix.lower()
    if suffix == '.pdf':
        import fitz
        with fitz.open(path) as doc:
            match = re.fullmatch(r'pages?:(\d+)(?:-(\d+))?', location)
            if not match:
                raise ValueError('PDF source location must be page:N or pages:N-M')
            start, end = int(match[1]), int(match[2] or match[1])
            if not 1 <= start <= end <= len(doc):
                raise ValueError('PDF page outside document')
            return '\n'.join(doc[i].get_text() for i in range(start - 1, end))
    if suffix in ('.xlsx', '.xlsm'):
        import openpyxl
        match = re.fullmatch(r'sheet:(.+)!([A-Z]+\d+(?::[A-Z]+\d+)?)', location)
        if not match:
            raise ValueError('Excel source location must be sheet:NAME!A1:C5')
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            cells = book[match[1]][match[2]]
            if not isinstance(cells, tuple):
                cells = ((cells,),)
            return '\n'.join('\t'.join(str(c.value) for c in row) for row in cells)
        finally:
            book.close()
    if suffix=='.svg' and location.startswith('svg:'):
        node_id=location[4:].lstrip('#')
        items=[el for el in safe_svg(path).iter() if el.get('id')==node_id]
        if len(items)!=1:raise ValueError('Expected one SVG element with ID '+node_id)
        return ET.tostring(items[0],encoding='unicode')
    text = path.read_text(encoding='utf-8-sig')
    match = re.fullmatch(r'lines?:(\d+)(?:-(\d+))?', location)
    if match:
        lines = text.splitlines()
        start, end = int(match[1]), int(match[2] or match[1])
        if not 1 <= start <= end <= len(lines):
            raise ValueError('Source line range outside file')
        return '\n'.join(lines[start - 1:end])
    if location.startswith('json:'):
        obj = json.loads(text)
        for part in location[5:].strip('/').split('/'):
            if part:
                part = part.replace('~1', '/').replace('~0', '~')
                obj = obj[int(part)] if isinstance(obj, list) else obj[part]
        return json.dumps(obj, ensure_ascii=False)
    if location == 'document':
        return text
    raise ValueError('Use lines:N-M, page:N, json:/pointer, sheet:NAME!A1:B2 or document')

def check_source(ref, base, cache=None):
    if not isinstance(ref, dict) or any(not ref.get(k) for k in ('file', 'location', 'quote')):
        return {'ok': False, 'reason': 'missing_source_ref'}
    try:
        path = resolve_file(ref['file'], base)
        key = (str(path), ref['location'])
        if cache is not None and key in cache:
            text = cache[key]
        else:
            text = source_text(path, ref['location'])
            if cache is not None:
                cache[key] = text
        return {'ok': norm(ref['quote']) in norm(text), 'file': str(path),
                'location': ref['location'], 'sha256': digest(path),
                'reason': None if norm(ref['quote']) in norm(text) else 'quote_not_found_at_location'}
    except Exception as exc:
        return {'ok': False, 'reason': str(exc)}

def safe_svg(path_or_text, text=False):
    raw = path_or_text.encode('utf-8') if text else Path(path_or_text).read_bytes()
    # Accept only the conventional inert W3C SVG 1.0/1.1 PUBLIC declaration.
    # Remove it from the parse copy; never fetch a DTD. Exact original bytes are
    # retained by the patch editor. Internal subsets/entities remain unsupported.
    parse_raw = re.sub(br'<!DOCTYPE\s+svg\s+PUBLIC\s+[\'\"]-//W3C//DTD SVG 1\.[01]//EN[\'\"]\s+[\'\"]https?://www\.w3\.org/(?:Graphics/SVG/1\.1/DTD/svg11|TR/2001/REC-SVG-20010904/DTD/svg10)\.dtd[\'\"]\s*>', b'', raw, flags=re.I)
    if re.search(br'<!DOCTYPE|<!ENTITY', parse_raw, re.I):
        raise ValueError('DTD/entity declarations are unsupported')
    root = ET.fromstring(parse_raw)
    if root.tag.split('}')[-1] != 'svg':
        raise ValueError('Expected SVG root')
    for el in root.iter():
        if el.tag.split('}')[-1] in ('script', 'foreignObject'):
            raise ValueError('Active SVG content is unsupported')
        if el.tag.split('}')[-1] == 'style' and re.search(r'@import|url\(\s*[\'\"]?(?:https?:|file:|//)', el.text or '', re.I):
            raise ValueError('External CSS resources are unsupported')
        for key, value in el.attrib.items():
            if key.lower().startswith('on'):
                raise ValueError('Event handlers are unsupported')
            if key.split('}')[-1] == 'href' and value and not value.startswith(('#', 'data:')):
                raise ValueError('External SVG references are unsupported')
            if re.search(r'url\(\s*[\'\"]?(?:https?:|file:|//)', value, re.I):
                raise ValueError('External CSS references are unsupported')
    return root

def text_width(text, size=14):
    if _TEXT_METRICS:
        return _measured_width(str(text), size)*1.02
    return sum(1.0 if unicodedata.east_asian_width(c) in 'WF' else 0.58 for c in str(text)) * size

def wrap_text(text, width, size=14):
    lines=[]
    for paragraph in str(text).splitlines():
        current=''
        for token in re.findall(r'[A-Za-z0-9_+./%°µ-]+|.',paragraph):
            if current and text_width(current+token,size)>width:
                lines.append(current.rstrip())
                current=''
            if not current and token.isspace():continue
            for char in token:
                if current and text_width(current+char,size)>width:
                    lines.append(current)
                    current=''
                current+=char
        if current.strip():lines.append(current.rstrip())
    return lines

def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

def intersects(a, b, pad=0):
    return a[0] < b[0]+b[2]+pad and a[0]+a[2]+pad > b[0] and a[1] < b[1]+b[3]+pad and a[1]+a[3]+pad > b[1]

def glyph_font(text, preferred=None):
    """Select a real font that covers EVERY requested non-whitespace codepoint."""
    chars = {ord(c) for c in text if not c.isspace()}
    families = ([preferred] if preferred else []) + ['Noto Sans CJK SC', 'Noto Sans SC', 'Microsoft YaHei', 'SimHei', 'WenQuanYi Zen Hei', 'DejaVu Sans', 'Arial']
    try:
        from matplotlib import font_manager, ft2font
        fonts = sorted(font_manager.fontManager.ttflist, key=lambda f: (families.index(f.name) if f.name in families else len(families), f.name, f.fname))
        for font in fonts:
            try:
                face = ft2font.FT2Font(font.fname)
                # Some Matplotlib/FreeType combinations expose invalid flags for
                # variable fonts. Test the actual property used by text rendering.
                face.style_flags
                if chars.issubset(face.get_charmap()):
                    return {'family': font.name, 'path': font.fname, 'coverage': True, 'engine': 'matplotlib.FreeType'}
            except Exception:
                pass
    except ImportError:
        pass
    if shutil.which('fc-list'):
        proc = subprocess.run(['fc-list', '-f', '%{family}\t%{file}\t%{charset}\n'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=20)
        records = []
        for line in proc.stdout.splitlines():
            parts = line.split('\t')
            if len(parts) != 3:
                continue
            name, path, charset = parts
            names = name.split(',')
            rank = min([families.index(n) for n in names if n in families] or [len(families)])
            records.append((rank, name, path, charset))
        for _, name, path, charset in sorted(records):
            ranges = []
            for token in charset.split():
                values = token.split('-')
                ranges.append((int(values[0], 16), int(values[-1], 16)))
            if all(any(a <= cp <= b for a,b in ranges) for cp in chars):
                return {'family': name.split(',')[0], 'path': path, 'coverage': True, 'engine': 'fontconfig.charset'}
    return {'family': None, 'path': None, 'coverage': False, 'missing': sorted(chars)}
