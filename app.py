import os, json, uuid, time, shutil, tempfile, threading, logging, importlib.util, hmac
from pathlib import Path
from fastapi import FastAPI, File, Form, UploadFile, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from engine import convert, TRACKS

BASE=Path(__file__).resolve().parent
ROOT=Path(tempfile.mkdtemp(prefix='lunaris-'))
MAX_SECONDS=int(os.getenv('MAX_SECONDS','420'))
MAX_BYTES=100*1024*1024
FULL=os.getenv('ENABLE_FULL','1')=='1' and importlib.util.find_spec('demucs') is not None
TOKEN=os.getenv('ACCESS_TOKEN','')
JOBS={}; LOCK=threading.Lock(); TTL=3600
app=FastAPI(title='Lunaris Audio MIDI')
app.mount('/static',StaticFiles(directory=BASE/'static'),name='static')

@app.middleware('http')
async def guard(request: Request, call_next):
    if request.url.path.startswith('/api/') and TOKEN:
        if not hmac.compare_digest(request.headers.get('x-access-token','').encode(),TOKEN.encode()):
            return JSONResponse({'detail':'Mã truy cập không đúng.'},401)
    return await call_next(request)

@app.get('/')
def index(): return FileResponse(BASE/'static'/'index.html')

@app.get('/api/config')
def config(): return {'full':FULL,'max_seconds':MAX_SECONDS,'max_mb':100}

def cleanup():
    for k,j in list(JOBS.items()):
        if j['state'] in ('done','error') and time.time()-j['updated']>TTL:
            shutil.rmtree(ROOT/k,ignore_errors=True); JOBS.pop(k,None)

def janitor():
    while True:
        time.sleep(60)
        with LOCK: cleanup()
threading.Thread(target=janitor,daemon=True).start()

def parse(raw):
    try:
        x=json.loads(raw)
        if not isinstance(x,dict): raise ValueError()
        mode=x.get('mode','full' if FULL else 'quick')
        if mode not in ('full','quick') or (mode=='full' and not FULL): raise ValueError('Chế độ AI Full chưa được cài đặt.')
        bpm=float(x.get('bpm') or 0); q=int(x.get('quantize',0)); strength=int(x.get('strength',70)); vel=int(x.get('velocity',100)); threshold=float(x.get('threshold',.5))
        if (bpm!=0 and not 30<=bpm<=300) or q not in (0,4,8,16,32) or not 0<=strength<=100 or not 1<=vel<=150 or not .25<=threshold<=.8: raise ValueError('Thông số không hợp lệ.')
        mix={}
        for key,v in x.get('mix',{}).items():
            if key not in TRACKS: continue
            vol=int(v.get('volume',TRACKS[key][2])); pan=int(v.get('pan',TRACKS[key][3]))
            if not 0<=vol<=127 or not 0<=pan<=127: raise ValueError('Volume/Pan phải nằm trong 0–127.')
            mix[key]={'volume':vol,'pan':pan}
        return dict(mode=mode,bpm=bpm,quantize=q,strength=strength,velocity=vel,threshold=threshold,mix=mix)
    except (ValueError,TypeError,AttributeError,OverflowError) as exc:
        raise HTTPException(400,str(exc) or 'Thông số không hợp lệ.')

def run(job,source,options):
    def update(progress,message):
        with LOCK: JOBS[job].update(progress=progress,message=message,updated=time.time())
    try:
        result=convert(source,ROOT/job,options,update,MAX_SECONDS)
        with LOCK: JOBS[job].update(state='done',progress=100,message='Hoàn thành',result=result,updated=time.time())
    except Exception as exc:
        logging.exception('Conversion failed')
        with LOCK: JOBS[job].update(state='error',message=str(exc)[:800] if isinstance(exc,ValueError) else 'Xử lý thất bại. Kiểm tra FFmpeg, model AI, RAM và log máy chủ.',updated=time.time())
    finally:
        for p in (source,ROOT/job/'input.wav'): p.unlink(missing_ok=True)
        shutil.rmtree(ROOT/job/'stems',ignore_errors=True)

@app.post('/api/jobs',status_code=202)
def create(audio: UploadFile=File(...), settings: str=Form('{}')):
    options=parse(settings)
    suffix=Path(audio.filename or '').suffix.lower()
    if suffix not in ('.mp3','.wav','.m4a','.aac','.flac','.ogg','.aiff','.aif','.opus'): raise HTTPException(400,'Định dạng audio không hỗ trợ.')
    job=uuid.uuid4().hex
    with LOCK:
        cleanup()
        if any(j['state']=='running' for j in JOBS.values()): raise HTTPException(409,'Máy chủ đang xử lý một audio khác. Thử lại sau.')
        JOBS[job]={'state':'running','progress':2,'message':'Đang nhận audio','updated':time.time()}
    folder=ROOT/job; source=folder/f'upload{suffix}'
    try:
        folder.mkdir(); size=0
        with source.open('wb') as dest:
            while chunk:=audio.file.read(1024*1024):
                size+=len(chunk)
                if size>MAX_BYTES: raise HTTPException(413,'Tệp vượt quá 100 MB.')
                dest.write(chunk)
        if not size: raise HTTPException(400,'Tệp rỗng.')
        threading.Thread(target=run,args=(job,source,options),daemon=True).start()
    except Exception:
        with LOCK: JOBS.pop(job,None)
        shutil.rmtree(folder,ignore_errors=True); raise
    return {'id':job}

@app.get('/api/jobs/{job}')
def status(job: str):
    with LOCK:
        cleanup()
        if job not in JOBS: raise HTTPException(404,'Tác vụ không tồn tại hoặc đã hết hạn.')
        return {k:v for k,v in JOBS[job].items() if k!='updated'}

@app.get('/api/jobs/{job}/download/{name}')
def download(job:str,name:str):
    with LOCK:
        cleanup()
        if job not in JOBS or JOBS[job]['state']!='done': raise HTTPException(404,'Chưa có kết quả.')
        allowed={'LUNARIS_Multitrack.mid','LUNARIS_MIDI_Pack.zip','info.json'}|{x['file'] for x in JOBS[job]['result']['tracks']}
        if name not in allowed: raise HTTPException(404)
        path=ROOT/job/'output'/name
        if not path.is_file(): raise HTTPException(404)
        return FileResponse(path,filename=name,media_type='application/zip' if name.endswith('.zip') else ('audio/midi' if name.endswith('.mid') else 'application/json'))
