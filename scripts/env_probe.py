"""Discover capabilities without installing anything or assuming personal paths."""
from pathlib import Path
import argparse
import importlib.metadata
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
from common import ROOT, cli, glyph_font, log, write_json

LIBRARIES = {'matplotlib': 'matplotlib', 'cairosvg': 'CairoSVG', 'lxml': 'lxml', 'PIL': 'Pillow', 'numpy': 'numpy', 'pandas': 'pandas', 'svgwrite': 'svgwrite', 'reportlab': 'reportlab', 'graphviz': 'graphviz', 'pptx': 'python-pptx', 'openpyxl': 'openpyxl', 'jsonschema': 'jsonschema', 'fitz': 'PyMuPDF', 'weasyprint': 'weasyprint', 'fontTools': 'fonttools'}
COMMANDS = ['inkscape', 'rsvg-convert', 'cairosvg', 'pdftoppm', 'pdffonts', 'gs', 'dot', 'libreoffice', 'fc-list', 'fc-match']

def probe(resource_path=None):
    libs = {}
    for module, package in LIBRARIES.items():
        try:
            found = importlib.util.find_spec(module) is not None
            version = importlib.metadata.version(package) if found else None
        except (ImportError, ValueError, importlib.metadata.PackageNotFoundError):
            found, version = False, None
        libs[module] = {'available': found, 'version': version}
    commands = {name: shutil.which(name) for name in COMMANDS}
    candidates = [Path(resource_path)] if resource_path else [Path.cwd()/'environment/resources.yaml', Path('/app/environment/resources.yaml'), Path('/environment/resources.yaml'), Path('/input/environment/resources.yaml'), ROOT/'environment/resources.yaml']
    resources = [{'path': str(p.resolve()), 'content': p.read_text(encoding='utf-8')} for p in candidates if p.is_file()]
    fonts = {'fontconfig': None, 'recommended': None}
    if commands['fc-list']:
        p = subprocess.run([commands['fc-list'], ':', 'family', 'lang'], capture_output=True, text=True, timeout=20, encoding='utf-8', errors='replace')
        fonts['fontconfig'] = p.stdout.splitlines()
    fonts['recommended'] = glyph_font('实验装置技术路线 ABC xyz 0123456789 °μ−')
    backends = []
    for name in ('inkscape', 'rsvg-convert'):
        if commands[name]:
            backends.append(name)
    if libs['cairosvg']['available']:
        backends.append('cairosvg')
    if libs['weasyprint']['available']:
        backends.append('weasyprint')
    if libs['matplotlib']['available']:
        backends.append('matplotlib-strict-subset')
    return {'python': sys.version, 'executable': sys.executable, 'platform': platform.platform(), 'libraries': libs, 'commands': commands, 'resources': resources, 'resources_found': bool(resources), 'fonts': fonts, 'render_backends': backends, 'note': 'Discovery is not a successful render. Export tests each backend and records failures; no automatic install or network.'}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', default='/app/work/env_capabilities.json')
    p.add_argument('--resources')
    args = p.parse_args()
    data = probe(args.resources)
    write_json(args.out, data)
    log('environment_probed', out=args.out, backends=data['render_backends'], resources_found=data['resources_found'], font=data['fonts']['recommended'])

if __name__ == '__main__':
    cli(main)
