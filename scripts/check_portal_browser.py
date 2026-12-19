#!/usr/bin/env python3
"""Run browser interactions in real time; resize events must actually be delivered."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from urllib.request import urlopen

from browser_diagnostics import browser_process

from check_portal_visual import DevTools, serve

ROOT = Path(__file__).resolve().parents[1]
chrome = next((shutil.which(name) for name in ("google-chrome", "chromium", "chromium-browser") if shutil.which(name)), None)
if not chrome:
    raise SystemExit("Browser test requires Chrome or Chromium")
marker = "PASS: portal browser interactions, five-width visual geometry, focus and contrast"
with tempfile.TemporaryDirectory() as tmp:
    site = Path(tmp) / "site"
    profile = Path(tmp) / "chrome"
    profile.mkdir()
    shutil.copytree(ROOT / "docs", site)
    shutil.copy2(ROOT / "scripts/portal_browser_test.html", site / "browser-test.html")
    with serve(site) as url:
        with browser_process([
            chrome, "--headless", "--no-sandbox", "--disable-dev-shm-usage",
            "--disable-background-networking", "--no-first-run",
            "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1",
            "--user-data-dir=" + str(profile), "--window-size=1600,1100", "about:blank",
        ], label="portal-interactions") as proc:
            dev = None
            try:
                target = None
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline and proc.poll() is None:
                    try:
                        lines = (profile / "DevToolsActivePort").read_text().splitlines()
                        if lines and lines[0].isdigit():
                            with urlopen(f"http://127.0.0.1:{lines[0]}/json/list", timeout=2) as response:
                                target = next((x for x in json.load(response) if x.get("type") == "page" and x.get("webSocketDebuggerUrl")), None)
                            if target:
                                break
                    except (OSError, ValueError):
                        pass
                    time.sleep(.1)
                if not target:
                    raise RuntimeError("Browser DevTools endpoint unavailable")
                dev = DevTools(target["webSocketDebuggerUrl"])
                dev.call("Page.enable")
                dev.call("Emulation.setEmulatedMedia", features=[{"name":"prefers-reduced-motion","value":"reduce"}])
                def wait_for(expression, description, timeout=15):
                    deadline = time.monotonic() + timeout
                    while time.monotonic() < deadline and proc.poll() is None:
                        try:
                            if dev.evaluate(expression):
                                return
                        except (RuntimeError, ValueError):
                            pass  # The execution context can change during navigation.
                        time.sleep(.1)
                    if description.startswith(("S2 art, contrast and geometry ", "home scene geometry ")):
                        try:
                            detail = dev.evaluate("""(() => {
                                const map=document.querySelector('.constellation-map');
                                const rect=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};
                                return {failedChecks:window.__sceneGeometryFailures||[],horizonMask:map.closest('.signal-home')?(()=>{const s=getComputedStyle(document.querySelector('.signal-home-values'),'::before');return {image:s.maskImage,composite:s.maskComposite};})():null,url:location.href,theme:document.documentElement.dataset.theme,width:innerWidth,clientWidth:document.documentElement.clientWidth,scrollWidth:document.documentElement.scrollWidth,
                                    coreLight:(()=>{const mark=map.querySelector('.constellation-core-mark');if(!mark)return null;const top=getComputedStyle(mark,'::before'),reflection=getComputedStyle(mark,'::after');return {mark:rect(mark),beamImage:top.backgroundImage,beamSize:top.backgroundSize,beamPointer:top.pointerEvents,reflectionImage:reflection.backgroundImage,reflectionSize:reflection.backgroundSize,reflectionHeight:reflection.height,reflectionBottom:reflection.bottom,reflectionLeft:reflection.left,reflectionRight:reflection.right,reflectionZ:reflection.zIndex,reflectionPosition:reflection.position,reflectionPointer:reflection.pointerEvents};})(),
                                    landscape:{top:getComputedStyle(map,'::before').top,right:getComputedStyle(map,'::before').right,bottom:getComputedStyle(map,'::before').bottom,mapRight:map.getBoundingClientRect().right,home:map.closest('.signal-home')?rect(map.closest('.signal-home')):null,panoramaHeight:map.closest('.signal-home')?getComputedStyle(map.closest('.signal-home'),'::after').height:null,terrainMask:getComputedStyle(map,'::before').maskImage,panoramaMask:map.closest('.signal-home')?getComputedStyle(map.closest('.signal-home'),'::after').maskImage:null,panoramaLeft:map.closest('.signal-home')?getComputedStyle(map.closest('.signal-home'),'::after').left:null},
                                    art:[...map.querySelectorAll('.constellation-art,.constellation-core-art')].map(e=>({tag:e.tagName,component:e.closest('[data-component]')?.dataset.component||'core',rect:rect(e),parent:rect(e.closest('.constellation-node,.constellation-core-mark')),complete:e.complete||false,naturalWidth:e.naturalWidth||0,background:getComputedStyle(e).backgroundImage,hidden:e.getAttribute('aria-hidden')})),
                                    silhouetteLayers:[...map.querySelectorAll('.constellation-art-endurance,.constellation-art-zion,.constellation-art-arena,.constellation-art-matrix,.constellation-art-oasis')].map(e=>{const s=getComputedStyle(e),p=getComputedStyle(e,'::before'),r=e.getBoundingClientRect();return {id:e.closest('a').dataset.component,backgroundSize:s.backgroundSize,backgroundImage:s.backgroundImage,pseudoImage:p.backgroundImage,pseudoSize:p.backgroundSize,pseudoRepeat:p.backgroundRepeat,position:p.position,pointerEvents:p.pointerEvents,content:p.content,insets:[p.left,p.top,p.right,p.bottom],painted:[r.left+parseFloat(p.left),r.top+parseFloat(p.top),r.right-parseFloat(p.right),r.bottom-parseFloat(p.bottom)]};}),
                                    wireAnchors:[...map.querySelectorAll('.constellation-node')].map((n,i)=>{const a=n.getBoundingClientRect(),c=map.querySelector('.scene-route-'+n.dataset.component+' circle').getBoundingClientRect(),x=(c.left+c.right)/2,y=(c.top+c.bottom)/2;return {id:n.dataset.component,gap:i%2===0?x-a.right:a.left-x,dy:y-(a.top+a.bottom)/2,lowerInset:a.bottom-y,d:getComputedStyle(map.querySelector('.scene-route-'+n.dataset.component+' .scene-wire')).d};}),
                                    nodes:[...map.querySelectorAll('.constellation-node')].map(e=>({id:e.dataset.component,rect:rect(e),client:[e.clientWidth,e.clientHeight],scroll:[e.scrollWidth,e.scrollHeight]})),
                                    titles:[...map.querySelectorAll('.constellation-node')].map(e=>{const title=e.querySelector('.constellation-copy strong'),copy=e.querySelector('.constellation-copy'),art=e.querySelector('.constellation-art'),text=title.firstChild,word=text.data.split(' ')[0],style=getComputedStyle(title),canvas=document.createElement('canvas'),ctx=canvas.getContext('2d'),range=document.createRange(),tops=[];ctx.font=style.fontWeight+' '+style.fontSize+' '+style.fontFamily;for(let i=0;i<word.length;i++){range.setStart(text,i);range.setEnd(text,i+1);tops.push(range.getBoundingClientRect().top);}return {id:e.dataset.component,word,wordWidth:ctx.measureText(word).width,copy:rect(copy),title:rect(title),art:rect(art),artRatio:art.getBoundingClientRect().width/e.getBoundingClientRect().width,backgroundSize:getComputedStyle(art).backgroundSize,wordLineCount:new Set(tops).size,font:ctx.font,status:rect(copy.querySelector('.constellation-status')),statusFont:getComputedStyle(copy.querySelector('.constellation-status')).fontSize,label:rect(copy.querySelector('.micro')),arrow:{font:getComputedStyle(e,'::after').fontSize,width:getComputedStyle(e,'::after').width,height:getComputedStyle(e,'::after').height,top:getComputedStyle(e,'::after').top,right:getComputedStyle(e,'::after').right}};}),
                                    shortcuts:[...document.querySelectorAll('.signal-shortcut')].map(e=>({href:e.getAttribute('href'),rect:rect(e),client:[e.clientWidth,e.clientHeight],scroll:[e.scrollWidth,e.scrollHeight],art:[...e.querySelectorAll('.signal-shortcut-art')].map(a=>({rect:rect(a),position:getComputedStyle(a).backgroundPosition,positionX:getComputedStyle(a).backgroundPositionX,positionY:getComputedStyle(a).backgroundPositionY,size:getComputedStyle(a).backgroundSize,background:getComputedStyle(a).backgroundImage,hidden:a.getAttribute('aria-hidden')}))})),
                                    hierarchy:{toolbar:document.querySelector('.portal-header .top-inner')?rect(document.querySelector('.portal-header .top-inner')):null,logo:document.querySelector('.portal-header .wordmark')?rect(document.querySelector('.portal-header .wordmark')):null,tools:document.querySelector('.portal-header .top-tools')?rect(document.querySelector('.portal-header .top-tools')):null,nav:[...document.querySelectorAll('.portal-header .nav a')].map(e=>({label:e.textContent.trim(),font:getComputedStyle(e).fontSize,client:[e.clientWidth,e.clientHeight],scroll:[e.scrollWidth,e.scrollHeight]})),shortcuts:[...document.querySelectorAll('.signal-shortcut-art')].map(e=>{const a=e.closest('a'),copy=a.children[1],arrow=a.querySelector('.signal-shortcut-arrow');return {href:a.getAttribute('href'),ratio:e.getBoundingClientRect().width/a.getBoundingClientRect().width,copy:rect(copy),text:rect(copy.lastElementChild),arrow:rect(arrow)};}),heading:document.querySelector('.signal-home-intro h1')?rect(document.querySelector('.signal-home-intro h1')):null,intro:(()=>{const h=document.querySelector('.signal-home-intro h1');if(!h)return null;const range=document.createRange();range.selectNodeContents(h.firstChild);return {box:rect(h.parentElement),font:getComputedStyle(h).font,lineRects:[...range.getClientRects()].filter(r=>r.width>0).map(r=>[r.x,r.y,r.width,r.height]),actions:[...h.parentElement.querySelectorAll('.actions a')].map(e=>({rect:rect(e),client:[e.clientWidth,e.clientHeight],scroll:[e.scrollWidth,e.scrollHeight]}))};})()},
                                    discover:[...document.querySelectorAll('.signal-discover-link')].map(e=>({href:e.getAttribute('href'),rect:rect(e),client:[e.clientWidth,e.clientHeight],scroll:[e.scrollWidth,e.scrollHeight]})),
                                    values:[...document.querySelectorAll('.signal-value')].map(e=>({id:e.dataset.value,rect:rect(e),client:[e.clientWidth,e.clientHeight],scroll:[e.scrollWidth,e.scrollHeight]})),mapRect:rect(map),
                                    resources:performance.getEntriesByType('resource').filter(e=>/endurance|zion|arena|matrix|oasis|environment|panorama|shortcuts|horizon/.test(e.name)).map(e=>({name:e.name,decoded:e.decodedBodySize,transfer:e.transferSize,initiator:e.initiatorType}))};
                            })()""")
                            print("SCENE_GEOMETRY_DIAGNOSTIC " + json.dumps(detail, ensure_ascii=False), flush=True)
                        except (RuntimeError, ValueError) as exc:
                            print("SCENE_GEOMETRY_DIAGNOSTIC_UNAVAILABLE " + str(exc), flush=True)
                    raise RuntimeError("Browser check failed: " + description)

                def open_theme(expected, section=""):
                    target_url = url + "index.html?theme-probe=" + str(time.monotonic_ns()) + ("#" + section if section else "")
                    dev.call("Page.navigate", url=target_url)
                    wait_for("location.href === " + json.dumps(target_url) +
                             " && document.readyState === 'complete' && document.documentElement.dataset.theme === "
                             + json.dumps(expected) + " && document.getElementById('theme-toggle')?.hidden === false && "
                             "document.getElementById('theme-toggle').getAttribute('aria-pressed') === "
                             + json.dumps(str(expected == 'dark').lower()) +
                             " && document.querySelector('meta[name=theme-color]').content === " +
                             json.dumps('#0B1016' if expected == 'dark' else '#F5F7FA'), "restore " + expected)
                def open_screen(section):
                    dev.evaluate("location.hash="+json.dumps(section)+"; true")
                    wait_for("location.hash==="+json.dumps("#"+section)+" && document.getElementById("+json.dumps(section)+").getBoundingClientRect().width>0", "visible screen "+section)

                dev.call("Emulation.setEmulatedMedia", features=[{"name":"prefers-reduced-motion","value":"reduce"},{"name":"prefers-color-scheme","value":"light"}])
                open_theme("dark")
                wait_for("localStorage.getItem('21percent.theme') === null && getComputedStyle(document.documentElement).colorScheme === 'dark'", "dark default even with light system")
                dev.evaluate("document.getElementById('theme-toggle').click(); true")
                wait_for("localStorage.getItem('21percent.theme') === 'light' && document.documentElement.dataset.theme === 'light'", "save light")
                open_theme("light")
                dev.evaluate("document.getElementById('theme-toggle').click(); true")
                wait_for("localStorage.getItem('21percent.theme') === 'dark' && document.documentElement.dataset.theme === 'dark'", "save dark")
                open_theme("dark")
                dev.evaluate("localStorage.setItem('21percent.theme','invalid'); true")
                open_theme("dark")
                dev.evaluate("localStorage.removeItem('21percent.theme'); true")
                open_theme("dark")
                print("PASS: dark default, saved light and dark themes after navigation; invalid value fallback", flush=True)
                # Fail only the MATRIX storage key; keep theme and unrelated keys intact.
                for theme in ("dark", "light"):
                    dev.evaluate("localStorage.setItem('21percent.theme',"+json.dumps(theme)+"); true")
                    for operation in ("getItem", "setItem", "removeItem"):
                        source = """(() => {const op=OP;const original=Storage.prototype[op];Storage.prototype[op]=function(key,...args){if(key==='21percent.matrix.progress.v1')throw new Error('synthetic MATRIX storage failure');return original.call(this,key,...args);};})()""".replace("OP",json.dumps(operation))
                        script = dev.call("Page.addScriptToEvaluateOnNewDocument", source=source)
                        try:
                            open_theme(theme,"practice")
                            wait_for("document.querySelector('[aria-label=\"Учебный прогресс\"] [role=status]') !== null", "MATRIX progress ready")
                            if operation == "setItem":
                                dev.evaluate("""(() => {const f=document.querySelector('#practice .exercise-attempt form');for(const i of f.querySelectorAll('input[data-expected]'))i.value=i.dataset.expected;f.dispatchEvent(new Event('submit',{cancelable:true}));return true;})()""")
                            elif operation == "removeItem":
                                dev.evaluate("document.querySelector('[aria-label=\"Учебный прогресс\"] button').click(); true")
                            wait_for("document.querySelector('[aria-label=\"Учебный прогресс\"] [role=status]').textContent.includes('Изменения только на этой странице')", "MATRIX temporary progress "+operation+" "+theme)
                        finally:
                            dev.call("Page.removeScriptToEvaluateOnNewDocument", identifier=script["identifier"])
                open_theme("light")
                dev.evaluate("localStorage.removeItem('21percent.theme'); true")
                open_theme("dark")
                print("PASS: MATRIX temporary storage notice in both themes", flush=True)
                # Same URL emitted by the Telegram WebApp button, including a
                # synthetic Telegram launch fragment. Never use real initData.
                for suffix in ("?view=feed", "?view=feed#tgWebAppData=synthetic-fixture"):
                    dev.call("Page.navigate", url=url + suffix)
                    wait_for("location.search === '' && location.hash === '#feed' && document.readyState === 'complete' && document.getElementById('feed')?.getBoundingClientRect().width > 0 && document.querySelector('.nav a[href=\\\"#feed\\\"]')?.getAttribute('aria-current') === 'location'", "Telegram feed entry " + suffix)
                    open_screen("research")
                    dev.call("Page.reload")
                    wait_for("location.hash === '#research' && document.readyState === 'complete' && document.getElementById('research')?.getBoundingClientRect().width > 0", "feed entry consumed; reload preserves navigation")
                open_theme("dark")
                print("PASS: Telegram query feed route and synthetic launch fragment; normal navigation preserved", flush=True)
                # Both themes must display all six original-concept emblem sketches on desktop and narrow screens.
                for theme in ("light", "dark"):
                    dev.evaluate("localStorage.setItem('21percent.theme',"+json.dumps(theme)+"); true")
                    open_theme(theme)
                    for width,height in ((1440,1000),(320,800)):
                        dev.call("Emulation.setDeviceMetricsOverride",width=width,height=height,deviceScaleFactor=1,mobile=False)
                        open_screen("achievements")
                        wait_for("""(() => {const a=document.querySelectorAll('.achievement-grid li');return innerWidth==="""+str(width)+""" && a.length===6 && [...a].every(x=>{const i=x.querySelector('img'),r=x.getBoundingClientRect();return i.complete&&i.naturalWidth===192&&r.width>0&&r.left>=-1&&r.right<=innerWidth+1&&x.scrollWidth<=x.clientWidth+1})})()""", "achievement gallery "+theme+" "+str(width))
                        open_screen("mascot")
                        dev.evaluate("document.querySelector('.mascot-art').scrollIntoView({block:'center',behavior:'instant'}); true")
                        wait_for("""(() => {const a=document.querySelector('.mascot-art'),p=document.querySelector('.mascot-panel');if(!a||!p)return false;const r=p.getBoundingClientRect(),ar=a.getBoundingClientRect();return a.complete&&a.naturalWidth===704&&a.naturalHeight===883&&ar.width>0&&ar.left>=r.left-1&&ar.right<=r.right+1&&r.left>=-1&&r.right<=innerWidth+1&&p.scrollWidth<=p.clientWidth+1&&getComputedStyle(p).backgroundImage.includes('pixel-pattern.svg')})()""","mascot and pattern "+theme+" "+str(width))
                        open_screen("ecosystem")
                        wait_for("(() => {const i=document.querySelector('.universe-card[data-component=maximus] img');return i.complete&&i.naturalWidth===128&&i.naturalHeight===128&&i.getBoundingClientRect().width>0})()", "ecosystem mascot "+theme+" "+str(width))
                dev.call("Emulation.clearDeviceMetricsOverride")
                dev.evaluate("localStorage.removeItem('21percent.theme'); true")
                print("PASS: six achievement emblems in both themes at 320 and 1440 px",flush=True)
                # Exercise the actual animation in the normal-motion browser before the reduced-motion regression.
                dev.call("Emulation.setEmulatedMedia", features=[{"name":"prefers-reduced-motion","value":"no-preference"}])
                dev.evaluate("localStorage.setItem('21percent.theme','light'); true")
                open_theme("light", "ecosystem")
                wait_for("!document.getElementById('brand-replay').hidden && document.querySelector('.hero-mark').dataset.brandMotion === 'playing'", "one-shot logo start")
                wait_for("!document.querySelector('.hero-mark').dataset.brandMotion && getComputedStyle(document.querySelector('.hero-mark .pixel-two')).opacity === '1'", "complete static logo", timeout=8)
                dev.evaluate("document.getElementById('theme-toggle').click(); document.getElementById('brand-replay').click(); true")
                wait_for("document.documentElement.dataset.theme === 'dark' && document.querySelector('.hero-mark').dataset.brandMotion === 'playing' && getComputedStyle(document.querySelector('.hero-mark .pixel-cursor')).animationName === 'brand-cursor'", "dark theme replay")
                dev.evaluate("document.getElementById('motion-toggle').click(); true")
                wait_for("document.documentElement.dataset.motion === 'paused' && !document.querySelector('.hero-mark').dataset.brandMotion && getComputedStyle(document.querySelector('.hero-mark .pixel-two')).opacity === '1' && document.getElementById('brand-replay').disabled", "pause restores complete mark")
                dev.evaluate("document.getElementById('motion-toggle').click(); document.getElementById('brand-replay').click(); true")
                wait_for("document.querySelector('.hero-mark').dataset.brandMotion === 'playing'", "manual replay")
                dev.call("Emulation.setEmulatedMedia", features=[{"name":"prefers-reduced-motion","value":"reduce"}])
                wait_for("document.getElementById('brand-replay').hidden && !document.querySelector('.hero-mark').dataset.brandMotion && getComputedStyle(document.querySelector('.hero-mark .pixel-two')).opacity === '1'", "reduced motion restores static mark")
                dev.evaluate("localStorage.removeItem('21percent.theme'); true")
                print("PASS: one-shot logo, dark replay, pause and reduced-motion fallback", flush=True)
                # Exercise the new route with normal motion, then a user pause and a system override.
                dev.call("Emulation.setEmulatedMedia", features=[{"name":"prefers-reduced-motion","value":"no-preference"}])
                dev.call("Page.navigate", url=url+"universe/")
                wait_for("document.body?.dataset.universeReady==='true' && document.documentElement.dataset.motion==='running'", "universe normal motion")
                # Actual native keyboard traversal, not synthetic DOM key events.
                dev.evaluate("document.querySelector('.constellation-node').focus(); true")
                for component in ("arena", "endurance", "matrix", "zion", "oasis"):
                    dev.call("Input.dispatchKeyEvent", type="rawKeyDown", key="Tab", code="Tab", windowsVirtualKeyCode=9)
                    dev.call("Input.dispatchKeyEvent", type="keyUp", key="Tab", code="Tab", windowsVirtualKeyCode=9)
                    wait_for("document.activeElement?.dataset.component===" + repr(component), "universe Tab order " + component)
                dev.call("Input.dispatchKeyEvent", type="rawKeyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13)
                dev.call("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13)
                wait_for("location.hash==='#component-oasis' && document.getElementById('component-oasis').open", "universe keyboard activation")
                print("PASS: native SIGNAL ROOM Tab order and Enter", flush=True)
                dev.evaluate("document.getElementById('component-endurance').open=true; true")
                wait_for("getComputedStyle(document.querySelector('#component-endurance .universe-symbol')).animationName==='universe-orbit'", "universe component animation")
                dev.evaluate("document.getElementById('universe-motion').click(); true")
                wait_for("document.documentElement.dataset.motion==='paused' && getComputedStyle(document.querySelector('#component-endurance .universe-symbol')).animationName==='none'", "universe manual pause")
                dev.evaluate("document.getElementById('universe-motion').click(); true")
                wait_for("document.documentElement.dataset.motion==='running'", "universe resume")
                dev.call("Emulation.setEmulatedMedia", features=[{"name":"prefers-reduced-motion","value":"reduce"}])
                wait_for("document.documentElement.dataset.motion==='paused' && document.getElementById('universe-motion').disabled && getComputedStyle(document.querySelector('#component-endurance .universe-symbol')).animationName==='none'", "universe system reduced motion")
                print("PASS: universe animation, manual pause, resume and reduced motion",flush=True)
                # S2: loaded art, link geometry and palette contrast, independently of screenshots.
                scene_geometry = """(() => {
                    const map=document.querySelector('.constellation-map'),core=map?.querySelector('.constellation-core');
                    const nodes=[...map.querySelectorAll('.constellation-node')],art=[...map.querySelectorAll('.constellation-art,.constellation-core-art')];
                    const box=el=>el.getBoundingClientRect(),inside=(el,parent)=>{const a=box(el),b=box(parent);return a.width>0&&a.height>0&&a.left>=b.left-1&&a.right<=b.right+1&&a.top>=b.top-1&&a.bottom<=b.bottom+1};
                    const vars=getComputedStyle(map),rgb=name=>vars.getPropertyValue(name).trim().match(/[0-9a-f]{2}/gi).map(x=>parseInt(x,16)/255);
                    const lum=name=>rgb(name).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4).reduce((a,x,i)=>a+x*[.2126,.7152,.0722][i],0);
                    const contrast=(a,b)=>{const x=lum(a),y=lum(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
                    const field=map.querySelector('.scene-field'),coreArt=core.querySelector('.constellation-core-art');
                    const desktop=innerWidth>=1000,mid=box(coreArt),home=map.closest('.signal-home');
                    const compactDesktop=!!home&&innerWidth>=1200&&innerHeight<=1080;
                    const compactMobile=!!home&&innerWidth<=1199;
                    const compactLandscape=compactMobile&&innerWidth>=769&&innerHeight<=500;
                    const contentExtra=Math.max(0,Math.min(240,(innerWidth-1440)*.5))+Math.max(0,Math.min(120,(innerWidth-1840)*1.5)),contentWidth=1344+contentExtra;
                    const mediumBleed=Math.max(0,(innerWidth-Math.min(1320,innerWidth-64))/2-8);
                    const viewportBleed=Math.max(0,(innerWidth-contentWidth)/2-8),localBleed=Math.min(48,viewportBleed),terrainBleed=Math.max(0,Math.min(48,viewportBleed-24)),panoramaBleed=Math.min((1960-contentWidth)/2,viewportBleed),originalPanoramaHeight=Math.max(140,Math.min(192,140+(contentWidth+2*panoramaBleed-1424)*.097222)),panoramaHeight=compactDesktop?Math.min(originalPanoramaHeight,Math.max(44,innerHeight-856)):originalPanoramaHeight;
                    const fade=s=>s.maskImage.startsWith('linear-gradient(')&&s.maskImage.includes('rgba(0, 0, 0, 0)');
                    const targets={maximus:'#mascot',arena:'universe/#component-arena',endurance:'#research',matrix:'#practice',zion:'universe/#component-zion',oasis:'oasis/'};
                    const openingOk=!home||(document.querySelector('#main').firstElementChild===home&&(innerWidth<1200||(box(home.querySelector('.signal-home-intro')).right<box(map).left&&box(map).bottom<=innerHeight+1)));
                    const layoutOk=compactMobile||!desktop||nodes.every((node,i)=>i%2===0?box(node).right<mid.left:box(node).left>mid.right)&&mid.height>=2.1*Math.max(...nodes.map(n=>box(n.querySelector('.constellation-art')).height));
                    const terrainUrl=new URL((home?'portal/':'../portal/')+'signal-room/environment-'+document.documentElement.dataset.theme+'.webp',location.href).href;
                    const terrainStyle=home&&innerWidth>=1200?getComputedStyle(map,'::before'):getComputedStyle(field);
                    const terrainOk=innerWidth>=769?terrainStyle.backgroundImage.includes(terrainUrl)&&performance.getEntriesByName(terrainUrl,'resource').some(e=>e.initiatorType==='css')&&[...field.querySelectorAll('.scene-land-far,.scene-land-mid,.scene-land-near')].every(e=>getComputedStyle(e).display==='none')&&(!home||innerWidth<1200||(terrainStyle.pointerEvents==='none'&&Math.abs(parseFloat(terrainStyle.right)+(innerWidth>=1440?terrainBleed:mediumBleed))<=.1&&fade(terrainStyle)&&parseFloat(terrainStyle.top)===(innerWidth>=1440?-20:-8)&&parseFloat(terrainStyle.bottom)===-28&&getComputedStyle(field).backgroundImage==='none')):getComputedStyle(field).backgroundImage==='none'&&[...field.querySelectorAll('.scene-land-far,.scene-land-mid,.scene-land-near')].every(e=>getComputedStyle(e).display!=='none');
                    const terrainContinuityOk=!home||innerWidth<1440||(()=>{
                        const outer=getComputedStyle(map,'::after'),right=box(map).right-parseFloat(terrainStyle.right),viewport=document.documentElement.clientWidth;
                        const arena=box(nodes.find(n=>n.dataset.component==='arena')),sourceScale=(box(map).height-parseFloat(terrainStyle.top)-parseFloat(terrainStyle.bottom))/480;
                        const sideStart=right-(1446-1362)*sourceScale,sideEnd=right-(1446-1424)*sourceScale;
                        return terrainStyle.backgroundSize==='auto 100%'&&terrainStyle.backgroundRepeat==='no-repeat'&&terrainStyle.backgroundPosition==='100% 50%'&&terrainStyle.clipPath==='none'&&outer.backgroundImage==='none'&&
                            Math.abs(parseFloat(terrainStyle.right)+terrainBleed)<=.1&&right<=viewport+1&&right>=box(map).right&&terrainBleed<=48&&sideStart<=arena.right+8&&sideEnd>=arena.right-8&&fade(terrainStyle)&&terrainStyle.maskImage.includes('rgb(0, 0, 0) 36px')&&terrainStyle.maskImage.includes('calc(100% - 12px)')&&terrainStyle.pointerEvents==='none';
                    })();
                    const panoramaUrl=new URL('portal/signal-room/panorama-'+document.documentElement.dataset.theme+'.webp',location.href).href;
                    const panoramaOk=!home||(!compactMobile&&innerWidth>=769?getComputedStyle(home,'::after').backgroundImage.includes(panoramaUrl)&&getComputedStyle(home,'::after').pointerEvents==='none'&&performance.getEntriesByName(panoramaUrl,'resource').some(e=>e.initiatorType==='css')&&box(home).bottom-box(home.querySelector('.signal-home-more')).bottom>=parseFloat(getComputedStyle(home,'::after').height):getComputedStyle(home,'::after').backgroundImage==='none'&&(!compactMobile||innerWidth<769||(getComputedStyle(home,'::after').content==='none'&&parseFloat(getComputedStyle(home,'::after').height)===0)));
                    const lightWires=[...field.querySelectorAll('.scene-route')].every(g=>{const paths=[...g.querySelectorAll('path')];return paths.length===3&&paths.every(p=>p.getAttribute('d')===paths[0].getAttribute('d')&&getComputedStyle(p).d===getComputedStyle(paths[0]).d);});
                    const lightTheme=document.documentElement.dataset.theme==='light';
                    const wireColor=(id)=>getComputedStyle(field.querySelector('.scene-route-'+id)).getPropertyValue('--wire').trim().toUpperCase();
                    const wirePaletteOk=wireColor('endurance')===(home?(lightTheme?'#A03FBE':'#D479FF'):(lightTheme?'#087F8A':'#21D4DB'))&&
                        wireColor('matrix')===(home?(lightTheme?'#087D4B':'#49FF9C'):(lightTheme?'#6B9E00':'#B5FF3D'))&&
                        [...field.querySelectorAll('.scene-route')].every(g=>getComputedStyle(g.querySelector('.scene-wire')).strokeWidth===(home?(innerWidth>=1440?'3px':'2.5px'):'4px')&&
                            (!home||getComputedStyle(g.querySelector('circle')).fill==='rgb(245, 255, 241)'));
                    const wireDepthOk=[...field.querySelectorAll('.scene-route')].every(g=>{
                        const halo=getComputedStyle(g.querySelector('.scene-halo')),highlight=getComputedStyle(g.querySelector('.scene-wire-highlight'));
                        const wide=home&&innerWidth>=1440;
                        return halo.strokeWidth===(wide?'13px':home?'11px':'14px')&&
                            Math.abs(parseFloat(halo.opacity)-(wide?(lightTheme?.26:.36):home?(lightTheme?.20:.24):(lightTheme?.16:.18)))<.001&&
                            highlight.strokeWidth===(wide?'1.4px':home?'1.2px':'1.25px');
                    });
                    const nodeCopyOk=!home||innerWidth<1440||nodes.every(n=>{
                        const copy=n.querySelector('.constellation-copy'),title=copy.querySelector('strong'),label=copy.querySelector('.micro'),status=copy.querySelector('.constellation-status'),art=n.querySelector('.constellation-art'),text=title.firstChild;
                        if(!text||text.nodeType!==Node.TEXT_NODE)return false;
                        const word=text.data.split(' ')[0],range=document.createRange(),tops=[];
                        for(let i=0;i<word.length;i++){range.setStart(text,i);range.setEnd(text,i+1);tops.push(range.getBoundingClientRect().top);}
                        const arrow=getComputedStyle(n,'::after'),r=box(n),l=box(label),ax=r.right-parseFloat(arrow.right)-parseFloat(arrow.width),ay=r.top+parseFloat(arrow.top);
                        return (n.dataset.component==='endurance'||getComputedStyle(title).fontSize===(n.dataset.component==='arena'?(innerWidth>=1920?'16.5px':innerWidth>=1680?'15.5px':'14.5px'):(innerWidth>=1920?'17px':innerWidth>=1680?'16px':'15px')))&&getComputedStyle(status).fontSize===(innerWidth>=1920?'14px':innerWidth>=1680?'13px':'12px')&&(innerWidth<1920||getComputedStyle(label).fontSize==='21px')&&arrow.fontSize==='18px'&&arrow.width==='18px'&&arrow.height==='18px'&&arrow.pointerEvents==='none'&&
                            inside(copy,n)&&inside(title,copy)&&inside(status,copy)&&box(art).right<=box(copy).left+1&&copy.scrollWidth<=copy.clientWidth+1&&copy.scrollHeight<=copy.clientHeight+1&&Math.max(...tops)-Math.min(...tops)<=1&&
                            (l.right<=ax+1||l.top>=ay+18-1||l.bottom<=ay+1);
                    });
                    const wireAnchorsOk=!home||innerWidth<1440||nodes.every((node,i)=>{
                        const group=field.querySelector('.scene-route-'+node.dataset.component),terminal=box(group.querySelector('circle')),card=box(node),path=group.querySelector('.scene-wire');
                        const x=(terminal.left+terminal.right)/2,y=(terminal.top+terminal.bottom)/2;
                        const gap=i%2===0?x-card.right:card.left-x;
                        const enhanced=CSS.supports('d','path("M0 0 L1 1")')&&CSS.supports('cy','1px');
                        const at=distance=>{const p=path.getPointAtLength(distance);return new DOMPoint(p.x,p.y).matrixTransform(path.getScreenCTM());};
                        const start=at(0),end=at(path.getTotalLength()),lower=card.bottom-y;
                        return gap>=2&&gap<=20&&Math.hypot(start.x-x,start.y-y)<=1&&
                            end.x>=mid.left&&end.x<=mid.right&&end.y>=mid.top&&end.y<=mid.bottom&&
                            (enhanced?(lower>=15&&lower<=32&&Math.abs(start.y-end.y)>=35):Math.abs(y-(card.top+card.bottom)/2)<=16);
                    });
                    const mascot=home?.querySelector('.signal-shortcut-mascot'),mascotImage=mascot?.querySelector('image');
                    const mascotOk=!home||(mascot&&mascotImage?.getAttribute('href')==='portal/maximus-poster.webp'&&mascotImage.getAttribute('clip-path')==='url(#signal-maximus-silhouette)'&&mascot.getAttribute('aria-hidden')==='true'&&mascot.closest('.signal-shortcut').getAttribute('role')==='group'&&(compactMobile?mascot.getClientRects().length===0:inside(mascot,mascot.closest('.signal-shortcut'))));
                    const mascotActions=home?[...home.querySelectorAll('.signal-mascot-actions a')]:[];
                    const mascotActionsOk=!home||(mascotActions.length===2&&mascotActions.map(a=>a.getAttribute('href')).join(',')==='#signal-home-map,#mascot'&&mascotActions.every(a=>document.querySelector(a.getAttribute('href'))&&(compactMobile?a.getClientRects().length===0:inside(a,mascot.closest('.signal-shortcut'))&&box(a).height>=44&&a.scrollWidth<=a.clientWidth+1&&a.scrollHeight<=a.clientHeight+1)));
                    const shortcutArt=home?[...home.querySelectorAll('.signal-shortcut-art')]:[];
                    const shortcutUrl=new URL('portal/signal-room/shortcuts-'+document.documentElement.dataset.theme+'.webp',location.href).href;
                    const shortcutsOk=!home||(shortcutArt.length===3&&shortcutArt.every((e,i)=>(compactMobile?e.getClientRects().length===0:inside(e,e.closest('a'))&&Math.abs(box(e).width-box(e).height)<=1)&&e.getAttribute('aria-hidden')==='true'&&getComputedStyle(e).backgroundImage.includes(shortcutUrl)&&(i===0?['0px','0%'].includes(getComputedStyle(e).backgroundPositionX):getComputedStyle(e).backgroundPositionX===(i*50)+'%')&&getComputedStyle(e).backgroundPositionY==='50%')&&(compactMobile?getComputedStyle(home.querySelector('.signal-home-shortcuts')).display==='none':performance.getEntriesByName(shortcutUrl,'resource').some(e=>e.initiatorType==='css')&&[...home.querySelectorAll('.signal-shortcut')].every(e=>e.scrollWidth<=e.clientWidth+1&&e.scrollHeight<=e.clientHeight+1)));
                    const compositionOk=!home||innerWidth<1200||(mid.width/box(map).width>=.27&&(innerWidth<1840||box(map).width<=1197)&&nodes.every(n=>box(n.querySelector('.constellation-art')).width/box(n).width>=.39)&&box(nodes[0]).width<box(nodes[2]).width&&box(nodes[1]).width<box(nodes[3]).width);
                    const carrierScaleOk=()=>{
                        if(!home||innerWidth<1200)return true;
                        const station=map.querySelector('.constellation-art-endurance'),city=map.querySelector('.constellation-art-zion');
                        const cityNode=city.closest('a'),cityCopy=cityNode.querySelector('.constellation-copy');
                        const wide=innerWidth>=1440,stationNode=station.closest('a'),stationCopy=stationNode.querySelector('.constellation-copy'),avatar=nodes[0].querySelector('.constellation-art');
                        const painted=(el,left,top,bottom)=>{
                            const s=getComputedStyle(el),p=getComputedStyle(el,'::before'),r=box(el),copy=box(el.closest('a').querySelector('.constellation-copy'));
                            const l=r.left+left,t=r.top+top,b=r.bottom-bottom;
                            const intro=box(home.querySelector('.signal-home-intro'));
                            return s.backgroundSize==='0px 0px'&&p.backgroundImage===s.backgroundImage&&p.backgroundSize==='contain'&&p.backgroundRepeat==='no-repeat'&&p.pointerEvents==='none'&&p.position==='absolute'&&p.content==='""'&&
                                parseFloat(p.left)===left&&parseFloat(p.top)===top&&parseFloat(p.bottom)===bottom&&parseFloat(p.right)===0&&
                                l>=intro.right+4&&r.right<=copy.left&&t>=box(map).top&&b<=box(map).bottom&&
                                nodes.filter(n=>n!==el.closest('a')).every(n=>{const q=box(n);return r.right<=q.left||l>=q.right||b<=q.top||t>=q.bottom-1;});
                        };
                        return (wide?painted(station,-24,innerWidth>=1920?-12:-8,-6)&&painted(city,innerWidth>=1920?-42:-36,-12,0):getComputedStyle(station).backgroundSize==='116% auto')&&box(city).height>=(wide?118:108)&&
                            (!wide||(box(station).width/box(stationNode).width>=.45&&box(station).right<=box(stationCopy).left&&inside(stationCopy,stationNode)&&box(avatar).height>=115&&Math.abs(box(nodes[0]).height-125.4375)<=2&&Math.abs(box(cityNode).height-128)<=2))&&
                            box(city).width/box(cityNode).width>=.48&&box(city).right<=box(cityCopy).left&&inside(cityCopy,cityNode);
                    };
                    const rightCarrierScaleOk=()=>{
                        if(!home||innerWidth<1200)return true;
                        const matrixArt=map.querySelector('.constellation-art-matrix');
                        if(innerWidth<1440)return getComputedStyle(matrixArt).backgroundSize==='110% auto';
                        return ['arena','matrix','oasis'].every(id=>{
                            const node=map.querySelector('[data-component='+id+']'),art=node.querySelector('.constellation-art'),copy=node.querySelector('.constellation-copy'),title=copy.querySelector('strong'),text=title.firstChild;
                            if(!text||text.nodeType!==Node.TEXT_NODE)return false;
                            const word=text.data.split(' ')[0],range=document.createRange(),tops=[];
                            for(let i=0;i<word.length;i++){range.setStart(text,i);range.setEnd(text,i+1);tops.push(range.getBoundingClientRect().top);}
                            const s=getComputedStyle(art),p=getComputedStyle(art,'::before'),r=box(art);
                            const rise=innerWidth>=1920?9:innerWidth>=1840?7:4,fall=innerWidth>=1840?7:4,l=r.left-14,t=r.top-rise,b=r.bottom+fall;
                            const terminal=box(field.querySelector('.scene-route-'+id+' circle'));
                            return s.backgroundSize==='0px 0px'&&p.backgroundImage===s.backgroundImage&&p.backgroundPosition===s.backgroundPosition&&p.backgroundSize==='auto 100%'&&p.backgroundRepeat==='no-repeat'&&p.pointerEvents==='none'&&p.position==='absolute'&&p.content==='""'&&
                                parseFloat(p.left)===-14&&parseFloat(p.top)===-rise&&parseFloat(p.bottom)===-fall&&parseFloat(p.right)===0&&
                                l>=mid.right+8&&l>=terminal.right&&r.right<=box(copy).left&&t>=box(map).top&&b<=box(map).bottom&&
                                nodes.filter(n=>n!==node).every(n=>{const q=box(n);return r.right<=q.left||l>=q.right||b<=q.top||t>=q.bottom-1;})&&
                                box(art).width/box(node).width>=.48&&box(art).right<=box(copy).left&&inside(copy,node)&&Math.max(...tops)-Math.min(...tops)<=1;
                        });
                    };
                    const discoverLinks=home?[...home.querySelectorAll('.signal-discover-link')]:[];
                    const discoverOk=!home||(discoverLinks.length===3&&discoverLinks.map(a=>a.getAttribute('href')).join(',')==='#achievements,#feed,#club-events'&&discoverLinks.every(a=>a.getBoundingClientRect().height>=44&&a.scrollWidth<=a.clientWidth+1&&a.scrollHeight<=a.clientHeight+1&&inside(a,home.querySelector('.signal-discover-links'))&&a.querySelector('svg')?.getAttribute('aria-hidden')==='true'&&!!document.querySelector(a.getAttribute('href')))&&((compactDesktop||compactMobile)?getComputedStyle(home.querySelector('.signal-scroll-cue')).display==='none':inside(home.querySelector('.signal-scroll-cue'),home.querySelector('.signal-home-more')))&&home.querySelector('.signal-scroll-cue').getAttribute('href')==='#signal-home-discover'&&!!home.querySelector('.signal-discover-heading a[href="universe/"]'));
                    const values=home?.querySelector('.signal-home-values'),valueItems=values?[...values.querySelectorAll('.signal-value')]:[];
                    const horizonUrl=new URL('portal/signal-room/horizon-'+document.documentElement.dataset.theme+'.webp',location.href).href;
                    const horizonOk=!home||(valueItems.length===3&&valueItems.every(e=>(compactMobile?e.getClientRects().length===0:inside(e,values)&&e.scrollWidth<=e.clientWidth+1&&e.scrollHeight<=e.clientHeight+1)&&e.querySelector('svg')?.getAttribute('aria-hidden')==='true')&&(innerWidth>=1200?getComputedStyle(values,'::before').backgroundImage.includes(horizonUrl)&&getComputedStyle(values,'::before').pointerEvents==='none'&&performance.getEntriesByName(horizonUrl,'resource').some(e=>e.initiatorType==='css')&&valueItems.every(e=>box(e).top>=box(values).top+parseFloat(getComputedStyle(values,'::before').height)):getComputedStyle(values,'::before').backgroundImage==='none'));
                    const mapSurfaceOk=home
                        ? vars.backgroundColor==='rgba(0, 0, 0, 0)'
                        : vars.backgroundColor===(document.documentElement.dataset.theme==='light'?'rgb(234, 230, 217)':'rgb(8, 21, 33)');
                    const framed=home&&innerWidth>=1440;
                    const sceneGlintsOk=(()=>{
                        const glints=field.querySelector('.scene-glints');
                        if(!home)return !glints;
                        if(!glints||field.getAttribute('aria-hidden')!=='true'||field.getAttribute('focusable')!=='false')return false;
                        const s=getComputedStyle(glints),points=[...glints.querySelectorAll('circle')];
                        return points.length===18&&points.every(p=>{const x=p.cx.baseVal.value,y=p.cy.baseVal.value,r=p.r.baseVal.value;return r>=1.2&&r<=2&&x-r>=0&&x+r<=1000&&y-r>=0&&y+r<=520;})&&s.pointerEvents==='none'&&(!framed?s.display==='none':s.display!=='none'&&s.fill===(lightTheme?'rgb(110, 153, 125)':'rgb(132, 230, 244)')&&s.opacity===(lightTheme?'0.46':'0.7')&&(lightTheme?s.filter==='none':s.filter.includes('drop-shadow')));
                    })();
                    const terrainDetailOk=(()=>{
                        const trails=field.querySelector('.scene-signal-trails');
                        if(!home)return !trails;
                        if(!trails)return false;
                        const style=getComputedStyle(trails);
                        if(!framed)return style.display==='none'&&terrainStyle.filter==='none';
                        const paths=[...trails.querySelectorAll('path')],bounds=trails.getBBox();
                        return paths.length===3&&paths.every(p=>(p.getAttribute('d').match(/M/g)||[]).length===4)&&
                            bounds.x>=0&&bounds.y>=0&&bounds.x+bounds.width<=1000&&bounds.y+bounds.height<=520&&
                            style.display!=='none'&&style.pointerEvents==='none'&&getComputedStyle(field).pointerEvents==='none'&&
                            style.fill===(lightTheme?'rgb(148, 190, 0)':'rgb(181, 255, 61)')&&
                            terrainStyle.filter===(lightTheme?'saturate(1.1)':'saturate(1.13) brightness(1.1)');
                    })();
                    const sceneSurfaceOk=!home||innerWidth<1200||(nodes.filter(n=>n.dataset.component!=='maximus').every(n=>{const s=getComputedStyle(n);if(framed){const f=getComputedStyle(n,'::before');return s.backgroundColor==='rgba(0, 0, 0, 0)'&&s.backgroundImage==='none'&&f.backgroundImage.startsWith('linear-gradient')&&f.pointerEvents==='none'&&parseFloat(f.top)===10&&parseFloat(f.bottom)===10;}return s.backgroundColor==='rgba(0, 0, 0, 0)'&&s.backgroundImage.startsWith('linear-gradient')})&&getComputedStyle(core.querySelector('.constellation-core-mark'),'::after').pointerEvents==='none');
                    const atmosphereOk=!home||innerWidth<1200||(nodes.every(n=>getComputedStyle(n,framed?'::before':null).boxShadow!=='none')&&getComputedStyle(core.querySelector('.constellation-core-mark'),'::before').backgroundImage.includes('linear-gradient')&&(innerWidth<1440||[...home.querySelectorAll('.signal-shortcut')].every(e=>box(e).height>=144&&(e.getAttribute('role')==='group'?mascotActionsOk:inside(e.querySelector('.signal-shortcut-arrow'),e)))));
                    const staggerOk=!framed||(box(nodes[2]).width-box(nodes[0]).width>=30&&box(nodes[2]).width-box(nodes[4]).width>=30&&parseFloat(getComputedStyle(nodes[2],'::before').left)>0&&parseFloat(getComputedStyle(nodes[4],'::before').left)>0&&box(home.querySelector('.signal-shortcut:last-child')).width>box(home.querySelector('.signal-shortcut:first-child')).width&&box(home.querySelector('.signal-shortcut:last-child')).height>=164);
                    const intro=home?.querySelector('.signal-home-intro'),actions=intro?[...intro.querySelectorAll('.actions a')]:[];
                    const introFitOk=!framed||(()=>{
                        const h=intro.querySelector('h1'),word=h.querySelector('span'),range=document.createRange();
                        range.selectNodeContents(h.firstChild);
                        const lines=[...range.getClientRects()].filter(r=>r.width>0);
                        const shortcuts=home.querySelector('.signal-home-shortcuts'),fullHD=innerWidth>=1920;
                        const target=getComputedStyle(actions[1],'::before'),iconSize=fullHD?24:20,headingSize=fullHD?44:innerWidth>=1840?40:37;
                        return lines.length===2&&box(word).top>=lines[1].bottom-2&&
                            actions.length===2&&Math.abs(box(actions[0]).top-box(actions[1]).top)<=1&&
                            parseFloat(getComputedStyle(h).fontSize)===headingSize&&inside(h,intro)&&Math.abs(box(h).height-3*headingSize*1.04)<=2&&
                            (!fullHD||(box(intro).height<=box(map).height+1&&box(intro).height>=box(map).height-12))&&
                            box(actions[0]).width/box(actions[1]).width>=1.12&&
                            actions.every(a=>parseFloat(getComputedStyle(a).fontSize)===(fullHD?15:13.5))&&
                            (!fullHD||(target.content==='""'&&parseFloat(target.width)===16&&parseFloat(target.height)===16&&target.pointerEvents==='none'&&target.backgroundImage.includes('radial-gradient(')))&&
                            parseFloat(getComputedStyle(intro.querySelector('.signal-home-lead')).fontSize)===(fullHD?18:innerWidth>=1840?17:16)&&inside(intro.querySelector('.signal-home-lead'),intro)&&
                            valueItems.every(e=>{const icon=e.querySelector('svg'),title=e.querySelector('strong'),desc=e.querySelector('small'),copy=e.querySelector('span');return box(icon).width===iconSize&&box(icon).height===iconSize&&inside(e,values)&&inside(icon,e)&&inside(copy,e)&&inside(title,copy)&&inside(desc,copy)&&box(icon).right<=box(copy).left&&parseFloat(getComputedStyle(title).fontSize)===(fullHD?14:12)&&parseFloat(getComputedStyle(desc).fontSize)===(fullHD?13:11.5)&&copy.scrollWidth<=copy.clientWidth+1&&copy.scrollHeight<=copy.clientHeight+1;})&&
                            getComputedStyle(actions[0]).backgroundColor==='rgb(199, 248, 0)'&&
                            actions.every(a=>inside(a,intro)&&box(a).height>=48&&a.scrollWidth<=a.clientWidth+1&&a.scrollHeight<=a.clientHeight+1)&&
                            box(shortcuts).top-box(map).bottom>=12&&box(shortcuts).top-box(map).bottom<=36;
                    })();
                    const hierarchyOk=!framed||(
                        shortcutArt.every(e=>{const a=e.closest('a'),copy=a.children[1],arrow=a.querySelector('.signal-shortcut-arrow');
                            const title=copy.querySelector('strong'),desc=copy.lastElementChild;
                            return box(e).width/box(a).width>=.38&&box(e).right<=box(copy).left&&inside(copy,a)&&inside(title,copy)&&inside(desc,copy)&&copy.scrollWidth<=copy.clientWidth+1&&box(desc).bottom<=box(arrow).top+1&&
                                (innerWidth<1680||(getComputedStyle(title).fontSize===(innerWidth>=1920?'23px':'21px')&&getComputedStyle(desc).fontSize===(innerWidth>=1920?'15px':'14px')));})&&
                        [...document.querySelectorAll('.portal-header .nav a')].every(a=>parseFloat(getComputedStyle(a).fontSize)>=15&&a.scrollWidth<=a.clientWidth+1&&a.scrollHeight<=a.clientHeight+1)&&
                        nodes.every(n=>parseFloat(getComputedStyle(n.querySelector('.constellation-copy .micro')).fontSize)>=17));
                    const headerAlignOk=!framed||(()=>{
                        const toolbar=document.querySelector('.portal-header .top-inner'),logo=toolbar?.querySelector('.wordmark'),nav=toolbar?.querySelector('.nav'),tools=toolbar?.querySelector('.top-tools');
                        if(!toolbar||!logo||!nav||!tools)return false;
                        const t=box(toolbar),h=box(home),l=box(logo),n=box(nav),u=box(tools),links=[...nav.querySelectorAll('a')],controls=[...tools.querySelectorAll('button,a')];
                        return Math.abs(t.left-h.left)<=1&&Math.abs(t.right-h.right)<=1&&Math.abs(t.width-contentWidth)<=1&&
                            Math.abs(l.left-h.left)<=1&&Math.abs(u.right-h.right)<=1&&l.right<=n.left+1&&n.right<=u.left+1&&
                            inside(logo,toolbar)&&inside(nav,toolbar)&&inside(tools,toolbar)&&
                            links.map(a=>a.getAttribute('href')).join(',')==='#constellation,#research,#feed,#library,#practice,#projects,#community,#mascot'&&
                            controls.length===2&&controls[0].id==='theme-toggle'&&controls[1].getAttribute('href')==='https://github.com/TalonSQU/21percent'&&
                            [...links,logo,...controls].every(e=>inside(e,toolbar)&&box(e).height>=44&&e.scrollWidth<=e.clientWidth+1&&e.scrollHeight<=e.clientHeight+1)&&
                            links.every((e,i)=>inside(e,nav)&&(i===0||box(links[i-1]).right<=box(e).left+1));
                    })();
                    const lowerRhythmOk=!framed||(()=>{
                        const cards=shortcutArt.map(e=>e.closest('a')),light=document.documentElement.dataset.theme==='light';
                        const rims=light?['rgb(166, 161, 156)','rgb(160, 177, 182)','rgb(181, 166, 160)']:['rgb(101, 93, 156)','rgb(59, 138, 155)','rgb(104, 90, 136)'];
                        const cue=home.querySelector('.signal-scroll-cue'),heading=home.querySelector('.signal-discover-heading'),h=heading.querySelector('h2'),mark=getComputedStyle(heading.querySelector('.eyebrow a'),'::before');
                        return cards.length===3&&cards.every((a,i)=>{
                            const art=shortcutArt[i],arrow=a.querySelector('.signal-shortcut-arrow'),s=getComputedStyle(a);
                            return box(a).height>=144&&box(a).height<=151+contentExtra*.12&&box(art).width>=132&&
                                parseFloat(s.paddingTop)===7&&s.borderTopColor===rims[i]&&box(arrow).width===28&&box(arrow).height===28&&inside(arrow,a);
                        })&&(compactDesktop?getComputedStyle(cue).display==='none':Math.abs(box(cue).width-Math.min(1280,box(home).width))<=1&&parseFloat(getComputedStyle(cue).fontSize)===(innerWidth>=1920?16:14)&&['::before','::after'].every(side=>{const line=getComputedStyle(cue,side);return line.backgroundImage.startsWith('linear-gradient(')&&parseFloat(line.opacity)===.85&&parseFloat(line.height)===1;})&&Math.abs((box(cue).left+box(cue).right-box(home).left-box(home).right)/2)<=1)&&
                            parseFloat(getComputedStyle(h).fontSize)===(innerWidth>=1920?35:32)&&inside(h,heading)&&box(h).height<=36&&parseFloat(mark.width)===8;
                    })();
                    const coreLightOk=!framed||(()=>{
                        const mark=core.querySelector('.constellation-core-mark'),r=box(mark),top=getComputedStyle(mark,'::before'),reflection=getComputedStyle(mark,'::after'),light=document.documentElement.dataset.theme==='light';
                        const scale=innerWidth>=1840?1.025:1;
                        const height=parseFloat(reflection.height),bottom=r.bottom-parseFloat(reflection.bottom)*scale;
                        return top.backgroundImage.includes('18px 45px')&&top.backgroundSize.includes('4px 84px')&&
                            reflection.backgroundImage.includes(light?'rgba(233, 245, 81,':'rgba(229, 255, 129,')&&
                            reflection.backgroundImage.split('linear-gradient(').length===4&&
                            reflection.backgroundSize.includes('6px 76%')&&reflection.backgroundSize.includes(light?'4px 60%':'3px 60%')&&(reflection.backgroundImage.endsWith('rgba(0, 0, 0, 0) 62%)')||reflection.backgroundImage.endsWith('transparent 62%)'))&&
                            top.pointerEvents==='none'&&reflection.pointerEvents==='none'&&reflection.zIndex==='-1'&&reflection.position==='absolute'&&
                            parseFloat(reflection.left)===0&&parseFloat(reflection.right)===0&&Math.abs(height-80)<=1&&
                            bottom<=box(home.querySelector('.signal-home-shortcuts')).top-4&&bottom-height*scale>=r.bottom-81&&
                            r.left>=box(nodes[0]).right&&r.right<=box(nodes[1]).left;
                    })();
                    const mascotFinishOk=!framed||(()=>{
                        const panel=mascot.closest('.signal-shortcut'),bubble=panel.querySelector(':scope > span:nth-child(2) > span:not(.signal-mascot-actions)'),tip=getComputedStyle(bubble,'::before'),ellipse=mascot.querySelector('ellipse'),es=getComputedStyle(ellipse),light=document.documentElement.dataset.theme==='light';
                        const r=box(bubble),a=box(mascot);
                        const fullHD=innerWidth>=1920,title=panel.querySelector('strong');
                        return box(mascot).height===(fullHD?160:142)&&(!fullHD||(box(panel).height>=188&&box(panel).height<=190&&shortcutArt.every(art=>box(panel).height>=box(art.closest('a')).height+7)))&&inside(mascot,panel)&&inside(bubble,panel)&&inside(title,panel)&&
                            (!fullHD||(getComputedStyle(title).fontSize==='22px'&&getComputedStyle(bubble).fontSize==='15px'&&mascotActions.every(link=>getComputedStyle(link).fontSize==='13px')))&&
                            r.left-a.right>=6&&r.left-7>=a.right-1&&
                            es.stroke===(light?'rgb(156, 183, 0)':'rgb(212, 255, 53)')&&es.strokeWidth==='6px'&&es.fill!=='none'&&es.opacity==='0.95'&&es.filter.includes('drop-shadow')&&
                            getComputedStyle(mascot).backgroundImage.includes('42px 12px')&&
                            getComputedStyle(bubble).borderTopLeftRadius==='12px'&&tip.content==='""'&&tip.position==='absolute'&&tip.pointerEvents==='none'&&parseFloat(tip.left)===-5&&
                            mascotActions.every(link=>getComputedStyle(link).borderTopLeftRadius==='24px'&&box(link).height>=44&&inside(link,panel));
                    })();
                    const discoverFinishOk=!framed||(()=>{
                        const section=home.querySelector('.signal-discover'),line=getComputedStyle(section,'::before'),r=box(section),cue=box(home.querySelector('.signal-scroll-cue'));
                        return line.pointerEvents==='none'&&line.position==='absolute'&&parseFloat(line.top)===-9&&parseFloat(line.height)===1&&r.top-9>=cue.bottom&&
                            discoverLinks.every(a=>{
                                const icon=a.querySelector('svg'),arrow=a.querySelector('.signal-discover-arrow'),copy=a.children[1];
                                const fullHD=innerWidth>=1920,size=fullHD?42:38,title=copy.querySelector('strong'),description=copy.querySelector('span');
                                return box(icon).width===size&&box(icon).height===size&&getComputedStyle(icon).strokeWidth==='1.9px'&&
                                    parseFloat(getComputedStyle(title).fontSize)===(fullHD?18:16)&&parseFloat(getComputedStyle(description).fontSize)===(fullHD?14:12)&&
                                    inside(title,copy)&&inside(description,copy)&&copy.scrollWidth<=copy.clientWidth+1&&copy.scrollHeight<=copy.clientHeight+1&&
                                    parseFloat(getComputedStyle(arrow).fontSize)===(fullHD?24:22)&&inside(icon,a)&&inside(arrow,a)&&inside(copy,a)&&
                                    box(icon).right<=box(copy).left&&box(copy).right<=box(arrow).left&&box(a).height>=64&&box(a).height<=66;
                            });
                    })();
                    const finishOk=!framed||(()=>{
                        const avatar=nodes[0].querySelector('.constellation-art'),avatarStyle=getComputedStyle(avatar),
                            beam=getComputedStyle(core.querySelector('.constellation-core-mark'),'::before'),
                            panorama=getComputedStyle(home,'::after');
                        return avatarStyle.clipPath.startsWith('polygon(')&&avatarStyle.maskImage.startsWith('linear-gradient(')&&
                            avatar.getAttribute('src')==='portal/maximus-icon.webp'&&
                            beam.backgroundSize.includes('4px 84px')&&beam.pointerEvents==='none'&&
                            Math.abs(parseFloat(panorama.height)-panoramaHeight)<=.1&&
                            Math.abs(parseFloat(getComputedStyle(home.querySelector('.signal-home-values'),'::before').left)+viewportBleed)<=.1&&
                            ((!compactDesktop&&innerWidth<1920)||Math.abs(parseFloat(getComputedStyle(home).paddingBottom)-panoramaHeight-8)<=.1)&&
                            box(home).bottom<=1005+panoramaHeight-140;
                    })();
                    const mediumCanvasOk=!home||innerWidth<1200||innerWidth>=1440||(()=>{
                        const h=box(home),m=box(home.parentElement),surface=getComputedStyle(home),fill=getComputedStyle(home,'::before'),panorama=getComputedStyle(home,'::after'),horizon=getComputedStyle(home.querySelector('.signal-home-values'),'::before'),viewport=document.documentElement.clientWidth;
                        const palette=document.documentElement.dataset.theme==='light'?'rgb(240, 237, 227)':'rgb(6, 22, 33)';
                        const extendsToEdges=s=>Math.abs(parseFloat(s.left)+mediumBleed)<=.1&&Math.abs(parseFloat(s.right)+mediumBleed)<=.1&&h.left-mediumBleed>=-1&&h.left-mediumBleed<=17&&h.right+mediumBleed<=viewport+1&&viewport-h.right-mediumBleed<=17;
                        return Math.abs(h.width-m.width)<=1&&Math.abs(h.left-m.left)<=1&&surface.backgroundColor===palette&&surface.backgroundImage==='none'&&
                            surface.borderTopLeftRadius==='0px'&&surface.borderBottomRightRadius==='0px'&&surface.borderBottomColor==='rgba(0, 0, 0, 0)'&&
                            fill.backgroundImage.startsWith('radial-gradient(')&&fill.boxShadow!=='none'&&fill.clipPath.startsWith('inset(')&&fill.pointerEvents==='none'&&extendsToEdges(fill)&&extendsToEdges(panorama)&&fade(panorama)&&
                            Math.abs(parseFloat(horizon.left)+mediumBleed)<=.1&&horizon.pointerEvents==='none'&&fade(horizon)&&
                            box(map).right-parseFloat(terrainStyle.right)<=viewport+1&&viewport-box(map).right+parseFloat(terrainStyle.right)<=17&&document.documentElement.scrollWidth<=viewport+1;
                    })();
                    const bleedOk=!framed||(()=>{
                        const h=box(home),m=box(home.parentElement),fill=getComputedStyle(home,'::before'),panorama=getComputedStyle(home,'::after');
                        const light=document.documentElement.dataset.theme==='light', color=light?'#f3f1ef':'#00111b', surface=getComputedStyle(home);
                        return Math.abs(h.width-m.width-24-contentExtra)<=1&&Math.abs(h.left-m.left+12+contentExtra/2)<=1&&Math.abs(h.width-contentWidth)<=1&&
                            h.left>=36&&h.right+36<=document.documentElement.clientWidth+1&&
                            document.documentElement.scrollWidth<=document.documentElement.clientWidth+1&&
                            box(map).right-parseFloat(terrainStyle.right)<=document.documentElement.clientWidth+1&&
                            fill.getPropertyValue('--scene-bleed-fill').trim().toLowerCase()===color&&
                            surface.backgroundColor===(light?'rgb(243, 241, 239)':'rgb(0, 17, 27)')&&surface.borderBottomColor==='rgba(0, 0, 0, 0)'&&surface.borderRadius==='0px'&&
                            surface.getPropertyValue('--scene-panel').trim().toLowerCase()===(light?'#f5f1ef':'#102633')&&
                            surface.getPropertyValue('--scene-card-start').trim().toLowerCase()===(light?'#ece9e7':'#081b28')&&
                            fill.boxShadow!=='none'&&fill.clipPath.startsWith('inset(')&&fill.pointerEvents==='none'&&surface.backgroundImage==='none'&&fill.backgroundImage.startsWith('radial-gradient(')&&
                            Math.abs(parseFloat(fill.left)+viewportBleed)<=.1&&Math.abs(parseFloat(fill.right)+viewportBleed)<=.1&&h.left-viewportBleed>=-1&&h.right+viewportBleed<=document.documentElement.clientWidth+1&&
                            (innerWidth>1976||h.width+2*panoramaBleed>=document.documentElement.clientWidth-17)&&
                            Math.abs(parseFloat(panorama.left)+panoramaBleed)<=.1&&Math.abs(parseFloat(panorama.right)+panoramaBleed)<=.1&&h.left-panoramaBleed>=-1&&h.right+panoramaBleed<=document.documentElement.clientWidth+1&&fade(panorama);
                    })();
                    const materialOk=!framed||(()=>{
                        const light=document.documentElement.dataset.theme==='light';
                        const max=getComputedStyle(nodes[0],'::before');
                        const atmosphere=getComputedStyle(home).getPropertyValue('--scene-atmosphere').toLowerCase();
                        const panels=[...home.querySelectorAll('.signal-shortcut,.signal-discover-link')];
                        return atmosphere.includes(light?'#d9e5d464':'#0b263a80')&&atmosphere.includes(light?'#cee2e860':'#06435644')&&max.borderTopColor===(light?'rgb(169, 198, 0)':'rgb(199, 248, 0)')&&
                            nodes.every(n=>getComputedStyle(n,'::before').boxShadow.includes('inset'))&&
                            panels.every(p=>getComputedStyle(p).boxShadow.includes('inset'))&&
                            panels.length===7;
                    })();
                    const landscapeIntegrationOk=!framed||nodes.filter(n=>n.dataset.component!=='maximus').every(n=>{
                        const p=getComputedStyle(n,'::before');
                        return n.matches(':hover,:focus-visible')||(p.borderLeftColor==='rgba(0, 0, 0, 0)'&&p.backgroundImage.startsWith('linear-gradient(')&&p.backgroundImage.includes('rgba(0, 0, 0, 0) 0%')&&p.backgroundImage.includes('47%')&&p.pointerEvents==='none');
                    });
                    const panoramaAspectOk=!framed||(()=>{
                        const p=getComputedStyle(home,'::after');
                        return lightTheme?p.backgroundSize===(compactDesktop?'100% auto':'100% 100%')&&fade(p)&&p.maskImage.includes('rgb(0, 0, 0) 12px')&&p.maskImage.includes('calc(100% - 12px)'):p.backgroundSize==='auto 100%'&&p.backgroundPosition==='0% 100%'&&fade(p)&&p.maskImage.includes('rgb(0, 0, 0) 20px')&&p.maskImage.includes('72px')&&p.filter==='brightness(1.35) saturate(1.15)';
                    })();
                    const edgeOk=!home||(()=>{
                        const more=home.querySelector('.signal-home-more'),p=getComputedStyle(more,'::before');
                        if(!framed)return p.backgroundImage==='none';
                        if(compactDesktop)return p.opacity==='0'&&p.pointerEvents==='none'&&p.backgroundImage.includes('edge-'+document.documentElement.dataset.theme+'.webp');
                        const r=box(more),w=parseFloat(p.width),h=parseFloat(p.height),right=r.right-parseFloat(p.right),top=r.top+parseFloat(p.top);
                        const shortcuts=[...home.querySelectorAll('.signal-shortcut')].map(box),lastRight=Math.max(...shortcuts.map(e=>e.right));
                        const url=new URL('portal/signal-room/edge-'+document.documentElement.dataset.theme+'.webp',location.href).href;
                        return p.backgroundImage.includes(url)&&performance.getEntriesByName(url,'resource').some(e=>e.initiatorType==='css')&&
                            p.pointerEvents==='none'&&p.position==='absolute'&&p.zIndex==='-1'&&getComputedStyle(more).isolation==='isolate'&&
                            w===134&&h===74&&Math.abs(parseFloat(p.right)+localBleed)<=.1&&fade(p)&&p.maskImage.includes('rgb(0, 0, 0) 10px')&&p.maskImage.includes('calc(100% - 12px)')&&right<=document.documentElement.clientWidth+1&&right-w>=r.left&&
                            Math.abs(r.right-lastRight)<=1&&right>=lastRight-1&&right-lastRight<=localBleed+1&&lastRight-(right-w)>=w-48-1&&
                            top>=Math.max(...shortcuts.map(e=>e.bottom))-1&&
                            top+h<=Math.min(...discoverLinks.map(e=>box(e).top))+1;
                    })();
                    const edgeFadeOk=!home||compactMobile||innerWidth<769||(()=>{
                        const panorama=getComputedStyle(home,'::after');
                        if(!fade(panorama)||panorama.pointerEvents!=='none')return false;
                        if(innerWidth<1200)return true;
                        const horizon=getComputedStyle(values,'::before');
                        const r=box(values),left=r.left+parseFloat(horizon.left);
                        const anchored=!framed||(left>=-1&&left<=17&&Math.abs(parseFloat(horizon.left)+viewportBleed)<=.1&&Math.abs(parseFloat(horizon.width)-r.width-viewportBleed)<=1&&
                            (Math.abs(viewportBleed-localBleed)<=.1?horizon.backgroundSize==='100% auto'||horizon.backgroundSize==='calc(100% + 0px) auto':horizon.backgroundSize.startsWith('calc(')&&horizon.backgroundSize.includes('100%')&&horizon.backgroundSize.includes((viewportBleed-localBleed)+'px')));
                        return anchored&&fade(terrainStyle)&&fade(horizon)&&(!framed||(horizon.maskImage.includes('rgb(0, 0, 0) 12px')&&horizon.maskImage.includes('calc(100% - 20px)')))&&horizon.maskImage.split('linear-gradient(').length===3&&horizon.maskComposite.split(',')[0].trim()==='intersect'&&horizon.pointerEvents==='none';
                    })();
                    const compactOk=!home||innerWidth<1440||box(map).height<465;
                    const rhythmOk=!framed||(()=>{
                        const column=indices=>indices.map(i=>box(nodes[i]));
                        const fits=rects=>rects.slice(1).every((r,i)=>{
                            const prev=rects[i],step=(r.top+r.bottom-prev.top-prev.bottom)/2;
                            return r.top>=prev.bottom-1&&step>=125&&step<=140;
                        });
                        return box(map).height>=400&&box(map).height<=425&&
                            Math.abs(mid.width-(innerWidth>=1840?328:320))<=1&&Math.abs(mid.height-(innerWidth>=1840?410:400))<=1&&
                            inside(core.querySelector('.constellation-core-mark'),map)&&inside(coreArt,map)&&
                            fits(column([0,2,4]))&&fits(column([1,3,5]));
                    })();
                    const enduranceTitleOk=()=>{
                        if(!home||innerWidth<1200)return true;
                        const title=map.querySelector('[data-component=endurance] .constellation-copy strong'),text=title?.firstChild;
                        if(!text||text.nodeType!==Node.TEXT_NODE)return false;
                        const word='Исследовательская';
                        if(!text.data.startsWith(word+' '))return false;
                        const range=document.createRange(),tops=[];
                        for(let i=0;i<word.length;i++){
                            range.setStart(text,i);range.setEnd(text,i+1);
                            tops.push(range.getBoundingClientRect().top);
                        }
                        return Math.max(...tops)-Math.min(...tops)<=1;
                    };
                    const mobileLayoutOk=!compactMobile||(()=>{
                        const visible=e=>e&&e.getClientRects().length>0,nav=document.querySelector('.portal-header .nav');
                        const links=[...document.querySelectorAll('.portal-header a,#constellation a,.footer a')].filter(visible);
                        const hrefs=new Set(links.map(a=>a.getAttribute('href')));
                        const required=['#research','#feed','#library','#practice','#projects','#community','#mascot','universe/#component-arena','universe/#component-zion','oasis/','universe/','#achievements','#club-events','#main'];
                        const hidden=[...home.querySelectorAll('.signal-home-shortcuts a,.signal-home-intro .actions a,.signal-scroll-cue'),...nav.querySelectorAll('a')].filter(a=>!visible(a));
                        const navShown=[...nav.querySelectorAll('a')].filter(visible).map(a=>a.getAttribute('href'));
                        const duplicate=hidden.every(a=>{const h=a.getAttribute('href');return !visible(a)&&(hrefs.has(h)||(h==='#constellation'&&hrefs.has('#main'))||(['#signal-home-map','#signal-home-discover'].includes(h)&&visible(document.querySelector(h))));});
                        const cards=[...nodes,core],rects=cards.map(box),columns=compactLandscape?4:innerWidth>=600?3:2;
                        const overlap=(a,b)=>Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1;
                        return required.every(h=>hrefs.has(h))&&duplicate&&navShown.join(',')==='#feed,#library,#projects,#community'&&getComputedStyle(nav).gridTemplateColumns.split(' ').length===4&&
                            getComputedStyle(map).gridTemplateColumns.split(' ').length===columns&&
                            (!compactLandscape||getComputedStyle(core).gridColumnStart==='1'&&getComputedStyle(core).gridRowStart==='1'&&box(core).height>box(nodes[0]).height)&&
                            rects.every((r,i)=>rects.slice(i+1).every(s=>!overlap(r,s)))&&
                            nodes.every(n=>{const copy=n.querySelector('.constellation-copy');const art=n.querySelector('.constellation-art'),labels=[...copy.children];return box(n).height>=44&&box(n).width>=44&&inside(copy,n)&&copy.scrollWidth<=copy.clientWidth+1&&copy.scrollHeight<=copy.clientHeight+1&&labels.every(e=>inside(e,n)&&!overlap(box(e),box(art)));})&&
                            links.every(a=>box(a).height>=44&&box(a).width>=44&&a.scrollWidth<=a.clientWidth+1&&a.scrollHeight<=a.clientHeight+1)&&
                            getComputedStyle(home.querySelector('.signal-home-values')).display==='none'&&
                            home.querySelector('h1').getClientRects().length>0&&home.querySelector('.signal-home-lead').getClientRects().length>0;
                    })();
                    const checks={mobileLayoutOk,sceneGlintsOk,panoramaAspectOk,landscapeIntegrationOk,mediumCanvasOk,terrainContinuityOk,headerAlignOk,discoverFinishOk,mascotFinishOk,terrainDetailOk,coreLightOk,lowerRhythmOk,edgeOk,edgeFadeOk,materialOk,rhythmOk,bleedOk,mascotActionsOk,finishOk,hierarchyOk,introFitOk,staggerOk,atmosphereOk,mascotOk,wireAnchorsOk,mapSurfaceOk,sceneSurfaceOk,enduranceTitleOk:enduranceTitleOk(),horizonOk,compactOk,discoverOk,shortcutsOk,compositionOk,carrierScaleOk:carrierScaleOk(),rightCarrierScaleOk:rightCarrierScaleOk(),panoramaOk,lightWires,wirePaletteOk,wireDepthOk,nodeCopyOk,terrainOk};
                    window.__sceneGeometryFailures=Object.entries(checks).filter(([,ok])=>!ok).map(([name])=>name);
                    return Object.values(checks).every(Boolean)&&field?.querySelectorAll('.scene-wire').length===6&&field.getAttribute('aria-hidden')==='true'&&layoutOk&&openingOk&&nodes.length===6&&art.length===7&&art.every(i=>{const loaded=i.tagName==='IMG'?i.complete&&i.naturalWidth>0&&i.naturalHeight>0:(()=>{const id=i.closest('[data-component]')?.dataset.component;if(!['endurance','zion','arena','matrix','oasis'].includes(id))return false;const name=id+'-'+document.documentElement.dataset.theme+'.webp';const url=new URL((home?'portal/':'../portal/')+'signal-room/'+name,location.href).href;return i.classList.contains('constellation-art-'+id)&&i.getAttribute('aria-hidden')==='true'&&getComputedStyle(i).backgroundImage.includes(url)&&performance.getEntriesByName(url,'resource').some(e=>e.initiatorType==='css')})();return loaded&&inside(i,i.closest('.constellation-node,.constellation-core-mark'))})&&
                        inside(core,map)&&nodes.every(n=>inside(n,map)&&n.scrollWidth<=n.clientWidth+1&&n.scrollHeight<=n.clientHeight+1&&n.getAttribute('href')===(home?targets[n.dataset.component]:'#component-'+n.dataset.component))&&
                        document.documentElement.scrollWidth<=innerWidth+1&&contrast('--scene-text','--scene-panel')>=4.5&&contrast('--scene-muted','--scene-panel')>=4.5&&
                        contrast('--scene-text','--scene-bg')>=4.5&&contrast('--scene-muted','--scene-bg')>=4.5&&
                        (document.documentElement.dataset.theme!=='light'||vars.getPropertyValue('--scene-bg').trim()==='#EAE6D9');
                })()"""
                # Resource Timing can report zero decoded bytes on a 304/cache hit.
                # Require the actual CSS request and independently decode its selected URL.
                themed_art_decoded = """(async()=>{
                    const theme=document.documentElement.dataset.theme;
                    for(const [id,w,h] of [['endurance',192,144],['zion',168,160],['arena',216,140],['matrix',216,132],['oasis',260,145]]){
                        const art=document.querySelector('.constellation-art-'+id);
                        if(!art)return false;
                        const home=art.closest('.signal-home');
                        const url=new URL((home?'portal/':'../portal/')+'signal-room/'+id+'-'+theme+'.webp',location.href).href;
                        if(!getComputedStyle(art).backgroundImage.includes(url)||
                           !performance.getEntriesByName(url,'resource').some(e=>e.initiatorType==='css'))return false;
                        const img=new Image();img.src=url;
                        try{await img.decode();}catch{return false;}
                        if(img.naturalWidth!==w||img.naturalHeight!==h)return false;
                    }
                    return true;
                })()"""
                terrain_decoded = """(async()=>{
                    const field=document.querySelector('.scene-field'),theme=document.documentElement.dataset.theme,home=field?.closest('.signal-home');
                    if(!field||innerWidth<769)return false;
                    const url=new URL((home?'portal/':'../portal/')+'signal-room/environment-'+theme+'.webp',location.href).href;
                    const layer=home&&innerWidth>=1200?getComputedStyle(field.closest('.constellation-map'),'::before'):getComputedStyle(field);
                    if(!layer.backgroundImage.includes(url)||!performance.getEntriesByName(url,'resource').some(e=>e.initiatorType==='css'))return false;
                    const img=new Image();img.src=url;
                    try{await img.decode();}catch{return false;}
                    return img.naturalWidth===566&&img.naturalHeight===480;
                })()"""
                panorama_decoded = """(async()=>{
                    const home=document.querySelector('.signal-home'),theme=document.documentElement.dataset.theme;
                    if(!home||innerWidth<769)return false;
                    const url=new URL('portal/signal-room/panorama-'+theme+'.webp',location.href).href;
                    if(!getComputedStyle(home,'::after').backgroundImage.includes(url)||!performance.getEntriesByName(url,'resource').some(e=>e.initiatorType==='css'))return false;
                    const img=new Image();img.src=url;
                    try{await img.decode();}catch{return false;}
                    return img.naturalWidth===1446&&img.naturalHeight===182;
                })()"""
                shortcuts_decoded = """(async()=>{
                    const art=document.querySelector('.signal-shortcut-art'),theme=document.documentElement.dataset.theme;
                    if(!art)return false;
                    const url=new URL('portal/signal-room/shortcuts-'+theme+'.webp',location.href).href;
                    if(!getComputedStyle(art).backgroundImage.includes(url)||!performance.getEntriesByName(url,'resource').some(e=>e.initiatorType==='css'))return false;
                    const img=new Image();img.src=url;
                    try{await img.decode();}catch{return false;}
                    const mascot=document.querySelector('.signal-shortcut-mascot image'),poster=new Image();
                    if(!mascot)return false;
                    poster.src=mascot.getAttribute('href');
                    try{await poster.decode();}catch{return false;}
                    return img.naturalWidth===432&&img.naturalHeight===144&&poster.naturalWidth===704&&poster.naturalHeight===883;
                })()"""
                horizon_decoded = """(async()=>{
                    const values=document.querySelector('.signal-home-values'),theme=document.documentElement.dataset.theme;
                    if(!values||innerWidth<1200)return false;
                    const url=new URL('portal/signal-room/horizon-'+theme+'.webp',location.href).href;
                    if(!getComputedStyle(values,'::before').backgroundImage.includes(url)||!performance.getEntriesByName(url,'resource').some(e=>e.initiatorType==='css'))return false;
                    const img=new Image();img.src=url;
                    try{await img.decode();}catch{return false;}
                    return img.naturalWidth===350&&img.naturalHeight===80;
                })()"""
                edge_decoded = """(async()=>{
                    const more=document.querySelector('.signal-home-more'),theme=document.documentElement.dataset.theme;
                    if(!more||innerWidth<1440)return false;
                    const url=new URL('portal/signal-room/edge-'+theme+'.webp',location.href).href;
                    if(!getComputedStyle(more,'::before').backgroundImage.includes(url)||!performance.getEntriesByName(url,'resource').some(e=>e.initiatorType==='css'))return false;
                    const img=new Image();img.src=url;
                    try{await img.decode();}catch{return false;}
                    return img.naturalWidth===142&&img.naturalHeight===79;
                })()"""
                for theme in ("light", "dark"):
                    dev.evaluate("localStorage.setItem('21percent.theme',"+json.dumps(theme)+"); true")
                    dev.call("Page.navigate", url=url+"universe/?scene="+theme)
                    wait_for("document.body?.dataset.universeReady==='true' && document.documentElement.dataset.theme==="+json.dumps(theme), "S2 theme "+theme)
                    wait_for(themed_art_decoded, "universe themed art decode "+theme)
                    for width in (320,390,768,1024,1440):
                        dev.call("Emulation.setDeviceMetricsOverride",width=width,height=900,deviceScaleFactor=1,mobile=False)
                        wait_for("innerWidth==="+str(width)+" && "+scene_geometry,"S2 art, contrast and geometry "+theme+" "+str(width))
                    wait_for(terrain_decoded, "universe terrain decode "+theme)
                dev.call("Emulation.clearDeviceMetricsOverride")
                dev.evaluate("localStorage.removeItem('21percent.theme'); true")
                print("PASS: SIGNAL ROOM S2 seven loaded art resources, contrast and geometry in both themes at five widths",flush=True)
                for theme in ("light", "dark"):
                    dev.evaluate("localStorage.setItem('21percent.theme',"+json.dumps(theme)+"); true")
                    open_theme(theme)
                    dev.call("Emulation.setDeviceMetricsOverride",width=1440,height=900,deviceScaleFactor=1,mobile=False)
                    wait_for(themed_art_decoded, "home themed art decode "+theme)
                    wait_for(shortcuts_decoded, "home shortcut sprite decode "+theme)
                    for width in (320,390,768,1024,1199,1200,1256,1439,1440,1680,1839,1840,1920):
                        dev.call("Emulation.setDeviceMetricsOverride",width=width,height=900,deviceScaleFactor=1,mobile=False)
                        dev.evaluate("window.scrollTo({top:0,behavior:'instant'}); true")
                        wait_for("innerWidth==="+str(width)+" && "+scene_geometry,"home scene geometry "+theme+" "+str(width))
                    wait_for(terrain_decoded, "home terrain decode "+theme)
                    wait_for(panorama_decoded, "home panorama decode "+theme)
                    wait_for(horizon_decoded, "home horizon decode "+theme)
                    wait_for(edge_decoded, "home edge decode "+theme)
                    for width,height,limit in ((1200,900,1),(1256,1069,1),(1280,720,200),(1366,768,160),(1439,1000,1),(1440,900,1),(1920,1080,1)):
                        dev.call("Emulation.setDeviceMetricsOverride",width=width,height=height,deviceScaleFactor=1,mobile=False)
                        dev.evaluate("window.scrollTo({top:0,behavior:'instant'}); true")
                        wait_for("innerWidth==="+str(width)+" && innerHeight==="+str(height)+" && "+scene_geometry,"compact desktop scene "+theme+" "+str(width))
                        detail=dev.evaluate("""(()=>{const root=document.documentElement,home=document.getElementById('constellation'),footer=document.querySelector('footer.footer'),box=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]},visible=e=>e.getClientRects().length>0;return {theme:root.dataset.theme,width:innerWidth,height:innerHeight,documentHeight:root.scrollHeight,overflowY:Math.max(0,root.scrollHeight-root.clientHeight),overflowX:Math.max(0,root.scrollWidth-root.clientWidth),home:box(home),footer:box(footer),links:[...home.querySelectorAll('a'),...footer.querySelectorAll('a')].filter(visible).map(e=>({href:e.getAttribute('href'),box:box(e)})),warning:footer.querySelector('p').textContent}})()""")
                        print("SIGNAL_HOME_VIEWPORT "+json.dumps(detail,ensure_ascii=False),flush=True)
                        if detail["overflowY"]>limit or detail["overflowX"]>1 or not all(x["box"][1]>=-1 and x["box"][1]+x["box"][3]<=height+detail["overflowY"]+1 and x["box"][3]>=44 for x in detail["links"]) or "не индивидуальная инвестиционная рекомендация" not in detail["warning"]:
                            raise RuntimeError("Compact desktop viewport failed "+theme+" "+str(width)+"x"+str(height)+" limit="+str(limit))
                    for width,height,limit in ((320,568,300),(320,800,80),(360,640,200),(390,844,1),(430,932,1),(768,1024,1),(820,1180,1),(844,390,120),(1024,768,1),(1199,900,1)):
                        dev.call("Emulation.setDeviceMetricsOverride",width=width,height=height,deviceScaleFactor=1,mobile=False)
                        dev.evaluate("window.scrollTo({top:0,behavior:'instant'}); true")
                        wait_for("innerWidth==="+str(width)+" && innerHeight==="+str(height)+" && "+scene_geometry,"compact mobile scene "+theme+" "+str(width)+"x"+str(height))
                        detail=dev.evaluate("""(()=>{const root=document.documentElement,home=document.getElementById('constellation'),footer=document.querySelector('footer.footer'),box=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]},visible=e=>e.getClientRects().length>0;return {theme:root.dataset.theme,width:innerWidth,height:innerHeight,documentHeight:root.scrollHeight,overflowY:Math.max(0,root.scrollHeight-root.clientHeight),overflowX:Math.max(0,root.scrollWidth-root.clientWidth),home:box(home),header:box(document.querySelector('.portal-header')),intro:box(home.querySelector('.signal-home-intro')),map:box(home.querySelector('.constellation-map')),core:box(home.querySelector('.constellation-core')),discover:box(home.querySelector('.signal-discover')),footer:box(footer),links:[...document.querySelectorAll('.portal-header a,#constellation a,.footer a')].filter(visible).map(e=>({href:e.getAttribute('href'),box:box(e)})),warning:footer.querySelector('p').textContent}})()""")
                        print("SIGNAL_MOBILE_VIEWPORT "+json.dumps(detail,ensure_ascii=False),flush=True)
                        if detail["overflowY"]>limit or detail["overflowX"]>1 or not all(x["box"][0]>=-1 and x["box"][0]+x["box"][2]<=width+1 and x["box"][1]>=-1 and x["box"][1]+x["box"][3]<=height+detail["overflowY"]+1 and min(x["box"][2:])>=44 for x in detail["links"]) or "не индивидуальная инвестиционная рекомендация" not in detail["warning"]:
                            raise RuntimeError("Compact mobile viewport failed "+theme+" "+str(width)+"x"+str(height)+" limit="+str(limit))
                    # Reflow at 200% root text size (not a claim about physical device zoom).
                    dev.call("Emulation.setDeviceMetricsOverride",width=390,height=844,deviceScaleFactor=1,mobile=False)
                    try:
                        dev.evaluate("document.documentElement.style.fontSize='200%'; window.scrollTo({top:0,behavior:'instant'}); true")
                        wait_for("parseFloat(getComputedStyle(document.documentElement).fontSize)>=30 && "+scene_geometry,"mobile enlarged text "+theme)
                        enlarged=dev.evaluate("""(()=>{const root=document.documentElement,footer=document.querySelector('footer.footer'),link=footer.querySelector('.text-link');link.focus();link.scrollIntoView({block:'end',behavior:'instant'});const r=link.getBoundingClientRect();return {theme:root.dataset.theme,rootFont:getComputedStyle(root).fontSize,overflowX:Math.max(0,root.scrollWidth-root.clientWidth),overflowY:Math.max(0,root.scrollHeight-root.clientHeight),footerReachable:r.top>=-1&&r.bottom<=innerHeight+1,focus:document.activeElement===link}})()""")
                        print("SIGNAL_ENLARGED_TEXT "+json.dumps(enlarged,ensure_ascii=False),flush=True)
                        if enlarged["overflowX"]>1 or not enlarged["footerReachable"] or not enlarged["focus"]:
                            raise RuntimeError("Enlarged text reflow failed "+theme)
                    finally:
                        dev.evaluate("document.activeElement?.blur(); document.documentElement.style.removeProperty('font-size'); window.scrollTo({top:0,behavior:'instant'}); true")
                    dev.call("Emulation.setDeviceMetricsOverride",width=390,height=844,deviceScaleFactor=1,mobile=False)
                    for selector,target,screen in ((".portal-header .nav a[href=\"#feed\"]","#feed","feed"),("#signal-home-map [data-component=endurance]","#research","research"),(".signal-discover-link[data-discover=events]","#club-events","community")):
                        open_screen("constellation")
                        dev.evaluate("document.querySelector("+json.dumps(selector)+").focus(); true")
                        dev.call("Input.dispatchKeyEvent", type="rawKeyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13)
                        dev.call("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13)
                        wait_for("location.hash==="+json.dumps(target)+" && document.getElementById("+json.dumps(screen)+").getBoundingClientRect().width>0","mobile native navigation "+target)
                    open_screen("constellation")
                    dev.call("Emulation.setDeviceMetricsOverride",width=1920,height=900,deviceScaleFactor=1,mobile=False)
                    print("SIGNAL_HOME_COMPOSITION "+json.dumps(dev.evaluate("""(()=>{const map=document.querySelector('#signal-home-map'),box=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};return {theme:document.documentElement.dataset.theme,width:innerWidth,map:box(map),core:box(map.querySelector('.constellation-core-art')),intro:box(document.querySelector('.signal-home-intro')),heading:box(document.querySelector('.signal-home-intro h1')),actions:[...document.querySelectorAll('.signal-home-intro .actions a')].map(e=>box(e)),nodes:[...map.querySelectorAll('.constellation-node')].map(e=>({id:e.dataset.component,box:box(e),art:box(e.querySelector('.constellation-art'))})),shortcuts:[...document.querySelectorAll('.signal-shortcut')].map(e=>box(e)),home:box(map.closest('.signal-home')),panoramaHeight:parseFloat(getComputedStyle(map.closest('.signal-home'),'::after').height)}})()"""),ensure_ascii=False),flush=True)
                    for target in ("#signal-home-map", "#mascot"):
                        open_screen("constellation")
                        dev.evaluate("document.querySelector('.signal-mascot-actions a[href='+JSON.stringify("+json.dumps(target)+")+']').click(); true")
                        wait_for("location.hash==="+json.dumps(target)+" && !!document.querySelector(location.hash)", "MAXIMUS quick action "+target)
                    for component,target in (("endurance","#research"),("matrix","#practice"),("maximus","#mascot")):
                        open_screen("constellation")
                        dev.evaluate("document.querySelector('#signal-home-map [data-component="+component+"]' ).click(); true")
                        wait_for("location.hash==="+json.dumps(target)+" && !!document.querySelector(location.hash)", "home map navigation "+component)
                    open_theme(theme)
                    dev.evaluate("document.querySelector('#signal-home-map [data-component=oasis]').click(); true")
                    wait_for("location.pathname.endsWith('/oasis/') && document.body?.dataset.oasisReady==='true'", "home map OASIS navigation")
                    open_theme(theme)
                    dev.evaluate("document.querySelector('#signal-home-map [data-component=arena]').click(); true")
                    wait_for("location.pathname.endsWith('/universe/') && location.hash==='#component-arena' && document.getElementById('component-arena').open", "home map planned direction details")
                    open_theme(theme, "projects")
                    for width in (320,390,1440):
                        dev.call("Emulation.setDeviceMetricsOverride",width=width,height=900,deviceScaleFactor=1,mobile=False)
                        wait_for("""(()=>{const b=document.getElementById('author-projects'),grid=document.getElementById('project-grid');if(!b||!grid||b.parentElement.id!=='projects'||grid.contains(b)||!b.getClientRects().length)return false;const links=[...b.querySelectorAll('a')],r=b.getBoundingClientRect();return links.length===4&&links.every(a=>a.href.startsWith('https://github.com/TalonSQU')&&a.getBoundingClientRect().height>=44&&a.getBoundingClientRect().left>=r.left-1&&a.getBoundingClientRect().right<=r.right+1)&&document.documentElement.scrollWidth<=innerWidth+1;})()""","author portfolio layout "+theme+" "+str(width))
                    dev.evaluate("document.querySelector('#author-projects a').focus(); true")
                    wait_for("document.activeElement===document.querySelector('#author-projects a')","author portfolio keyboard focus "+theme)
                    dev.call("Emulation.setDeviceMetricsOverride",width=390,height=844,deviceScaleFactor=1,mobile=False)
                    open_theme(theme, "community")
                    dev.evaluate("document.querySelector('#community a[href=\"#author-projects\"]').focus(); true")
                    dev.call("Input.dispatchKeyEvent", type="rawKeyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13)
                    dev.call("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13)
                    wait_for("location.hash==='#author-projects' && document.getElementById('author-projects').getBoundingClientRect().width>0 && document.activeElement.id==='author-projects' && document.querySelector('.nav a[href=\"#projects\"]').getAttribute('aria-current')==='location'", "author portfolio community navigation "+theme)
                    dev.evaluate("history.back(); true")
                    wait_for("location.hash==='#community' && document.getElementById('community').getBoundingClientRect().width>0", "author portfolio back "+theme)
                    dev.evaluate("history.forward(); true")
                    wait_for("location.hash==='#author-projects' && document.getElementById('author-projects').getBoundingClientRect().width>0", "author portfolio forward "+theme)
                author_links=dev.evaluate("[...document.querySelectorAll('#author-projects a')].map(a=>[a.href,a.textContent])")
                print("PASS: author portfolio community keyboard navigation and history in both themes",flush=True)
                dev.call("Emulation.clearDeviceMetricsOverride")
                dev.evaluate("localStorage.removeItem('21percent.theme'); true")
                print("PASS: opening scene, direct links and planned details in both themes at thirteen widths",flush=True)
                # A missing optional preview must not prevent the portal or original link from working.
                dev.call("Network.enable")
                dev.call("Network.setCacheDisabled", cacheDisabled=True)
                # With both page scripts blocked, the original HTML and CSS must still work.
                dev.call("Network.setBlockedURLs", urls=["*/portal/app.mjs*","*/portal/theme.js*"])
                try:
                    static_url=url+"index.html?author-static="+str(time.monotonic_ns())+"#community"
                    dev.call("Page.navigate", url=static_url)
                    wait_for("location.href==="+json.dumps(static_url)+" && document.readyState==='complete' && document.getElementById('theme-toggle').hidden", "author portfolio static community")
                    dev.evaluate("document.querySelector('#community a[href=\"#author-projects\"]').click(); true")
                    wait_for("location.hash==='#author-projects' && document.getElementById('author-projects').getBoundingClientRect().width>0", "author portfolio static navigation")
                    if dev.evaluate("[...document.querySelectorAll('#author-projects a')].map(a=>[a.href,a.textContent])")!=author_links:
                        raise RuntimeError("Author portfolio static and enhanced links differ")
                    print("PASS: author portfolio static fallback without page scripts",flush=True)
                finally:
                    dev.call("Network.setBlockedURLs", urls=[])
                dev.call("Network.setBlockedURLs", urls=["*/portal/previews.mjs"])
                try:
                    open_theme("dark", "library")
                    wait_for("!!document.querySelector('.reader-open')", "library without preview module")
                    dev.evaluate("window.__readerProbe=document.querySelector('.reader-open'); window.__readerProbe.click(); true")
                    wait_for("document.getElementById('reader').open && document.getElementById('reader-body').dataset.previewState==='error' && !document.getElementById('reader-body').hasAttribute('aria-busy') && document.getElementById('reader-source').href.startsWith('https://github.com/TalonSQU/21percent/blob/main/')", "failed preview keeps original link")
                    dev.evaluate("document.getElementById('reader-close').click(); true")
                    wait_for("!document.getElementById('reader').open && document.activeElement===window.__readerProbe", "failed preview focus return")
                    print("PASS: optional preview network failure, original link and focus return", flush=True)
                finally:
                    dev.call("Network.setBlockedURLs", urls=[])
                    dev.call("Network.setCacheDisabled", cacheDisabled=False)
                dev.call("Page.navigate", url=url+"browser-test.html")
                deadline = time.monotonic() + 180
                result = ""
                while time.monotonic() < deadline and proc.poll() is None:
                    result = dev.evaluate("document.getElementById('out')?.textContent || ''")
                    if result and (result.startswith("PASS:") or result.startswith("FAIL:")):
                        break
                    time.sleep(.25)
                if result != marker:
                    print(result or "Browser test did not finish")
                    raise SystemExit("Portal browser test failed")
                print(marker)
            finally:
                if dev:
                    dev.close()
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
