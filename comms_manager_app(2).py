#!/usr/bin/env python3
"""
COMMS MANAGER
Install as a Mac app (one time):   python3 comms_manager_app.py --install
Or just try it without installing: python3 comms_manager_app.py
Needs only Python 3. Data lives in ~/Library/Application Support/Comms Manager
"""
import json, os, shutil, signal, subprocess, sys, threading, time, urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATA = os.environ.get("COMMS_DATA_DIR") or os.path.expanduser(
    "~/Library/Application Support/Comms Manager")
STATE = os.path.join(DATA, "state.json")
PORTS = range(47615, 47625)
CTL = {"ping": time.monotonic(), "quit_at": None}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body=b"{}", ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def host_ok(self):
        return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self.host_ok():
            return self.send(403)
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self.send(200, HTML.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/hello":
            self.send(200, b'{"app":"comms-manager"}')
        elif path == "/api/state":
            try:
                with open(STATE, "rb") as f:
                    self.send(200, f.read())
            except OSError:
                self.send(200, b"{}")
        else:
            self.send(404)

    def do_POST(self):
        if not self.host_ok():
            return self.send(403)
        n = int(self.headers.get("Content-Length") or 0)
        if n > 20_000_000:
            return self.send(413)
        raw = self.rfile.read(n)
        path = self.path.split("?")[0]
        if path == "/api/closing":          # window closed (sent by browser)
            CTL["quit_at"] = time.monotonic() + 5
            return self.send(200)
        if self.headers.get("X-CM") != "1":
            return self.send(403)
        try:
            if path == "/api/ping":
                CTL["ping"], CTL["quit_at"] = time.monotonic(), None
            elif path == "/api/state":
                json.loads(raw)
                tmp = STATE + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(raw)
                os.replace(tmp, STATE)
            elif path == "/api/log":
                e = json.loads(raw)
                day = datetime.fromtimestamp(e["t"] / 1000)
                line = "%s | %-8s | %s\n" % (day.strftime("%Y-%m-%d %H:%M:%S"),
                       str(e["unit"])[:8], str(e["text"]).replace("\n", " / "))
                with open(os.path.join(DATA, "logs", "comms_log_%s.txt" %
                          day.strftime("%Y-%m-%d")), "a") as f:
                    f.write(line)
            elif path == "/api/quit":
                CTL["quit_at"] = time.monotonic()
            else:
                return self.send(404)
            self.send(200)
        except Exception:
            self.send(400)


def already_running(port):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/hello" % port, timeout=0.6) as r:
            return b"comms-manager" in r.read()
    except Exception:
        return False


def open_window(url):
    for exe in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"):
        if os.path.exists(exe):   # app-style window with no tabs or address bar
            subprocess.Popen([exe, "--app=" + url, "--window-size=1380,860"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
    subprocess.Popen(["open", url])


def run():
    os.makedirs(os.path.join(DATA, "logs"), exist_ok=True)
    httpd = None
    for port in PORTS:
        if already_running(port):
            return open_window("http://127.0.0.1:%d/" % port)
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if not httpd:
        return print("No free port found.")

    def watchdog():
        while True:
            time.sleep(1)
            now = time.monotonic()
            if (CTL["quit_at"] and now > CTL["quit_at"]) or now - CTL["ping"] > 240:
                httpd.shutdown()
                return
    threading.Thread(target=watchdog, daemon=True).start()
    stop = lambda *a: threading.Thread(target=httpd.shutdown).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    open_window("http://127.0.0.1:%d/" % port)
    httpd.serve_forever()
    httpd.server_close()


def install():
    os.makedirs(DATA, exist_ok=True)
    dest = os.path.join(DATA, "comms_manager_app.py")
    if os.path.abspath(__file__) != dest:
        shutil.copy2(__file__, dest)
    app = os.path.expanduser("~/Applications/Comms Manager.app")
    shutil.rmtree(app, ignore_errors=True)
    os.makedirs(app + "/Contents/MacOS")
    with open(app + "/Contents/Info.plist", "w") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict>'
                '<key>CFBundleName</key><string>Comms Manager</string>'
                '<key>CFBundleDisplayName</key><string>Comms Manager</string>'
                '<key>CFBundleIdentifier</key><string>local.commsmanager.app</string>'
                '<key>CFBundleExecutable</key><string>CommsManager</string>'
                '<key>CFBundlePackageType</key><string>APPL</string>'
                '<key>CFBundleVersion</key><string>1.0</string>'
                '<key>NSHighResolutionCapable</key><true/></dict></plist>')
    exe = app + "/Contents/MacOS/CommsManager"
    with open(exe, "w") as f:
        f.write('#!/bin/bash\nPY="%s"\n[ -x "$PY" ] || PY="$(command -v python3)"\n'
                'exec "$PY" "$HOME/Library/Application Support/Comms Manager/'
                'comms_manager_app.py" --run\n' % sys.executable)
    os.chmod(exe, 0o755)
    print("Installed: " + app)
    print("Drag 'Comms Manager' from the Finder window to your Dock.")
    subprocess.run(["open", "-R", app])



HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Comms Manager</title>
<style>
:root{--bg:#0a0e14;--p:#111822;--p2:#161f2b;--ln:#212c3a;--tx:#e8eef6;--mu:#8798ad;--fa:#5b6b80;
--mono:ui-monospace,"SF Mono",Menlo,monospace}
*{box-sizing:border-box}body{margin:0;height:100vh;display:flex;flex-direction:column;background:var(--bg);color:var(--tx);
font:13px -apple-system,"SF Pro Text",system-ui,sans-serif;-webkit-font-smoothing:antialiased;overflow:hidden}
.s-avail{--c:#34d17f;--t:rgba(52,209,127,.14)}.s-busy{--c:#f0b429;--t:rgba(240,180,41,.14)}
.s-move{--c:#4c9aff;--t:rgba(76,154,255,.14)}.s-inc{--c:#ff5d5d;--t:rgba(255,93,93,.15)}
.s-brk{--c:#b48cff;--t:rgba(180,140,255,.14)}
header{display:flex;align-items:center;gap:14px;padding:0 20px;height:54px;border-bottom:1px solid var(--ln);background:var(--p)}
.logo{width:28px;height:28px;border-radius:8px;background:linear-gradient(135deg,#1d6fe0,#34d17f);display:grid;place-items:center;font-weight:800}
h1{font-size:15px;margin:0;letter-spacing:.02em}#op{color:var(--mu);cursor:pointer;font-size:12px}
.sp{flex:1}#clock{font:600 20px var(--mono);letter-spacing:.04em}#date{color:var(--mu);font-size:11px;text-align:right}
button{font:inherit;color:inherit;cursor:pointer}
.btn{background:var(--p2);border:1px solid var(--ln);border-radius:8px;padding:7px 13px}.btn:hover{border-color:#3a4a5f}
.btn.primary{background:#1d6fe0;border-color:#1d6fe0;font-weight:600}
.strip{display:flex;align-items:center;gap:10px;padding:12px 20px;flex-wrap:wrap}
.chip{display:flex;align-items:center;gap:8px;background:var(--p);border:1px solid var(--ln);border-radius:20px;padding:6px 13px}
.chip i{width:8px;height:8px;border-radius:50%;background:var(--c)}.chip b{font:600 13px var(--mono);color:var(--c)}
.chip.on{border-color:var(--c);background:var(--t)}#rsum{color:var(--mu);margin-left:auto;margin-right:6px}
#alert{margin:0 20px 10px;padding:9px 14px;border-radius:9px;background:rgba(240,180,41,.12);border:1px solid rgba(240,180,41,.4);color:#f0b429;font-weight:600}
main{flex:1;min-height:0;display:flex;gap:16px;padding:0 20px 14px}
#cards{flex:1;overflow:auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:14px;align-content:start;padding:2px}
.card{position:relative;background:linear-gradient(180deg,var(--p2),var(--p));border:1px solid var(--ln);border-radius:14px;padding:15px 16px;display:flex;flex-direction:column;gap:11px;cursor:pointer;overflow:hidden}
.card:before{content:"";position:absolute;left:0;right:0;top:0;height:3px;background:var(--c)}
.card.sel{border-color:var(--c);box-shadow:0 0 0 1px var(--c),0 10px 30px -14px var(--c)}
.card.dim{opacity:.32}.card.s-inc{animation:pl 2.6s ease-in-out infinite}
@keyframes pl{50%{box-shadow:0 0 0 1px var(--c),0 0 26px -6px var(--c)}}
@media(prefers-reduced-motion:reduce){.card.s-inc{animation:none}}
.top{display:flex;align-items:center;justify-content:space-between}.cs{font:700 20px var(--mono);letter-spacing:.05em}
.pill{background:var(--t);color:var(--c);border:1px solid var(--c);border-radius:20px;padding:3px 11px;font-size:11px;font-weight:700;letter-spacing:.06em}
.seg{display:flex;flex-wrap:wrap;gap:6px}.seg button{background:transparent;border:1px solid var(--ln);border-radius:7px;padding:4px 9px;font-size:11.5px;color:var(--mu)}
.seg button:hover{color:var(--c);border-color:var(--c)}.seg button.on{background:var(--t);color:var(--c);border-color:var(--c);font-weight:700}
label{font-size:10.5px;text-transform:uppercase;letter-spacing:.08em;color:var(--fa)}
input,textarea,select{width:100%;background:#0b1118;border:1px solid var(--ln);border-radius:8px;color:var(--tx);padding:8px 10px;font:inherit;outline:none}
input:focus,textarea:focus,select:focus{border-color:#1d6fe0}textarea{min-height:72px;resize:vertical}
.two{display:grid;grid-template-columns:1fr 155px;gap:10px}.cr{font:700 10px -apple-system,sans-serif;letter-spacing:.07em;border-radius:5px;padding:2px 7px;border:1px solid;vertical-align:middle}
.cr.bronze{color:#e8a56b;background:rgba(205,127,50,.16);border-color:rgba(205,127,50,.55)}.cr.silver{color:#d9e1ec;background:rgba(200,210,225,.14);border-color:rgba(200,210,225,.5)}
.rad{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.lc{color:var(--mu);font-size:11.5px}
.badge{border-radius:6px;padding:3px 9px;font-size:11px;font-weight:700;letter-spacing:.04em;border:1px solid}
.ok{color:#34d17f;background:rgba(52,209,127,.12);border-color:rgba(52,209,127,.4)}
.pend,.due{color:#f0b429;background:rgba(240,180,41,.12);border-color:rgba(240,180,41,.4)}
.bad{color:#ff5d5d;background:rgba(255,93,93,.13);border-color:rgba(255,93,93,.45)}
.none,.na{color:var(--mu);background:transparent;border-color:var(--ln)}
.mini{background:transparent;border:1px solid var(--ln);border-radius:6px;padding:3px 8px;font-size:11.5px;color:var(--mu)}
.mini.g:hover{color:#34d17f;border-color:#34d17f}.mini.r:hover{color:#ff5d5d;border-color:#ff5d5d}.mini:hover{color:var(--tx);border-color:#3a4a5f}
.inc{border:1px dashed var(--ln);border-radius:9px;padding:9px 11px;display:flex;align-items:center;justify-content:space-between;gap:8px;color:var(--fa)}
.inc.has{display:block;border:1px solid rgba(255,93,93,.5);background:rgba(255,93,93,.08);color:var(--tx)}
.inc p{margin:4px 0 8px;color:var(--mu)}.inc .f{display:flex;gap:8px;align-items:center}.inc .f span{flex:1;font:11px var(--mono);color:#ff8d8d}
.foot{display:flex;justify-content:space-between;align-items:center;color:var(--mu);font:12px var(--mono)}
aside{width:370px;display:flex;flex-direction:column;background:var(--p);border:1px solid var(--ln);border-radius:14px;overflow:hidden}
aside h2{margin:0;font-size:12px;letter-spacing:.09em;text-transform:uppercase;padding:13px 15px;border-bottom:1px solid var(--ln);display:flex;justify-content:space-between;align-items:center}
aside h2 select{width:auto;padding:3px 6px;font-size:11.5px}
#log{flex:1;overflow:auto}.ev{display:grid;grid-template-columns:62px 58px 1fr;gap:8px;padding:8px 15px;border-bottom:1px solid #18212c;font-size:12.5px}
.ev time{font:11.5px var(--mono);color:var(--fa);padding-top:1px}.ev b{font:600 11px var(--mono);color:var(--mu)}
.ev.radio_bad,.ev.incident{color:#ff8d8d}.ev.radio_ok,.ev.incident_close{color:#6fe3a4}.ev.note{color:#8cc3ff}.ev.system{color:var(--fa)}
#qn{margin:10px 12px 12px;width:auto}
footer{display:flex;gap:18px;padding:8px 20px;border-top:1px solid var(--ln);color:var(--fa);font-size:11.5px;background:var(--p)}
kbd{background:var(--p2);border:1px solid var(--ln);border-radius:4px;padding:0 5px;font:11px var(--mono);color:var(--mu)}
.ov{position:fixed;inset:0;background:rgba(3,6,10,.66);display:grid;place-items:center;z-index:9}
.mod{width:440px;max-width:92vw;background:var(--p);border:1px solid #2c394a;border-radius:14px;box-shadow:0 30px 80px #000a}
.mod h3{margin:0;padding:16px 18px 4px;font-size:15px}.mb{padding:10px 18px;display:flex;flex-direction:column;gap:8px}
.mf{display:flex;justify-content:flex-end;gap:8px;padding:12px 18px 16px}.err{color:#ff8d8d;font-size:12px;min-height:14px}
#toast{position:fixed;left:50%;bottom:44px;transform:translateX(-50%);background:#1b2636;border:1px solid #33445a;padding:8px 16px;border-radius:20px;opacity:0;transition:.2s;pointer-events:none}
#toast.show{opacity:1}
</style></head><body>
<header><div class="logo">C</div><div><h1>COMMS MANAGER</h1><div id="op"></div></div><div class="sp"></div>
<div><div id="clock"></div><div id="date"></div></div><button class="btn" id="set">Settings</button></header>
<section class="strip"><div id="chips" style="display:contents"></div><div id="rsum"></div><button class="btn primary" id="call">Call radio check</button></section>
<div id="alert" hidden></div>
<main><div id="cards"></div><aside><h2>Event log <select id="lf"></select></h2><div id="log"></div>
<input id="qn" placeholder="Add a note to the log, press Enter"></aside></main>
<footer><span><kbd>1</kbd>-<kbd>5</kbd> select</span><span><kbd>A</kbd> avail <kbd>B</kbd> busy <kbd>M</kbd> moving <kbd>I</kbd> incident <kbd>K</kbd> break</span>
<span><kbd>L</kbd> location <kbd>C</kbd> responded <kbd>X</kbd> no response <kbd>R</kbd> check all <kbd>N</kbd> note <kbd>D</kbd> close incident</span><span class="sp" style="flex:1"></span><span id="sv">Saved</span></footer>
<div id="toast"></div>
<script>
const IDS=['ER01','ER02','ER03','ER04','ER05'];
const ROLES=[['NONE','No command role'],['BRONZE','Bronze command'],['SILVER','Silver command']];
const ST=[['AVAILABLE','Available','s-avail'],['BUSY','Busy','s-busy'],['MOVING','Moving','s-move'],['AT INCIDENT','Incident','s-inc'],['ON BREAK','Break','s-brk']];
const SC=Object.fromEntries(ST.map(s=>[s[0],s[2]])),HK={a:0,b:1,m:2,i:3,k:4};
const $=s=>document.querySelector(s),p2=n=>String(n).padStart(2,'0');
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const clk=t=>{const d=new Date(t);return p2(d.getHours())+':'+p2(d.getMinutes())+':'+p2(d.getSeconds())};
const dur=ms=>{const s=Math.max(0,Math.floor(ms/1000));return p2(Math.floor(s/3600))+':'+p2(Math.floor(s%3600/60))+':'+p2(s%60)};
const ago=ms=>{const m=Math.floor(ms/6e4);return m<1?'just now':m<60?m+'m ago':Math.floor(m/60)+'h '+m%60+'m ago'};
let S,sel='ER01',flt=null,lf='ALL',modal=null,st=null;
const U=id=>S.units.find(u=>u.id===id);
async function api(p,m,d){const o={method:m||'GET',headers:{'X-CM':'1'}};if(d!==undefined){o.body=JSON.stringify(d);o.headers['Content-Type']='application/json'}
 const r=await fetch(p,o);if(!r.ok)throw 0;return r.json()}
function save(){clearTimeout(st);st=setTimeout(()=>api('/api/state','POST',S).then(()=>$('#sv').textContent='Saved',()=>$('#sv').textContent='NOT SAVED - reopen the app'),150)}
function ev(unit,text,kind){const e={t:Date.now(),unit,text,kind};S.events.push(e);if(S.events.length>5000)S.events.shift();api('/api/log','POST',e).catch(()=>{});save()}
let tt;function toast(m){const t=$('#toast');t.textContent=m;t.classList.add('show');clearTimeout(tt);tt=setTimeout(()=>t.classList.remove('show'),2200)}
function rinfo(u){
 if(u.check==='PENDING')return['Pending','pend'];if(u.check==='NORESP')return['No response','bad'];
 if(u.check==='OK')return Date.now()-u.checkTime>S.interval*6e4?['Overdue','due']:['Responded','ok'];return['Not checked','none']}
function card(u){const[rt,rk]=rinfo(u),c=SC[u.status],i=u.incident;
 return `<article class="card ${c}${u.id===sel?' sel':''}${flt&&flt!==u.status?' dim':''}" data-id="${u.id}">
<div class="top"><span class="cs">${u.id}${u.role&&u.role!=='NONE'?` <span class="cr ${u.role.toLowerCase()}">${u.role}</span>`:''}</span><span class="pill">${u.status}</span></div>
<div class="seg">${ST.map(s=>`<button class="${s[2]}${u.status===s[0]?' on':''}" data-a="st" data-s="${s[0]}">${s[1]}</button>`).join('')}</div>
<div class="two"><div><label>Location</label><input class="loc" value="${esc(u.location)}" placeholder="Type location"></div>
<div><label>Command role</label><select class="role">${ROLES.map(r=>`<option value="${r[0]}"${(u.role||'NONE')===r[0]?' selected':''}>${r[1]}</option>`).join('')}</select></div></div>
<div class="rad"><span class="rb badge ${rk}">${rt}</span><span class="lc"></span><span style="flex:1"></span>
<button class="mini g" data-a="ok">&#10003; Responded</button><button class="mini r" data-a="bad">&#10005; No resp.</button></div>
${i?`<div class="inc has"><b>${esc(i.ref||'Incident')}</b><p>${esc(i.desc)}</p><div class="f"><span class="id"></span>
<button class="mini" data-a="ie">Edit</button><button class="mini r" data-a="ic">Close</button></div></div>`
:`<div class="inc"><span>No open incident</span><button class="mini" data-a="in">+ Log incident</button></div>`}
<div class="foot"><span class="d"></span><button class="mini" data-a="note">+ Note</button></div></article>`}
function render(){const n={};ST.forEach(s=>n[s[0]]=0);S.units.forEach(u=>n[u.status]++);
 $('#chips').innerHTML=ST.map(s=>`<button class="chip ${s[2]}${flt===s[0]?' on':''}" data-f="${s[0]}"><i></i>${s[1]} <b>${n[s[0]]}</b></button>`).join('');
 $('#cards').innerHTML=S.units.map(card).join('');$('#op').textContent=S.op||'Untitled operation - click to name';
 $('#lf').innerHTML=['ALL','SYSTEM',...IDS].map(x=>`<option${x===lf?' selected':''}>${x}</option>`).join('');log();tick();save()}
function log(){const td=new Date().toDateString();$('#log').innerHTML=S.events.filter(e=>lf==='ALL'||e.unit===lf).slice(-300).reverse()
 .map(e=>`<div class="ev ${e.kind}"><time>${new Date(e.t).toDateString()===td?clk(e.t):new Date(e.t).toLocaleDateString([],{day:'2-digit',month:'short'})}</time><b>${esc(e.unit)}</b><span>${esc(e.text)}</span></div>`).join('')}
function tick(){const n=Date.now(),d=new Date();$('#clock').textContent=clk(n);
 $('#date').textContent=d.toLocaleDateString([],{weekday:'long',day:'numeric',month:'long',year:'numeric'});
 let ok=0,pe=0,bd=0,du=0,att=[];
 S.units.forEach(u=>{const c=document.querySelector(`.card[data-id="${u.id}"]`);
  if(c){c.querySelector('.d').textContent=dur(n-u.since)+' in status';const r=c.querySelector('.rb');
   if(r){const[t,k]=rinfo(u);r.textContent=t;r.className='rb badge '+k;c.querySelector('.lc').textContent=u.checkTime?clk(u.checkTime)+' \u00b7 '+ago(n-u.checkTime):''}
   const i=c.querySelector('.id');if(i)i.textContent='open '+dur(n-u.incident.t)}
  const k=rinfo(u)[1];
  if(k==='ok')ok++;else if(k==='pend')pe++;else if(k==='bad'){bd++;att.push(u.id+' no response')}else{du++;if(k==='due')att.push(u.id+' overdue')}});
 const cm=r=>S.units.filter(u=>u.role===r).map(u=>u.id).join(', ')||'none';
 $('#rsum').textContent=`Radio: ${ok} responded \u00b7 ${pe} pending \u00b7 ${bd} no response \u00b7 ${du} overdue/unchecked   |   Silver: ${cm('SILVER')} \u00b7 Bronze: ${cm('BRONZE')}`;
 const a=$('#alert');a.hidden=!att.length;a.textContent='ATTENTION  '+att.join('   \u00b7   ')}
function setStatus(id,s){const u=U(id);if(u.status===s)return toast(id+' is already '+s);
 if(s==='AT INCIDENT')return incident(id);const o=u.status;u.status=s;u.since=Date.now();ev(id,`Status ${o} \u2192 ${s}`,'status');toast(id+' \u2192 '+s);render()}
function setLoc(id,v){const u=U(id);v=v.trim();if(v===u.location)return;ev(id,`Location: ${u.location||'--'} \u2192 ${v||'--'}`,'status');u.location=v;render()}
function setRole(id,v){const u=U(id),o=u.role||'NONE';if(v===o)return;const rk=['NONE','BRONZE','SILVER'],nm=Object.fromEntries(ROLES);
 ev(id,v==='NONE'?'Stood down from '+nm[o]:(rk.indexOf(v)>rk.indexOf(o)?'Promoted to ':'Demoted to ')+nm[v],'status');u.role=v;toast(id+': '+nm[v]);render()}
function radio(id,ok){const u=U(id);u.check=ok?'OK':'NORESP';u.checkTime=Date.now();
 ev(id,ok?'Radio check - responded':'Radio check - NO RESPONSE',ok?'radio_ok':'radio_bad');render()}
function callAll(){S.units.forEach(u=>{u.check='PENDING'});ev('SYSTEM','Radio check called - all units pending','system');toast('Radio check called');render()}
function close(){if(modal){modal.remove();modal=null}}
function dlg(title,body,acts){close();const o=document.createElement('div');o.className='ov';
 o.innerHTML=`<div class="mod"><h3>${esc(title)}</h3><div class="mb">${body}<div class="err"></div></div><div class="mf"></div></div>`;
 acts.forEach(a=>{const b=document.createElement('button');b.className='btn '+(a.p?'primary':'');b.textContent=a.l;
  b.onclick=()=>{const r=a.f?a.f(o):0;if(r)o.querySelector('.err').textContent=r;else close()};if(a.p)o._p=b;o.querySelector('.mf').appendChild(b)});
 o.onmousedown=e=>{if(e.target===o)close()};document.body.appendChild(o);modal=o;const f=o.querySelector('input,textarea,select');if(f)f.focus()}
function incident(id){const u=U(id),i=u.incident||{};
 dlg((u.incident?'Edit incident - ':'Log incident - ')+id,
 `<label>Reference</label><input id="f1" value="${esc(i.ref)}" placeholder="e.g. A12 / RTC Main St">
 <label>Description</label><textarea id="f2">${esc(i.desc)}</textarea><label>Location</label><input id="f3" value="${esc(u.location)}">`,
 [{l:'Cancel'},{p:1,l:u.incident?'Save':'Log incident',f:o=>{const r=o.querySelector('#f1').value.trim(),d=o.querySelector('#f2').value.trim(),l=o.querySelector('#f3').value.trim();
  if(!r&&!d)return 'Enter a reference or description.';const had=!!u.incident;u.incident={ref:r,desc:d,t:i.t||Date.now()};
  if(l!==u.location){ev(id,`Location: ${u.location||'--'} \u2192 ${l||'--'}`,'status');u.location=l}
  if(u.status!=='AT INCIDENT'){ev(id,`Status ${u.status} \u2192 AT INCIDENT`,'status');u.status='AT INCIDENT';u.since=Date.now()}
  ev(id,`INCIDENT ${had?'updated':'logged'}: ${[r,d].filter(Boolean).join(' - ')}`,'incident');render()}}])}
function closeInc(id){const u=U(id);if(!u.incident)return toast(id+' has no open incident');
 dlg('Close incident - '+id,`<label>Closing note (optional)</label><textarea id="f1"></textarea><label>Set unit to</label>
 <select id="f2"><option>AVAILABLE</option><option>MOVING</option><option>BUSY</option><option>ON BREAK</option></select>`,
 [{l:'Cancel'},{p:1,l:'Close incident',f:o=>{const n=o.querySelector('#f1').value.trim(),s=o.querySelector('#f2').value;
  ev(id,'Incident closed: '+(u.incident.ref||'')+(n?' - '+n:''),'incident_close');u.incident=null;
  ev(id,`Status ${u.status} \u2192 ${s}`,'status');u.status=s;u.since=Date.now();render()}}])}
function note(id,text){if(text!==undefined){ev(id,'NOTE: '+text,'note');return log()}
 dlg('Add note - '+id,'<textarea id="f1" placeholder="Note for the log"></textarea>',[{l:'Cancel'},{p:1,l:'Add to log',f:o=>{
  const v=o.querySelector('#f1').value.trim();if(!v)return 'Type a note first.';ev(id,'NOTE: '+v,'note');log()}}])}
function settings(){dlg('Settings',`<label>Operation name</label><input id="f1" value="${esc(S.op)}">
 <label>Radio check interval (minutes)</label><input id="f2" type="number" min="1" max="240" value="${S.interval}">
 <button class="btn" id="qt" style="color:#ff8d8d">Quit Comms Manager</button>`,
 [{l:'Cancel'},{p:1,l:'Save',f:o=>{S.op=o.querySelector('#f1').value.trim();S.interval=Math.max(1,+o.querySelector('#f2').value||15);render()}}]);
 $('#qt').onclick=()=>api('/api/quit','POST',{}).finally(()=>{document.body.innerHTML='<p style="padding:40px">Comms Manager closed. You can close this window.</p>';window.close()})}
function select(id){sel=id;document.querySelectorAll('.card').forEach(c=>c.classList.toggle('sel',c.dataset.id===id))}
$('#cards').addEventListener('click',e=>{const c=e.target.closest('.card');if(!c)return;const id=c.dataset.id;select(id);
 const b=e.target.closest('[data-a]');if(!b)return;const a=b.dataset.a;
 if(a==='st')setStatus(id,b.dataset.s);else if(a==='ok')radio(id,1);else if(a==='bad')radio(id,0);
 else if(a==='in'||a==='ie')incident(id);else if(a==='ic')closeInc(id);else if(a==='note')note(id)});
$('#cards').addEventListener('change',e=>{const id=e.target.closest('.card').dataset.id;if(e.target.classList.contains('loc'))setLoc(id,e.target.value);else if(e.target.classList.contains('role'))setRole(id,e.target.value)});
$('#cards').addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.classList.contains('loc'))e.target.blur()});
$('#chips').addEventListener('click',e=>{const b=e.target.closest('[data-f]');if(b){flt=flt===b.dataset.f?null:b.dataset.f;render()}});
$('#lf').onchange=e=>{lf=e.target.value;log()};$('#call').onclick=callAll;$('#set').onclick=settings;$('#op').onclick=settings;
$('#qn').addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.value.trim()){note(sel,e.target.value.trim());e.target.value=''}});
document.addEventListener('keydown',e=>{
 if(modal){if(e.key==='Escape')close();else if(e.key==='Enter'&&(e.target.tagName!=='TEXTAREA'||e.metaKey||e.ctrlKey)&&modal._p){e.preventDefault();modal._p.click()}return}
 if(/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)){if(e.key==='Escape')e.target.blur();return}
 if(e.metaKey||e.ctrlKey||e.altKey)return;const k=e.key.toLowerCase();let h=true;
 if(/^[1-5]$/.test(k))select(IDS[+k-1]);else if(k==='arrowdown'||k==='arrowright')select(IDS[(IDS.indexOf(sel)+1)%5]);
 else if(k==='arrowup'||k==='arrowleft')select(IDS[(IDS.indexOf(sel)+4)%5]);
 else if(k in HK)setStatus(sel,ST[HK[k]][0]);else if(k==='c')radio(sel,1);else if(k==='x')radio(sel,0);
 else if(k==='r')callAll();else if(k==='n')note(sel);else if(k==='d')closeInc(sel);
 else if(k==='l'){const i=document.querySelector(`.card[data-id="${sel}"] .loc`);i.focus();i.select()}else h=false;
 if(h)e.preventDefault()});
window.addEventListener('pagehide',()=>navigator.sendBeacon('/api/closing'));
(async()=>{let d={};try{d=await api('/api/state')}catch(e){}
 const now=Date.now(),old=d&&d.units?d.units:[];
 S={op:d.op||'',interval:d.interval||15,events:d.events||[],units:IDS.map(id=>Object.assign(
  {id,status:'AVAILABLE',since:now,location:'',incident:null,check:'NONE',checkTime:null,role:'NONE'},old.find(u=>u.id===id)||{}))};
 ev('SYSTEM','Session started','system');render();
 setInterval(tick,1000);setInterval(()=>api('/api/ping','POST',{}).catch(()=>$('#sv').textContent='DISCONNECTED - reopen the app'),5000);api('/api/ping','POST',{}).catch(()=>{})})();
</script></body></html>
"""

if __name__ == "__main__":
    if "--install" in sys.argv:
        install()
    else:
        run()
