#!/usr/bin/env python3
"""Capture reproducible portal views and compare PR/base pixels in one browser environment."""
import argparse
import base64
import os
import socket
import time
from urllib.parse import urlsplit
from urllib.request import urlopen

from browser_diagnostics import browser_process
from contextlib import contextmanager
import functools
import hashlib
import http.server
import io
import json
import re
from pathlib import Path
import shutil
import struct
import subprocess
import tarfile
import tempfile
import threading
import zlib

from build_design_review import VIEWS as PORTAL_VIEWS, build_review

ROOT = Path(__file__).resolve().parents[1]
VIEWS = [
    (name,w,h,anchor) for name,(_,w,h,anchor) in PORTAL_VIEWS.items()
] + [
    ("ruble-opening-desktop", 1440, 900, "ruble/"),
    ("ruble-opening-projector", 896, 500, "ruble/"),
    ("ruble-opening-mobile", 390, 844, "ruble/"),
    ("ruble-final-desktop", 1440, 900, "ruble/#final"),
    ("ruble-final-mobile", 390, 844, "ruble/#final"),
    ("ruble-final-compact-desktop", 920, 752, "ruble/#final"),
    ("ruble-final-landscape-phone", 844, 390, "ruble/#final"),
    ("ruble-essence-compact-desktop", 933, 718, "ruble/#essence"),
    ("ruble-future-compact-desktop", 936, 742, "ruble/#future"),
    ("ruble-business-mobile", 320, 568, "ruble/#q-commission"),
    ("ruble-mechanism-tablet", 768, 1024, "ruble/#engineering"),
    ("ruble-risks-projector", 896, 500, "ruble/#risks"),
]
def ensure(ok, msg):
    if not ok:
        raise RuntimeError(msg)

@contextmanager
def serve(directory, *, controlled_cache=False):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def end_headers(self):
            if controlled_cache:
                # Lab only: explicit identical freshness, independent of file mtime.
                self.send_header("Cache-Control", "max-age=3600")
            super().end_headers()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(directory)))
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/"
    finally:
        server.shutdown()
        server.server_close()
        worker.join()

def paeth(a,b,c):
    p=a+b-c
    pa,pb,pc=abs(p-a),abs(p-b),abs(p-c)
    return a if pa<=pb and pa<=pc else b if pb<=pc else c

def read_png(path):
    """Decode non-interlaced 8-bit RGB/RGBA Chrome PNG, all five filters."""
    data=path.read_bytes()
    ensure(data[:8]==b"\x89PNG\r\n\x1a\n", f"{path}: not a PNG")
    pos=8
    packed=[]
    info=None
    while pos<len(data):
        n=struct.unpack(">I",data[pos:pos+4])[0]
        typ=data[pos+4:pos+8]
        payload=data[pos+8:pos+8+n]
        ensure(len(payload)==n and zlib.crc32(typ+payload)&0xffffffff==struct.unpack(">I",data[pos+8+n:pos+12+n])[0],f"{path}: corrupt PNG chunk")
        if typ==b"IHDR":
            info=struct.unpack(">IIBBBBB",payload)
        elif typ==b"IDAT":
            packed.append(payload)
        pos+=n+12
    ensure(info is not None, "Missing IHDR")
    w,h,depth,ctype,comp,filt,interlace=info
    ensure(depth==8 and ctype in (2,6) and comp==filt==interlace==0,"Unsupported Chrome screenshot format")
    channels=3 if ctype==2 else 4
    stride=w*channels
    raw=zlib.decompress(b"".join(packed))
    ensure(len(raw)==h*(stride+1),"Invalid raster length")
    previous=bytearray(stride)
    rgb=bytearray()
    for y in range(h):
        offset=y*(stride+1)
        kind=raw[offset]
        row=bytearray(raw[offset+1:offset+1+stride])
        if kind:
            ensure(1<=kind<=4,"Invalid PNG filter")
            for i in range(stride):
                a=row[i-channels] if i>=channels else 0
                b=previous[i]
                c=previous[i-channels] if i>=channels else 0
                if kind==1: value=a
                elif kind==2: value=b
                elif kind==3: value=(a+b)//2
                else: value=paeth(a,b,c)
                row[i]=(row[i]+value)&255
        if channels==3:
            rgb.extend(row)
        else:
            for i in range(0,stride,4):
                rgb.extend(row[i:i+3])
        previous=row
    return w,h,bytes(rgb)

