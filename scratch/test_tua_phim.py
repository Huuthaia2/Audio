# python h.py <media.js> <bat|tat> <so lan> [che do]
import sys,re,time
from playwright.sync_api import sync_playwright
B='http://100.94.27.8:9999';F,mode,N=sys.argv[1],sys.argv[2],int(sys.argv[3]);ID=sys.argv[4] if len(sys.argv)>4 else '6e3346c49781'
INIT='''localStorage.setItem('m-ahead','%s');localStorage.setItem('m-sub','1');
const T0=performance.now(),D=(...a)=>console.log('DBG',((performance.now()-T0)/1000).toFixed(2),...a);window.D=D;
let H;Object.defineProperty(window,'Hls',{configurable:true,get(){return H},set(C){H=class extends C{constructor(o){super(o);const n=window.__n=(window.__n||0)+1;this.__n=n;D('new',n);
 this.on(C.Events.ERROR,(e,d)=>D('err',n,d.fatal,d.details,(d.error&&d.error.message||'').slice(0,90),d.response&&d.response.code));
 for(const k of ['MEDIA_ATTACHED','MEDIA_DETACHING','BUFFER_RESET','BUFFER_CREATED','MANIFEST_LOADING'])this.on(C.Events[k],()=>D(k,n))}}}});
const oa=MediaSource.prototype.addSourceBuffer;MediaSource.prototype.addSourceBuffer=function(t){D('addSB',t);this.__l||(this.__l=1,this.addEventListener('sourceclose',()=>D('SOURCECLOSE',t)),this.addEventListener('sourceended',()=>D('sourceended')));return oa.call(this,t)};
for(const m of ['load','removeAttribute'])  {const P=m==='load'?HTMLMediaElement.prototype:Element.prototype,o=P[m];P[m]=function(...a){if(this.tagName==='VIDEO')D(m,a[0]||'',this.muted?'ngam':'CHINH',(new Error).stack.split('\\n').slice(2,5).map(x=>x.trim().replace(/http.*9999/,'')).join(' < '));return o.apply(this,a)}}
''' % ('1' if mode=='bat' else '0')
ok=bad=0
with sync_playwright() as p:
  for k in range(N):
    b=p.chromium.launch(channel='chrome',headless=True,args=['--autoplay-policy=no-user-gesture-required'])
    pg=b.new_context(service_workers='block',viewport={'width':1280,'height':800}).new_page();log=[]
    pg.on('console',lambda m:m.text.startswith('DBG') and log.append(m.text[:300]))
    pg.route('**/media/hist*',lambda r:r.fulfill(json={}));pg.route('**/media/sub/live/*',lambda r:r.fulfill(json={'ok':True}))
    js=open(F,encoding='utf-8').read();pg.route(re.compile('/media\\.js'),lambda r:r.fulfill(body=js,content_type='text/javascript; charset=utf-8'))
    vp=open('vplayer.js',encoding='utf-8').read();pg.route(re.compile('/vplayer\\.js'),lambda r:r.fulfill(body=vp,content_type='text/javascript; charset=utf-8'))
    pg.add_init_script(INIT)
    pg.goto(B+'/#/video/watch/'+ID,wait_until='commit')
    t=time.time()
    while time.time()-t<30 and not pg.evaluate("!!(typeof M!=='undefined'&&M.vid&&M.vid.readyState>=3)"): pg.wait_for_timeout(150)
    pg.evaluate("for(const e of ['emptied','error','stalled','abort'])M.vid.addEventListener(e,()=>D('vid',e,M.vid.error&&M.vid.error.message))")
    res=[]
    for s in (238,700,238):
        pg.evaluate("s=>{D('TUA',s);M.vid.currentTime=s;M.vid.play().catch(()=>{})}",s);t=time.time();x=[0,0]
        while time.time()-t<10:
            pg.wait_for_timeout(100);x=pg.evaluate("[M.vid.currentTime,M.vid.readyState]")
            if x[0]>s+.4: break
        res.append(round(time.time()-t,1));pg.wait_for_timeout(5000)
        if x[0]<=s+.4: break
    d=pg.evaluate("[M.vid.currentTime,M.vid.readyState,M.subAhead&&M.subAhead.dbg()]")
    f=res[-1]>=10;bad+=f;ok+=not f
    print(mode,k,'HONG' if f else 'tot',res,d,flush=True)
    if f and bad<=1: print('\n'.join(log[:60]),flush=True)
    b.close()
print('TONG',mode,'tot',ok,'hong',bad,flush=True)
