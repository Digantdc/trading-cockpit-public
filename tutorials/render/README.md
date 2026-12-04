# tutorials/render — tutorial → MP4 export (Phase 5)
Turns a story played by `web/tutor.js` into `tutorials/out/<id>.mp4` + `<id>.srt` for YouTube/sharing (never published
to Pages). Headless Chrome screenshots every frame over CDP, macOS `say` voices the captions, and the npm package
`ffmpeg-static` encodes (no system ffmpeg, no brew). Files: `render.py`, `stub.html` (a reference page), `package.json`.

## The export contract (page side)
`<base>?tour=<id>&export=1#<tab>` loads the story ready with the player chrome hidden and exposes `window.Tutor`:
- `exportReady()` → Promise: story loaded and routed.
- `exportInfo()` → `{id, title?, duration (s), fps_hint: 30, width: 1920, height: 1080, captions: [{t0, t1, text}]}`
- `exportSeek(t)` → Promise resolved once the frame for t seconds is painted. Same t → same pixels.

What makes that true (render.py probes it before every fresh render; `--check` prints it):
- Every pixel is a function of t: no Date.now/performance.now, timers or free-running rAF/canvas loops; seeded randomness.
- CSS: pause animations and set `animation.currentTime` from t (stub.html `syncCss`); no transitions in export mode.
  The default `--freeze-css` pins whatever is still running (loops phased by t, one-shots finished, transitions off):
  a safety net, not a substitute; a one-shot entrance becomes a snap.
- Random access: a fresh load jumping to t must show what sequential play shows (chunks, `--workers`, `--resume`).
- `exportInfo()` should change whenever the visuals would (story version, data as-of): its hash stops a resume from
  mixing two versions of a story into one video.
- Resolve `exportSeek` as soon as the state for t is applied: the screenshot forces a fresh frame. Stub, identical
  pixels: 2 rAFs 12.0 fps, 1 rAF 14.8, immediate 19.4. Await only real async work (e.g. `img.decode()`).

## Usage (from sp500-dashboard/)
    python3 tutorials/render/render.py stub --stub            # 12 s smoke test; serves stub.html on 127.0.0.1:8810 for the run
    python3 tutorials/render/render.py markets --check        # contract + determinism probe + capture timing; renders nothing
    python3 tutorials/render/render.py markets --narration-only   # voice timing: which captions overrun their slot
    python3 tutorials/render/render.py markets --detach       # the real render in the background, returns at once
`--detach` is the long-run form; the equivalent shell form (render.py also leaves the launcher's session if no TTY):
    mkdir -p tutorials/render/work/<id> && nohup python3 tutorials/render/render.py <id> --base http://127.0.0.1:8799/ > tutorials/render/work/<id>/render.log 2>&1 &
Options: `--fps 30 --size 1920x1080 --voice Samantha|auto|NAME --format jpeg|png --quality 92 --workers N --chunk 900
--scheme dark|light --skin ID --param K=V --keep-frames --no-voice --no-freeze-css --max-work-gb 2 --draft` (VideoToolbox,
~10x faster encode, review only). `--list-voices`: no Premium/Enhanced voice is installed; download one (System Settings
› Accessibility › Spoken Content) and `--voice auto` picks it. The day's skin is pinned (`?skin=`) for the whole render.

## Resume, progress, disk
- `work/<id>/progress.json` = `{id, next_frame, total, started, updated, phase, ...}`, rewritten every 30 frames.
  Frame n (f000001.jpg …) is t = (n−1)/fps; `next_frame` is the first frame not yet captured.
- Interrupted (kill, crash, reboot)? Same command plus `--resume`: settings, URL and skin come from progress.json,
  complete frames are kept, orphaned capture Chromes are stopped. If the story changed meanwhile it starts over.
- Frames are encoded in 900-frame chunks to `work/<id>/seg/` while capture continues, then deleted: work/ peaks near
  300 MB (budget `--max-work-gb 2`). After a verified mux frames and segments go (`--keep-frames` keeps them).
- One render per id at a time (lock file). Chrome runs headless on a throwaway profile, never the owner's browser.

## Output
`tutorials/out/<id>.mp4`: H.264 High, yuv420p BT.709 (zscale from Chrome's JPEG), CRF 18, preset slow, 30 fps,
AAC 48 kHz stereo, +faststart; `tutorials/out/<id>.srt`. Narration: one `say` clip per caption (`cap_N.aiff`, BEF32@22050:
AIFF cannot hold LEF32); a clip longer than its slot is sped up (≤240 wpm, then ≤1.25x tempo), placed at t0, two-pass
loudness-normalised to −16 LUFS; the fit is in `work/<id>/narration.json`.
Measured on this M3 (busy): stub 12 fps capture (360 frames: 30 s + 15 s encode); `markets` 10.7 fps (7.5 with
`--no-freeze-css`) ≈ 13 min for 4.8 min of video; `--workers 2` 19.6 fps; PNG frames 3.8 fps.