def diff_pct(a,b):
    ensure(a[:2]==b[:2],"Screenshot dimensions differ")
    aa,bb=a[2],b[2]
    return round(100*sum(aa[i:i+3]!=bb[i:i+3] for i in range(0,len(aa),3))/(a[0]*a[1]),4)

def baseline_fields(current, previous):
    # A rounded 0.0000% can conceal a changed pixel on a large screen.
    return {"changed_pixels_percent": diff_pct(current, previous),
            "baseline_rgb_identical": current == previous}


def visual_retention_days(report, event_name, event, commit):
    """Conservative retention of complete, reproducible visual evidence.

    Short retention is allowed only for a successful, non-draft same-repo PR
    with exact baseline/checkout, all expected views and identical RGB bytes.
    The workflow independently requires success before using this result.
    """
    try:
        if event_name != "pull_request":
            return 14
        pr = event["pull_request"]
        head, base = pr["head"], pr["base"]
        branch = head["ref"]
        rid = head["repo"]["id"]
        if (pr["draft"] is not False or type(rid) is not int or rid <= 0
                or type(base["repo"]["id"]) is not int or base["repo"]["id"] != rid
                or not isinstance(branch, str) or not branch
                or branch.lower().startswith(("design/", "qa/"))):
            return 14
        labels = pr["labels"]
        if (not isinstance(labels, list)
                or any(not isinstance(label["name"], str) for label in labels)
                or any(label["name"].lower() == "retain-visual-evidence" for label in labels)):
            return 14
        if (not all(isinstance(sha, str) and re.fullmatch(r"[a-f0-9]{40}", sha)
                    and sha != "0"*40 for sha in (commit, base["sha"]))
                or report["commit"] != commit or report["baseline"] != base["sha"]):
            return 14
        expected = {name for name, _, _, _ in VIEWS}
        expected |= {name+"-dark" for name, _, _, anchor in VIEWS
                     if not anchor.startswith("ruble/")}
        rows = report["views"]
        if (not isinstance(rows, list) or len(rows) != len(expected)
                or {r["view"] for r in rows} != expected):
            return 14
        for row in rows:
            if ("baseline_status" in row or row.get("baseline_rgb_identical") is not True
                    or type(row.get("changed_pixels_percent")) not in (int, float)
                    or row["changed_pixels_percent"] != 0):
                return 14
        return 3
    except (AttributeError, KeyError, TypeError, ValueError):
        return 14


def write_retention_output(report, output):
    days = 14
    try:
        event_name = os.environ.get("GITHUB_EVENT_NAME", "")
        if event_name == "pull_request":
            with Path(os.environ["GITHUB_EVENT_PATH"]).open("rb") as stream:
                raw = stream.read(1_048_577)
            if len(raw) <= 1_048_576:
                days = visual_retention_days(report, event_name, json.loads(raw),
                                             os.environ.get("GITHUB_SHA", ""))
    except (KeyError, OSError, UnicodeError, ValueError):
        pass
    with output.open("a", encoding="utf-8") as stream:
        stream.write(f"retention_days={days}\n")
    print(f"QA_ARTIFACT_RETENTION days={days}", flush=True)


