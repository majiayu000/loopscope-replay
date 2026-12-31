#!/usr/bin/env python3
"""Assemble the self-contained preview site with only the two reviewed examples."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
SKILL = Path('plugins/loopscope/skills/loopscope')
SCRIPTS = ROOT / SKILL / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import build as player

SAMPLES = ('csv-replay-en', 'csv-replay')
OUTPUTS = ('replay.html', 'replay-zh.html')
RUNTIME = ('SKILL.md', 'assets/player.html', 'scripts/build.py', 'scripts/check.py',
           'scripts/sessions.py', 'scripts/extract.py', 'scripts/privacy.py', 'scripts/prompts.py',
           'scripts/edit_evidence.py', 'scripts/report_output.py', 'scripts/session_events.py', 'scripts/render_page.py')


def read(relative_path):
    path = ROOT / relative_path
    if not path.is_file() or path.resolve() != path:
        raise ValueError(f"Expected a regular project file at {relative_path}")
    return path.read_bytes()


def checked_sample(folder, output, scratch):
    # A synthetic flag alone provides no assurance about a replacement file.
    hashes = json.loads(read('site/samples.json'))
    data = {}
    for key in ('run', 'article'):
        path = f'examples/{folder}/{key}.json'
        raw = read(path)
        if hashlib.sha256(raw).hexdigest() != hashes[path]:
            raise ValueError(f"Unreviewed demo input at {path}")
        data[key] = json.loads(raw)
        (scratch / (key+'.json')).write_bytes(raw)
    if data['run'].get('synthetic') is not True:
        raise ValueError("Use a reviewed synthetic demo")
    inputs = [scratch / name for name in ('run.json', 'article.json')]
    subprocess.run([sys.executable, SCRIPTS/'check.py', *inputs], check=True)
    subprocess.run([sys.executable, SCRIPTS/'build.py', *inputs, '-o', scratch/output], check=True)
    return data['run'], data['article']


def highlights(run, article):
    steps = []
    for s in run['steps']:
        note = article.get('steps', {}).get(str(s['step']), {})
        kind, command, detail = 'reply', '', '\n'.join(s['messages'])
        for call in s['calls']:
            if call['commands']:
                cmd = call['commands'][0]
                command = cmd['cmd']
                detail = cmd.get('output', 'Output not recorded.')
                if detail is None:
                    detail = 'Output hidden.'
                code = cmd['exit_code']
                if code is None:
                    kind = 'unknown'
                elif code != 0:
                    kind = 'failed' if player.runs_tests(command) else 'command_failed'
                else:
                    kind = 'passed' if player.runs_tests(command) else 'read'
            if call['edits']:
                patch = call['edits'][0]
                kind, command, detail = 'edit', patch['path'], patch['diff']
        steps.append(dict(number=s['step'], time=s['t'], title=note.get('title') or f"Step {s['step']}", note=note.get('body', ''),
                          kind=kind, command=command, detail=detail, input=s['input'],
                          output=s['output'], cached=s['cached']))
    positions = {s['number']: i for i, s in enumerate(steps)}
    moments = [positions[p['step']] for p in player.test_recap(run)['points']]
    return dict(steps=steps, highlights=moments)


def contour():
    lines = []
    for i in range(36):
        lines.append(f'<path d="M0 {480+4*i} C380 {760-4*i} 575 {295+5*i} 860 {444+3*i} '
                     f'S1190 {550-7*i} 1480 {65+6*i}"/>')
    return ''.join(lines)


def build():
    dest = ROOT / 'dist' / 'site'
    names = {'index.html', 'LoopScope.zip', *OUTPUTS}
    if dest.is_symlink() or dest.parent.is_symlink():
        raise ValueError("Refusing to write through a symlink")
    if dest.exists() and any(f.is_symlink() or not f.is_file() or f.name not in names for f in dest.iterdir()):
        raise ValueError("Use a clean dist/site directory")
    with tempfile.TemporaryDirectory() as work:
        temp = Path(work)
        packages = {p:read(p) for p in ('LICENSE','install.py')}
        packages['README.md'] = read('site/QUICKSTART.md')
        for item in RUNTIME:
            packages[str(SKILL/item)] = read(SKILL/item)
        for folder, output in zip(SAMPLES, OUTPUTS):
            run, article = checked_sample(folder, output, temp)
            if folder == SAMPLES[0]:
                sample = highlights(run, article)
            for name in ('run.json','article.json','index.html'):
                packages[f'examples/{folder}/{name}'] = (temp/(output if name=='index.html' else name)).read_bytes()
        with zipfile.ZipFile(temp/'LoopScope.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
            for name, raw in sorted(packages.items()):
                info = zipfile.ZipInfo('LoopScope/'+name)
                info.external_attr = 0o100644 << 16
                z.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED)
        page = read('site/page.html').decode()
        for tag, body in [('/* STYLE */',read('site/screen.css').decode()), ('<!-- WAVE -->',contour()),
                          ('/* SCRIPT */',read('site/preview.js').decode()), ('__SAMPLE__',player.script_json(sample))]:
            if page.count(tag) != 1:
                raise ValueError(f"Unexpected template marker count for {tag}")
            page = page.replace(tag,body)
        (temp/'index.html').write_text(page, encoding='utf-8')
        dest.mkdir(exist_ok=True,parents=True)
        for name in sorted(names):
            (dest/name).write_bytes((temp/name).read_bytes())
    print(dest/'index.html')


if __name__ == '__main__':
    build()
