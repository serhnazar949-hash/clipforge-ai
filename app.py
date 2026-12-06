import os, re, json, shutil, subprocess, uuid
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, Form, UploadFile, File, BackgroundTasks
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

BASE = Path(__file__).parent
WORK = BASE / "work"
WORK.mkdir(exist_ok=True)
app = FastAPI(title="Twitch Clip Farm")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

JOBS = {}

def run(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[-2500:])
    return p.stdout

def probe_duration(path):
    out = run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)])
    return float(out.strip())

def get_transcript(path):
    # Optional local Whisper transcription. If unavailable, use audio-energy fallback.
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(os.getenv("WHISPER_MODEL","base"), device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(path), vad_filter=True)
        return [{"start": float(s.start), "end": float(s.end), "text": s.text.strip()} for s in segments]
    except Exception:
        return []

def choose_moments(path, transcript, duration):
    # Contextual heuristic from transcript; fallback to evenly spaced moments.
    hits = []
    terms = re.compile(r"\b(вау|ого|ахах|ха-ха|лол|жесть|невероятно|боже|what|wow|lol|no way|holy|insane|crazy|bruh|lets go|let's go|omg)\b", re.I)
    for seg in transcript:
        if terms.search(seg["text"]):
            start = max(0, seg["start"] - 12)
            end = min(duration, max(seg["end"] + 18, start + 22))
            if end - start >= 12:
                hits.append((start, end, seg["text"][:180], 85))
    # De-duplicate overlapping candidate windows
    chosen = []
    for h in sorted(hits, key=lambda x: x[3], reverse=True):
        if all(abs(h[0]-x[0]) > 18 for x in chosen):
            chosen.append(h)
    if not chosen:
        # Honest fallback: generate reviewable sample clips; not AI-ranked.
        step = max(35, duration / 6)
        t = min(10, max(0, duration - 20))
        while t < duration and len(chosen) < 6:
            e = min(duration, t + 30)
            if e - t >= 12:
                chosen.append((t, e, "Автоматично вибраний фрагмент — перевірте вручну", 50))
            t += step
    return sorted(chosen[:8], key=lambda x: x[0])

def render_clip(source, start, end, out, subtitles=None):
    # Portrait crop; centered crop is the robust default. H.264 MP4.
    duration = max(1, end-start)
    vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
    run(["ffmpeg","-y","-ss",str(start),"-i",str(source),"-t",str(duration),
         "-vf",vf,"-c:v","libx264","-preset","veryfast","-crf","21",
         "-c:a","aac","-b:a","160k","-movflags","+faststart",str(out)])

def process_job(job_id, source):
    try:
        JOBS[job_id]["status"] = "Аналіз відео"
        duration = probe_duration(source)
        transcript = get_transcript(source)
        moments = choose_moments(source, transcript, duration)
        outdir = WORK / job_id / "clips"
        outdir.mkdir(parents=True, exist_ok=True)
        results = []
        for i, (start, end, reason, score) in enumerate(moments, 1):
            JOBS[job_id]["status"] = f"Створення кліпу {i}/{len(moments)}"
            name = f"clip_{i:02d}.mp4"
            render_clip(source, start, end, outdir / name)
            results.append({"name":name,"start":round(start,1),"end":round(end,1),
                            "score":score,"reason":reason,"url":f"/files/{job_id}/{name}"})
            JOBS[job_id]["clips"] = results
        JOBS[job_id]["status"] = "Готово"
        JOBS[job_id]["transcript_available"] = bool(transcript)
    except Exception as e:
        JOBS[job_id]["status"] = "Помилка"
        JOBS[job_id]["error"] = str(e)
    finally:
        JOBS[job_id]["done"] = True

@app.get("/", response_class=HTMLResponse)
def home():
    return (BASE / "static" / "index.html").read_text(encoding="utf-8")

@app.post("/api/start")
async def start(background_tasks: BackgroundTasks, twitch_url: str = Form(""), video: Optional[UploadFile] = File(None)):
    job_id = uuid.uuid4().hex[:10]
    jobdir = WORK / job_id
    jobdir.mkdir(parents=True, exist_ok=True)
    source = jobdir / "source.mp4"
    if video and video.filename:
        with source.open("wb") as f:
            shutil.copyfileobj(video.file, f)
    elif twitch_url.strip():
        # yt-dlp can retrieve publicly accessible VODs; login/subscriber/region restrictions may prevent access.
        try:
            run(["yt-dlp","--no-playlist","-f","bv*+ba/b","--merge-output-format","mp4","-o",str(source),twitch_url.strip()])
        except Exception as e:
            return JSONResponse({"error":"Не вдалося отримати VOD. Перевір посилання та доступність запису. "+str(e)}, status_code=400)
        if not source.exists():
            candidates = list(jobdir.glob("source.*"))
            if candidates: source = candidates[0]
            else: return JSONResponse({"error":"Завантаження не створило відеофайл."}, status_code=400)
    else:
        return JSONResponse({"error":"Встав Twitch VOD URL або завантаж відеофайл."}, status_code=400)
    JOBS[job_id] = {"status":"У черзі","clips":[],"done":False}
    background_tasks.add_task(process_job, job_id, source)
    return {"job_id":job_id}

@app.get("/api/status/{job_id}")
def status(job_id: str):
    if job_id not in JOBS: return JSONResponse({"error":"Задачу не знайдено"}, status_code=404)
    return JOBS[job_id]

@app.get("/files/{job_id}/{filename}")
def get_file(job_id: str, filename: str):
    path = WORK / job_id / "clips" / filename
    if not path.exists(): return JSONResponse({"error":"Файл ще не готовий"}, status_code=404)
    return FileResponse(path, media_type="video/mp4", filename=filename)