class DevTools:
    """Small local-only RFC6455/CDP client; no network dependencies."""
    def __init__(self,url):
        u=urlsplit(url)
        ensure(u.scheme=="ws" and u.hostname=="127.0.0.1","Unexpected DevTools address")
        self.sock=socket.create_connection((u.hostname,u.port),timeout=20)
        self.stream=self.sock.makefile("rb")
        key=base64.b64encode(os.urandom(16)).decode()
        req=f"GET {u.path} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        self.sock.sendall(req.encode("ascii"))
        status=self.stream.readline().decode("ascii")
        ensure(" 101 " in status,"DevTools handshake failed: "+status)
        headers={}
        while True:
            line=self.stream.readline()
            if line in (b"\r\n",b""):
                break
            k,v=line.decode("ascii").split(":",1)
            headers[k.lower()]=v.strip()
        accept=base64.b64encode(hashlib.sha1((key+"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        ensure(headers.get("sec-websocket-accept")==accept,"DevTools handshake mismatch")
        self.seq=0
    def send(self,payload,opcode=1):
        n=len(payload)
        prefix=bytes([0x80|opcode,0x80|(n if n<126 else 126 if n<65536 else 127)])
        if n>=126:
            prefix+=struct.pack(">H" if n<65536 else ">Q",n)
        mask=os.urandom(4)
        self.sock.sendall(prefix+mask+bytes(v^mask[i%4] for i,v in enumerate(payload)))
    def read_message(self):
        chunks=[]
        while True:
            a,b=self.stream.read(2)
            n=b&127
            if n==126: n=struct.unpack(">H",self.stream.read(2))[0]
            elif n==127: n=struct.unpack(">Q",self.stream.read(8))[0]
            ensure(n<40_000_000,"DevTools frame too large")
            mask=self.stream.read(4) if b&128 else None
            payload=self.stream.read(n)
            ensure(len(payload)==n,"Truncated DevTools frame")
            if mask: payload=bytes(v^mask[i%4] for i,v in enumerate(payload))
            opcode=a&15
            if opcode==8: raise RuntimeError("DevTools disconnected")
            if opcode==9:
                self.send(payload,10)
                continue
            if opcode==10: continue
            chunks.append(payload)
            if a&128: return json.loads(b"".join(chunks))
    def call(self,method,*,_event=None,**params):
        self.seq+=1
        self.send(json.dumps({"id":self.seq,"method":method,"params":params}).encode())
        result=event=None
        deadline=time.monotonic()+20
        while True:
            if _event:
                ensure(time.monotonic()<deadline,f"{method}: event timeout")
            data=self.read_message()
            if data.get("id")==self.seq:
                ensure("error" not in data,f"{method}: {data.get('error')}")
                result=data["result"]
                if _event is None:
                    return result
            elif _event and data.get("method")==_event:
                event=data["params"]
            if result is not None and event is not None:
                return result,event
    def evaluate(self,expression):
        data=self.call("Runtime.evaluate",expression=expression,returnByValue=True,awaitPromise=True)
        ensure("exceptionDetails" not in data,"JavaScript evaluation failed: "+expression)
        return data["result"].get("value")
    def close(self):
        self.stream.close()
        self.sock.close()

def capture(chrome,url,dest,w,h,profile,anchor,theme=None):
    profile.mkdir(parents=True,exist_ok=True)
    with browser_process([
        chrome,"--headless","--no-sandbox","--disable-dev-shm-usage",
        "--disable-background-networking","--no-first-run","--hide-scrollbars",
        "--remote-debugging-port=0","--remote-debugging-address=127.0.0.1",
        "--user-data-dir="+str(profile),"--window-size="+str(w)+","+str(h),
        "about:blank",
    ], label="visual:"+dest.stem) as proc:
        dev=None
        try:
            portfile=profile/"DevToolsActivePort"
            deadline=time.monotonic()+20
            target=None
            while time.monotonic()<deadline and proc.poll() is None:
                try:
                    # Chrome can create the port file before writing its contents.
                    lines=portfile.read_text().splitlines()
                    if not lines or not lines[0].isdigit():
                        time.sleep(.1)
                        continue
                    port=int(lines[0])
                    with urlopen(f"http://127.0.0.1:{port}/json/list",timeout=2) as response:
                        targets=json.load(response)
                    target=next((x for x in targets if x.get("type")=="page" and x.get("webSocketDebuggerUrl")),None)
                    if target:
                        break
                except (OSError, ValueError):
                    pass
                time.sleep(.1)
            ensure(target is not None,"Chrome DevTools endpoint did not become ready")
            dev=DevTools(target["webSocketDebuggerUrl"])
            dev.call("Page.enable")
            dev.call("Emulation.setDeviceMetricsOverride",width=w,height=h,deviceScaleFactor=1,mobile=False)
            dev.call("Emulation.setEmulatedMedia",features=[{"name":"prefers-reduced-motion","value":"reduce"}])
            if theme is not None:
                ensure(theme in ("light","dark"),"Unknown portal theme")
                # Reproduce a saved user preference before the site theme script runs.
                dev.call("Page.addScriptToEvaluateOnNewDocument",source="if(location.origin === "+json.dumps(urlsplit(url).scheme+"://"+urlsplit(url).netloc)+") localStorage.setItem('21percent.theme',"+json.dumps(theme)+");")
            dev.call("Page.navigate",url=url)
            deadline=time.monotonic()+20
            ready=False
            while time.monotonic()<deadline:
                ready=dev.evaluate("document.readyState==='complete' && (document.body.classList.contains('live-ready') || document.body.dataset.universeReady==='true' || document.body.dataset.oasisReady==='true' || (() => {const grid=document.getElementById('resource-grid'),status=document.getElementById('search-status'),controls=document.getElementById('library-controls');const n=grid?.children.length||0;return n>0 && !!grid.querySelector('.reader-open') && !!controls && !controls.hidden && status?.textContent.trim()==='Материалов найдено: '+n+' из '+n;})())")
                if ready: break
                time.sleep(.15)
            ensure(ready,"Portal did not initialize before screenshot")
            if theme is not None:
                actual=dev.evaluate("""({theme:document.documentElement.dataset.theme,scheme:getComputedStyle(document.documentElement).colorScheme,ink:getComputedStyle(document.documentElement).getPropertyValue('--ink').trim().toUpperCase(),meta:document.querySelector('meta[name="theme-color"]').content.toUpperCase()})""")
                ink={"light":"#F5F7FA","dark":"#0B1016"}[theme]
                ensure(actual=={"theme":theme,"scheme":theme,"ink":ink,"meta":ink},f"Wrong theme: expected {theme}, got {actual}")
            selector=json.dumps(anchor.lstrip("#"))
            location=dev.evaluate("""(async()=>{const id="""+selector+""";const e=id?document.getElementById(id):null;if(id&&!e)throw Error('Missing section');if(e&&e.getClientRects().length===0&&document.querySelector('#constellation.signal-home')){location.hash=id;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));}await document.fonts.ready;document.documentElement.style.scrollBehavior='auto';window.scrollTo(0,e?Math.max(0,e.getBoundingClientRect().top+window.scrollY-90):0);if(id==='mascot'){const img=e.querySelector('.mascot-art');if(!img)throw Error('Missing mascot');await img.decode();if(!img.naturalWidth)throw Error('Mascot not decoded');}await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));return {top:e?e.getBoundingClientRect().top:0,scroll:window.scrollY,viewport:window.innerHeight,visible:e?e.getBoundingClientRect().bottom>0&&e.getBoundingClientRect().width>0:true,documentHeight:document.documentElement.scrollHeight,overflowY:Math.max(0,document.documentElement.scrollHeight-document.documentElement.clientHeight)};})()""")
            ensure(location["visible"] and -100<=location["top"]<h,f"Wrong section position: {anchor} {location}")
            time.sleep(.25)
            shot=dev.call("Page.captureScreenshot",format="png",fromSurface=True,captureBeyondViewport=False)
            dest.write_bytes(base64.b64decode(shot["data"],validate=True))
            image=read_png(dest)
            ensure(image[:2]==(w,h),f"Unexpected screenshot dimensions: {dest.name} {image[:2]}")
            sample={image[2][i:i+3] for i in range(0,len(image[2]),3*31)}
            ensure(len(sample)>20,f"Blank or nearly uniform screenshot: {dest.name}")
            print(f"Captured {dest.name}: {location}",flush=True)
            return image
        finally:
            if dev: dev.close()
            proc.terminate()
            try: proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,default=Path("visual-qa"))
    parser.add_argument("--baseline",default="")
    parser.add_argument("--retention-output",type=Path,help="Optional CI step output after complete visual validation")
    args=parser.parse_args()
    chrome=next((shutil.which(n) for n in ("google-chrome","chromium","chromium-browser") if shutil.which(n)),None)
    ensure(chrome,"Chrome or Chromium required")
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    report={"browser":subprocess.check_output([chrome,"--version"],text=True).strip(),
            "commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "baseline":args.baseline or None,"views":[]}
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        base_dir=None
        if args.baseline and set(args.baseline)!={"0"}:
            archive=subprocess.check_output(["git","archive",args.baseline,"docs"],cwd=ROOT)
            baseline=tmp/"baseline"
            baseline.mkdir()
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                # Git archive of a fixed repository commit, reject unsafe paths.
                for member in tar.getmembers():
                    ensure(not member.issym() and not member.islnk() and (baseline/member.name).resolve().is_relative_to(baseline),"Unsafe baseline archive")
                tar.extractall(baseline,filter="data")
            base_dir=baseline/"docs"
        with serve(ROOT/"docs") as current_url:
            pairs={}
            count=0
            views=[(name,w,h,anchor,None if anchor.startswith("ruble/") else "light") for name,w,h,anchor in VIEWS]
            views.extend((name+"-dark",w,h,anchor,"dark") for name,w,h,anchor in VIEWS if not anchor.startswith("ruble/"))
            for name,w,h,anchor,theme in views:
                path=out/(name+".png")
                route=anchor if anchor.startswith(("ruble/","universe/","oasis/")) else ""
                section=("#"+route.split("#",1)[1] if "#" in route else "") if route.startswith("universe/") else ("" if route else anchor)
                current=capture(chrome,current_url+route,path,w,h,tmp/("profile-"+name),section,theme)
                count+=1
                if theme=="light":
                    pairs[name]=current
                elif theme=="dark":
                    difference=diff_pct(pairs.pop(name.removesuffix("-dark")),current)
                    ensure(difference>0,f"Light and dark screenshots identical: {name}")
                record={"view":name,"width":w,"height":h,"sha256":hashlib.sha256(path.read_bytes()).hexdigest()}
                if theme is not None:
                    record["theme"]=theme
                if theme=="dark":
                    record["light_dark_changed_pixels_percent"]=difference
                # A registered new screen may have no matching anchor in the pre-feature baseline.
                # All existing screens still require a baseline comparison.
                new_section = section in {"#goal-title", "#scenario-title", "#ecosystem"} and base_dir and ('id="'+section[1:]+'"') not in (base_dir/"index.html").read_text(encoding="utf-8")
                new_route = base_dir and ((route.startswith("universe/") and not (base_dir/"universe/index.html").is_file()) or (route.startswith("oasis/") and not (base_dir/"oasis/index.html").is_file()))
                if new_section or new_route:
                    record["baseline_status"] = "new-route" if new_route else "new-section"
                if base_dir and not new_section and not new_route:
                    with serve(base_dir) as old_url:
                        previous_path=out/("baseline-"+name+".png")
                        previous=capture(chrome,old_url+route,previous_path,w,h,tmp/("baseline-"+name),section,theme)
                    record.update(baseline_fields(current,previous))
                report["views"].append(record)
                print(name,record,flush=True)
    (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    ensure(not pairs,"Missing dark counterparts")
    build_review(out)
    if args.retention_output is not None:
        write_retention_output(report, args.retention_output)
    print(f"PASS: {count} real Chromium screenshots; theme, dimensions and raster integrity verified")
    if args.baseline:
        print("Visual pixel differences are reported for review, not automatic aesthetic approval.")

if __name__=="__main__":
    main()
