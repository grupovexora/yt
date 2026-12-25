import server as s, subprocess as sp, tempfile, json
from pathlib import Path
def info(p):
    return json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(p)]))['streams'][0]
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    src=d/'check.mp4'
    sp.run(['ffmpeg','-v','error','-f','lavfi','-i','color=size=1920x1080:rate=60:duration=0.4','-f','lavfi','-i','anullsrc','-shortest','-threads','2','-c:v','libx264','-c:a','aac',str(src)],check=True)
    for q in s.rates:
        p=d/f'{q}.mp3'
        s.convert(src,p,'mp3',q)
        assert int(info(p)['bit_rate'])==q*1000
        print(q,'kbps OK',flush=True)
    for q in s.heights:
        if q>1080:
            src=d/f'in{q}.mp4'
            sp.run(['ffmpeg','-v','error','-f','lavfi','-i',f'color=size={q*16//9}x{q}:rate=60','-frames:v','2','-threads','1','-c:v','libx264','-preset','ultrafast',str(src)],check=True)
        p=d/f'{q}.mp4'
        s.convert(src,p,'mp4',q)
        row=info(p)
        print(row['height'],row['avg_frame_rate'],flush=True)
        assert row['height']==q and row['avg_frame_rate']=='60/1'
