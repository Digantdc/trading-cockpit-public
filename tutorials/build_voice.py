#!/usr/bin/env python3
"""build_voice.py — record a story's narration (the `voice` lines) into one track the player uses as its clock.

    python3 tutorials/build_voice.py markets [--engine kokoro|say] [--voice am_fenrir] [--speed 1.0] [--pad 0.6]
    python3 tutorials/build_voice.py --sample "text" --voice am_fenrir --out /path/sample.m4a   (one clip, to audition a voice)

Reads tutorials/stories/<id>.js through node (the real object, no regex), flattens chapters → steps in the
engine's order, speaks every `voice` line — with Kokoro (neural, free, offline; tutorials/render/models/) or
macOS `say` as the fallback — measures each clip, and lays
them on one timeline: a voiced step lasts clip + pad; an unvoiced step lasts its `dur` (or the engine's
autoDur formula). Output: web/tutor_audio/<id>.m4a (AAC mono) and web/tutor_audio/<id>.json with one cue
per step ({i, t0, dur, len, voice}). The engine's compile() takes these durations when the json exists, so
story time == audio time. ffmpeg comes from tutorials/render/node_modules/ffmpeg-static (no system install).
"""
import json, os, re, subprocess, sys, tempfile
MODELS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'render', 'models')
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'web', 'tutor_audio')

def ffmpeg_bin():
    r = subprocess.run(['node', '-e', "console.log(require('ffmpeg-static'))"], cwd=os.path.join(HERE, 'render'), capture_output=True, text=True)
    p = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ''
    if not p or not os.path.exists(p):
        sys.exit('ffmpeg-static not found: run `npm i ffmpeg-static` in tutorials/render')
    return p

