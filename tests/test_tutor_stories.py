"""Cockpit Tutorials — the story bundle, its validation, and the hook-in tags (tutorials/SPEC.md)."""
import json, os, re, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'web')

def run(*args):
    return subprocess.run([sys.executable, os.path.join(ROOT, 'tutorials', 'build_stories.py'), *args], capture_output=True, text=True, cwd=ROOT)

def test_bundle_builds_and_is_current():
    r = run('--check')
    assert r.returncode == 0, r.stdout + r.stderr

def test_every_story_has_an_end_and_live_numbers_only():
    for name in os.listdir(os.path.join(ROOT, 'tutorials', 'stories')):
        if not name.endswith('.js'):
            continue
        src = open(os.path.join(ROOT, 'tutorials', 'stories', name)).read()
        assert 'end:' in src, f'{name}: every story ends with an end card'
        assert 'chapters:' in src and 'cast:' in src, name
        # a hard-coded percentage inside a caption is the thing the spec forbids (numbers come from placeholders)
        for cap in re.findall(r"say:\s*'((?:[^'\\]|\\.)*)'", src):
            bad = re.findall(r"(?<![{:\w])[+-]?\d+(?:\.\d+)?%", cap)
            assert not bad, f'{name}: caption carries a literal percentage {bad}: {cap[:60]}'

def test_index_html_hooks_in_after_guide_cards():
    html = open(os.path.join(WEB, 'index.html')).read()
    assert re.search(r'<link rel="stylesheet" href="tutor\.css\?v=\d+">', html)
    assert re.search(r'<script (?:defer )?src="tutor\.js\?v=\d+"></script>', html)
    assert re.search(r'<script (?:defer )?src="tutor_stories\.js\?v=\d+"></script>', html)
    assert html.index('guide_cards.js') < html.index('tutor.js?v='), 'tutor.js loads after guide_cards.js'
    assert html.index('tutor.js?v=') < html.index('tutor_stories.js?v='), 'stories register after the engine'

def test_engine_is_hook_in_only():
    js = open(os.path.join(WEB, 'tutor.js')).read()
    assert 'window.Tutor' in js and 'exportSeek' in js and 'exportInfo' in js and 'exportReady' in js
    app = open(os.path.join(WEB, 'app.js'), encoding='utf-8', errors='ignore')
    head = app.read(400000); app.close()
    assert 'tutor' not in head.lower()[:400000] or 'Tutor.' not in head, 'app.js must not reference the tutorials engine'

def test_cast_file_small_and_complete():
    p = os.path.join(WEB, 'data', 'tutor_cast.json')
    assert os.path.exists(p)
    assert os.path.getsize(p) < 200_000, 'tutor_cast.json stays small (the point of it)'
    d = json.load(open(p))
    assert d['rows'] and not d.get('absent'), d.get('absent')
    for pair in d['pairs']:
        for s in pair:
            assert s in d['rows'], s
