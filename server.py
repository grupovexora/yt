from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from pathlib import Path
import json, os, re, subprocess, sys, threading, tempfile, uuid

root=Path(__file__).resolve().parent
lock=threading.Lock()
ident=r'[\w-]{11}'
def parse(q):
    u=urlsplit(q if '://' in q else 'https://'+q)
    if u.hostname=='youtu.be':
        v=u.path.strip('/')
    elif u.hostname in ('youtube.com','www.youtube.com','m.youtube.com','music.youtube.com'):
        v=parse_qs(u.query).get('v',[''])[0] if u.path=='/watch' else u.path.split('/')[2] if u.path.startswith(('/shorts/','/embed/','/live/')) else ''
    elif '://' in q or q.startswith(('youtu.be/','youtube.com/','www.youtube.com/')):
        raise ValueError('Pega un enlace de video de YouTube.')
    else:
        return None
    if not re.fullmatch(ident,v,re.ASCII): raise ValueError('El enlace necesita un ID de video válido.')
    return v
def yt(*args,timeout=50):
    p=subprocess.run([sys.executable,'-m','yt_dlp','--ignore-config','--compat-options','no-certifi','--no-playlist','--no-progress','--socket-timeout','12','--retries','1','--extractor-retries','1',*args],capture_output=True,timeout=timeout,encoding='utf8',errors='replace')
    if p.returncode and not p.stdout.strip():
        print(p.stderr[-500:],flush=True)
        raise ValueError('YouTube no respondió o restringió el acceso. Revisa la conexión y actualiza yt-dlp.')
    return p.stdout
def search(q):
    v=parse(q)
    if v: return [dict(id=v,title='Video · '+v,channel='YouTube')]
    out=yt('--flat-playlist','--dump-json','--','ytsearch12:'+q)
    rows=[]
    for line in out.splitlines():
        x=json.loads(line)
        if re.fullmatch(ident,x.get('id') or '',re.ASCII) and x.get('live_status')!='is_live':
            rows.append(dict(id=x['id'],title=x.get('title') or x['id'],channel=x.get('channel') or x.get('uploader') or 'YouTube',seconds=x.get('duration')))
    return rows
import hmac, shutil
port=int(os.getenv('PORT','8765'))
import secrets, time
from http.cookies import SimpleCookie, CookieError
secret=os.getenv('PLAY_KEY') or secrets.token_urlsafe(32)
auto=os.getenv('PLAY_AUTO')=='1'

def sign(value):
    return hmac.digest(secret.encode(),value.encode(),'sha256').hex()

def ticket():
    value=str(int(time.time())+3600)+'.'+secrets.token_hex(16)
    return value+'.'+sign(value)

def valid(raw):
    try:
        jar=SimpleCookie(raw)
        expiry,nonce,sig=jar['play_session'].value.split('.')
        return int(expiry)>time.time() and hmac.compare_digest(sig,sign(expiry+'.'+nonce))
    except (CookieError,KeyError,ValueError,TypeError):
        return False
local_hosts={'localhost:8765','127.0.0.1:8765'}
heights=[144,240,360,480,720,1080,1440,2160,4320]
rates=[64,96,128,192,256,320]
formats=['-protocol_whitelist','file','-format_whitelist','mov,matroska,webm,avi,mp3,wav,flac,ogg,aac']
def probe(path):
    raw=subprocess.check_output(['ffprobe','-v','error',*formats,'-show_entries','stream=codec_type,width,height,avg_frame_rate:format=duration','-of','json',str(path)],timeout=25)
    info=json.loads(raw)
    v=next((s for s in info['streams'] if s['codec_type']=='video'),{})
    return min(v.get('height',0),v.get('width',0)),any(s['codec_type']=='audio' for s in info['streams'])
def convert(src,target,kind,q,start=0,end=0):
    seek=['-ss',str(start/1000)] if start else []
    duration=['-t',str((end-start)/1000)] if end else []
    h,sound=probe(src)
    if kind=='mp3':
        if not sound: raise ValueError('Este video no tiene audio.')
        opts=['-vn','-c:a','libmp3lame','-b:a',str(q)+'k','-ar','44100']
    else:
        if not h: raise ValueError('Falta la pista de video.')
        size=min(h,q)//2*2
        scale=f"scale=if(gt(iw\\,ih)\\,-2\\,{size}):if(gt(iw\\,ih)\\,{size}\\,-2)"
        opts=['-map','0:v:0','-map','0:a:0?','-vf',scale,'-c:v','libx264','-pix_fmt','yuv420p','-preset','veryfast','-crf','21','-fpsmax','60','-c:a','aac','-movflags','+faststart']
    subprocess.run(['ffmpeg','-nostdin','-loglevel','error','-threads','2',*formats,*seek,'-i',str(src),*duration,*opts,'-threads','2',str(target)],check=True,timeout=1800)
    return min(h,q)//2*2 if kind=='mp4' else q

