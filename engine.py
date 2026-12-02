"""Audio transcription and Standard MIDI file export."""
import json, subprocess, sys, zipfile
from pathlib import Path
import numpy as np
import pretty_midi as pm

TRACKS = {
    'vocals': ('Vocal melody', 85, 96, 64, 75, 1100),
    'bass': ('Bass', 38, 110, 64, 30, 400),
    'piano': ('Piano', 0, 88, 53, 27, 4186),
    'guitar': ('Guitar', 27, 84, 75, 65, 2000),
    'other': ('Other - synth / lead / pluck', 81, 94, 64, 45, 4186),
    'mix': ('Mixed audio - pitched notes', 0, 100, 64, 30, 4186),
    'drums': ('Drums - estimated', 0, 110, 64, 0, 0),
}
_MODEL = None

def command(args, timeout=1800):
    p = subprocess.run([str(a) for a in args], capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout or 'Process failed')[-1600:])
    return p.stdout

def decode(src, dest, limit):
    command(['ffmpeg','-nostdin','-v','error','-y','-i',src,'-map','0:a:0','-vn','-t',str(limit+1),'-ac','2','-ar','44100','-c:a','pcm_s16le',dest], 180)
    import soundfile as sf
    duration = sf.info(dest).duration
    if duration > limit + .02: raise ValueError(f'Audio vượt quá {limit} giây.')
    if duration < .2: raise ValueError('Audio quá ngắn.')
    return duration

def detect_bpm(path):
    import librosa
    y, sr = librosa.load(str(path), sr=22050, mono=True)
    if np.max(np.abs(y)) < 1e-5: return 120.0, False
    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    bpm = float(np.asarray(tempo).reshape(-1)[0])
    return (round(bpm, 2), True) if np.isfinite(bpm) and 30 <= bpm <= 300 else (120.0, False)

def pitched(path, key, threshold):
    global _MODEL
    from basic_pitch import ICASSP_2022_MODEL_PATH
    from basic_pitch.inference import Model, predict
    if _MODEL is None: _MODEL = Model(ICASSP_2022_MODEL_PATH)
    _, _, _, _, lo, hi = TRACKS[key]
    _, midi, _ = predict(str(path), model_or_model_path=_MODEL, onset_threshold=threshold,
                         frame_threshold=max(.15, threshold-.2), minimum_note_length=75 if key=='bass' else 95,
                         minimum_frequency=lo, maximum_frequency=hi)
    return [n for i in midi.instruments for n in i.notes]

def drum_notes(path):
    """Heuristic: spectral energy at percussive onsets, not a drum AI classifier."""
    import librosa
    y, sr = librosa.load(str(path), sr=22050, mono=True)
    if np.max(np.abs(y)) < 1e-5: return []
    hop=128
    onset = librosa.onset.onset_detect(y=y, sr=sr, hop_length=hop, units='samples', backtrack=True)
    out=[]
    for idx in onset:
        start=int(idx); chunk=y[start:min(len(y), start+int(.09*sr))]
        if len(chunk)<64: continue
        rms=float(np.sqrt(np.mean(chunk**2)))
        if rms < .002: continue
        spectrum=np.abs(np.fft.rfft(chunk*np.hanning(len(chunk)), n=4096))**2
        f=np.fft.rfftfreq(4096, 1/sr)
        energies=np.array([spectrum[(f>=30)&(f<160)].sum(), spectrum[(f>=160)&(f<3500)].sum(), spectrum[f>=3500].sum()])
        if energies.sum() <= 0: continue
        ratios=energies/energies.sum(); chosen=[int(np.argmax(ratios))]
        # only add a simultaneous hit when energy is clearly substantial
        chosen += [i for i,r in enumerate(ratios) if i not in chosen and r>.36]
        for i in chosen:
            velocity=int(np.clip(50+20*np.log10(1+100*rms)+25*ratios[i], 25, 120))
            t=start/sr
            out.append(pm.Note(velocity, [36,38,42][i], t,t+[.10,.085,.055][i]))
    return out

def build_track(key, notes, bpm, options):
    name, program, vol, pan, *_ = TRACKS[key]
    mix=options.get('mix',{}).get(key,{})
    vol=mix.get('volume',vol); pan=mix.get('pan',pan)
    ins=pm.Instrument(program, is_drum=(key=='drums'), name=name)
    ins.control_changes=[pm.ControlChange(7,vol,0),pm.ControlChange(10,pan,0)]
    grid=60/bpm*4/options['quantize'] if options['quantize'] else 0
    strength=options['strength']/100; scale=options['velocity']/100
    last={}
    for note in sorted(notes,key=lambda n:(n.start,n.pitch)):
        s=float(note.start); duration=float(note.end-note.start)
        if duration<.025: continue
        if grid: s += (round(s/grid)*grid-s)*strength
        s=max(0,s); e=s+max(.025,duration)
        velocity=int(np.clip(round(note.velocity*scale),1,127))
        p=int(note.pitch)
        if p in last and last[p].end>s:
            if s-last[p].start<.02:
                last[p].end=max(last[p].end,e); last[p].velocity=max(last[p].velocity,velocity); continue
            last[p].end=s
        n=pm.Note(velocity,p,s,e); ins.notes.append(n); last[p]=n
    return ins

def convert(src, root, options, update, max_seconds=420):
    root=Path(root); output=root/'output'; output.mkdir(exist_ok=True)
    wav=root/'input.wav'; update(8,'Đang đọc audio')
    duration=decode(src,wav,max_seconds)
    update(15,'Đang phân tích BPM')
    bpm, detected=(options['bpm'], False) if options['bpm'] else detect_bpm(wav)
    if options['mode']=='full':
        update(22,'AI Demucs đang tách 6 nhóm nhạc cụ')
        command([sys.executable,'-m','demucs','-n','htdemucs_6s','-d','cpu','--shifts','0','--segment','7','-j','1','-o',root/'stems',wav])
        stem=root/'stems'/'htdemucs_6s'/'input'
        keys=['vocals','bass','piano','guitar','other','drums']
    else:
        stem=root; keys=['mix']
    combined=pm.PrettyMIDI(initial_tempo=bpm,resolution=480); rows=[]
    for i,key in enumerate(keys):
        update(32+int(57*i/len(keys)),f'Đang tạo MIDI: {TRACKS[key][0]}')
        path=wav if key=='mix' else stem/f'{key}.wav'
        notes=drum_notes(path) if key=='drums' else pitched(path,key,options['threshold'])
        instrument=build_track(key,notes,bpm,options)
        if not instrument.notes: continue
        combined.instruments.append(instrument)
        single=pm.PrettyMIDI(initial_tempo=bpm,resolution=480); single.instruments.append(instrument)
        single.write(str(output/f'{key}.mid'))
        rows.append({'name':instrument.name,'file':f'{key}.mid','notes':len(instrument.notes), 'volume':instrument.control_changes[0].value,'pan':instrument.control_changes[1].value})
    if not rows: raise ValueError('Không nhận diện được nốt nào. Hãy thử giảm ngưỡng nhận diện hoặc dùng audio rõ hơn.')
    update(94,'Đang đóng gói MIDI')
    combined.write(str(output/'LUNARIS_Multitrack.mid'))
    result={'bpm':bpm,'bpm_source':'manual' if options['bpm'] else ('detected' if detected else 'fallback'), 'duration':round(duration,2),'tracks':rows,'mode':options['mode']}
    (output/'info.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    with zipfile.ZipFile(output/'LUNARIS_MIDI_Pack.zip','w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(output.iterdir()):
            if p.suffix in ('.mid','.json'): z.write(p,p.name)
    return result