def load_story(sid):
    js = ("global.Tutor={register:s=>console.log(JSON.stringify(s)),scene(){},onPlay(){},onFrame(){}};"
          "require(process.argv[1]);")
    r = subprocess.run(['node', '-e', js, os.path.join(HERE, 'stories', sid + '.js')], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        sys.exit('could not load story: ' + r.stderr)
    return json.loads(r.stdout.strip().splitlines()[-1])

def words(s): return len(str(s or '').split())
def type_of(s):
    for k in ('end', 'try', 'quiz', 'system', 'intro', 'meet', 'race', 'slice', 'tags', 'bags', 'pump', 'podium', 'stage', 'versus', 'bars', 'fact', 'steps', 'spot', 'route', 'title'):
        if s.get(k) is not None: return k
    return 'say'
def auto_dur(s, t):      # mirrors tutor.js autoDur for unvoiced steps
    n = words(s.get('voice')) if s.get('voice') else words(s.get('say')) + words(s.get('title')) + words(s.get('sub'))
    d = n / 2.85 + 1.25 if n else 3
    if t == 'spot': d += 1.4 if s.get('click') else 0.6
    if t in ('versus', 'bars'): d = max(d, 6.5)
    if t == 'fact': d = max(d, 5)
    if t == 'steps': d = max(d, 7)
    if t == 'title': d = max(d, 3.6)
    if t == 'route': d = 1.8
    if t == 'try': d = 6
    if t == 'quiz': d = 7
    if t == 'end': d = 12
    if t in ('system', 'intro', 'meet', 'race', 'slice', 'tags', 'bags', 'pump', 'podium', 'stage'): d = max(d, 6.5)
    return round(min(max(d, 2.4), 13), 1)

_KOKORO = None
def kokoro():
    global _KOKORO
    if _KOKORO is None:
        from kokoro_onnx import Kokoro
        _KOKORO = Kokoro(os.path.join(MODELS, 'kokoro-v1.0.onnx'), os.path.join(MODELS, 'voices-v1.0.bin'))
    return _KOKORO

def speak(engine, voice, text, out_wav, speed=1.0, rate=182):
    """Write one clip; returns its length in seconds. Kokoro → 24 kHz wav; say → aiff."""
    if engine == 'kokoro':
        import soundfile as sf, numpy as np
        samples, sr = kokoro().create(text, voice=voice, speed=speed, lang='en-us')
        samples = np.asarray(samples, dtype='float32')
        # trim leading/trailing near-silence so the pad is the only gap between lines
        thr = 0.012; idx = np.where(np.abs(samples) > thr)[0]
        if len(idx): samples = samples[max(0, idx[0] - int(0.05 * sr)): min(len(samples), idx[-1] + int(0.12 * sr))]
        sf.write(out_wav, samples, sr)
        return len(samples) / sr
    subprocess.run(['say', '-v', voice, '-r', str(rate), '-o', out_wav, '--data-format=BEF32@22050', text], check=True)
    return clip_len(out_wav)

def clip_len(path):
    r = subprocess.run(['afinfo', path], capture_output=True, text=True)
    m = re.search(r'estimated duration:\s*([\d.]+)', r.stdout)
    return float(m.group(1)) if m else 0.0

def main():
    args = sys.argv[1:]
    if not args: sys.exit(__doc__)
    sid = args[0]
    def opt(name, default):
        return args[args.index(name) + 1] if name in args else default
    engine = opt('--engine', 'kokoro' if os.path.exists(os.path.join(MODELS, 'kokoro-v1.0.onnx')) else 'say')
    voice = opt('--voice', 'am_fenrir' if engine == 'kokoro' else 'Daniel')
    rate, pad, speed = int(opt('--rate', '182')), float(opt('--pad', '0.6')), float(opt('--speed', '1.0'))
    if sid == '--sample':
        text, out = opt('--sample', ''), opt('--out', os.path.join(HERE, 'render', 'work', 'sample.m4a'))
        tmp = out + '.wav'; ln = speak(engine, voice, text, tmp, speed, rate)
        subprocess.run([ffmpeg_bin(), '-y', '-loglevel', 'error', '-i', tmp, '-af', 'loudnorm=I=-16:TP=-1.5:LRA=11', '-c:a', 'aac', '-b:a', '96k', out], check=True); os.remove(tmp)
        print(f'{voice}: {ln:.1f}s → {out}'); return 0
    story = load_story(sid)
    steps = [st for ch in story.get('chapters', []) for st in ch.get('steps', [])]
    work = os.path.join(HERE, 'render', 'work', 'voice', sid); os.makedirs(work, exist_ok=True); os.makedirs(OUT, exist_ok=True)
    cues, inputs, t = [], [], 0.0
    for i, st in enumerate(steps):
        ty = type_of(st)
        if st.get('voice'):
            aiff = os.path.join(work, f'cap_{i:02d}.' + ('wav' if engine == 'kokoro' else 'aiff'))
            ln = speak(engine, voice, st['voice'], aiff, speed, rate)
            dur = round(ln + pad, 2)
            inputs.append((aiff, t)); cues.append({'i': i, 't0': round(t, 2), 'dur': dur, 'len': round(ln, 2), 'voice': True, 'type': ty})
        else:
            dur = float(st['dur']) if st.get('dur') is not None else auto_dur(st, ty)
            cues.append({'i': i, 't0': round(t, 2), 'dur': dur, 'len': 0, 'voice': False, 'type': ty})
        t += dur
    total = round(t, 2)
    ff = ffmpeg_bin()
    cmd = [ff, '-y', '-loglevel', 'error']
    for path, _ in inputs: cmd += ['-i', path]
    n = len(inputs)
    chains = ''.join(f'[{k}]adelay={int(t0 * 1000)}|{int(t0 * 1000)}[a{k}];' for k, (_, t0) in enumerate(inputs))
    mix = ''.join(f'[a{k}]' for k in range(n)) + (f'amix=inputs={n}:duration=longest:normalize=0,' if n > 1 else '')
    fc = chains + mix + f'apad=whole_dur={total},loudnorm=I=-16:TP=-1.5:LRA=11[out]'
    m4a = os.path.join(OUT, sid + '.m4a')
    cmd += ['-filter_complex', fc, '-map', '[out]', '-t', str(total), '-c:a', 'aac', '-b:a', '80k', '-ac', '1', '-ar', '44100', '-movflags', '+faststart', m4a]
    subprocess.run(cmd, check=True)
    meta = {'id': sid, 'engine': engine, 'voice': voice, 'rate': rate, 'speed': speed, 'pad': pad, 'total': total, 'steps': cues}
    with open(os.path.join(OUT, sid + '.json'), 'w') as fh: json.dump(meta, fh, separators=(',', ':'))
    spoken = sum(c['len'] for c in cues)
    print(f'{sid} [{engine}/{voice}]: {len(inputs)} voiced of {len(steps)} steps, speech {spoken:.1f}s, total {total:.1f}s → {m4a} ({os.path.getsize(m4a)/1024:.0f} KB)')
    return 0

if __name__ == '__main__':
    sys.exit(main())