class Handler(BaseHTTPRequestHandler):
    def reply(self,obj,status=200,cookie=None):
        b=json.dumps(obj).encode()
        self.send_response(status)
        if cookie: self.send_header('Set-Cookie',cookie)
        self.send_header('Content-Type','application/json')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    def do_GET(self):
        if urlsplit(self.path).path!='/': return self.send_error(404)
        b=(root/'public/index.html').read_bytes()
        self.send_response(200)
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Content-Security-Policy',"default-src 'self'; media-src 'self' blob:; img-src 'self' https://i.ytimg.com; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Length',str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    def do_POST(self):
        if self.headers.get('X-Player')!='3': return self.reply('Acceso denegado.',403)
        local=self.headers.get('Host') in local_hosts and not os.getenv('VERCEL') and not os.getenv('PORT') and not self.headers.get('X-Forwarded-Host')
        if self.path=='/session':
            if not local and not auto:
                return self.reply('Protege el sitio y configura PLAY_AUTO=1 para activar sesiones automáticas.',503)
            if len(secret)<24: return self.reply('Elimina PLAY_KEY o configura una clave de al menos 24 caracteres.',503)
            cookie='play_session='+ticket()+'; HttpOnly; SameSite=Strict; Path=/; Max-Age=3600'
            if not local: cookie+='; Secure'
            return self.reply(True,cookie=cookie)
        if not valid(self.headers.get('Cookie','')):
            return self.reply('Sesión vencida. Reintenta la operación.',401)
        if not lock.acquire(False): return self.reply('Otra tarea en curso. Reintenta en unos segundos.',429)
        try:
            n=int(self.headers.get('Content-Length','0'))
            if self.path=='/health':
                import importlib.util
                return self.reply({'FFmpeg':bool(shutil.which('ffmpeg')),'FFprobe':bool(shutil.which('ffprobe')),'Deno':bool(shutil.which('deno')),'yt-dlp':bool(importlib.util.find_spec('yt_dlp'))})
            if self.path=='/search':
                if not 0<n<=4096: raise ValueError('Solicitud inválida.')
                q=json.loads(self.rfile.read(n))['q'].strip()
                if not 0<len(q)<=250: raise ValueError('Escribe hasta 250 caracteres.')
                return self.reply(search(q))
            if self.path!='/make': return self.reply('Ruta desconocida.',404)
            key=self.headers.get('X-Video','')
            kind=self.headers.get('X-Format','')
            q=int(self.headers.get('X-Quality','0'))
            if q not in {'mp3':rates,'mp4':heights}.get(kind,[]): raise ValueError('Formato o calidad inválidos.')
            start=int(self.headers.get('X-Start','0'))
            end=int(self.headers.get('X-End','0'))
            if not 0<=start<86400000 or (end and not start<end<=86400000):
                raise ValueError('Revisa los tiempos de inicio y fin.')
            with tempfile.TemporaryDirectory() as tmp:
                d=Path(tmp)
                if key=='local':
                    if not 0<n<=400*1024**2: raise ValueError('Elige un archivo de hasta 400 MiB.')
                    src=d/'input'
                    with src.open('wb') as f:
                        while n:
                            chunk=self.rfile.read(min(65536,n))
                            if not chunk: raise ValueError('Archivo incompleto.')
                            f.write(chunk)
                            n-=len(chunk)
                else:
                    if not re.fullmatch(ident,key,re.ASCII): raise ValueError('Enlace inválido.')
                    fmt='bestaudio/best' if kind=='mp3' else f'bestvideo[height<={q}][fps<=60]+bestaudio/best[height<={q}]/worstvideo+bestaudio/worst'
                    yt('-f',fmt,'--max-filesize','400M','--match-filter','!is_live & duration <= 3600','--merge-output-format','mkv','-o',str(d/'source.%(ext)s'),'--','https://www.youtube.com/watch?v='+key,timeout=600)
                    src=next((p for p in d.glob('source.*') if p.suffix in ['.webm','.mkv','.mp4','.m4a']),None)
                    if not src: raise ValueError('Video restringido, demasiado grande o sin formato compatible.')
                dest=d/('out.'+kind)
                actual=convert(src,dest,kind,q,start,end)
                probe(dest)
                self.send_response(200)
                self.send_header('Content-Type','audio/mpeg' if kind=='mp3' else 'video/mp4')
                self.send_header('Cache-Control','private, no-store')
                self.send_header('Content-Length',str(dest.stat().st_size))
                self.send_header('X-Actual',str(actual))
                self.end_headers()
                with dest.open('rb') as f: shutil.copyfileobj(f,self.wfile)
        except (BrokenPipeError,ConnectionResetError): pass
        except ValueError as e: self.reply(str(e),400)
        except subprocess.TimeoutExpired: self.reply('Tiempo agotado. Prueba un clip más corto.',408)
        except Exception as e:
            print(type(e).__name__,flush=True)
            self.reply('No se pudo procesar el archivo. Revisa el formato, espacio y duración.',500)
        finally: lock.release()

if __name__=='__main__':
    print('YT Play en puerto',port,flush=True)
    ThreadingHTTPServer((os.getenv('BIND','127.0.0.1'),port),Handler).serve_forever()
