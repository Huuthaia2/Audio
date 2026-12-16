# Ép phim nhảy qua lại giữa các kiểu nén rồi xem có mất bộ đệm / về 0 giây không.
# python scratch/test_doi_nen.py <vplayer.js> <số lượt> [id]
import sys,re,time
from playwright.sync_api import sync_playwright
B='http://100.94.27.8:9999';F,N=sys.argv[1],int(sys.argv[2]);ID=sys.argv[3] if len(sys.argv)>3 else '6e3346c49781'
INIT='''const T0=performance.now(),D=(...a)=>console.log('DBG',((performance.now()-T0)/1000).toFixed(2),...a);window.D=D;window.__e=[];
let H;Object.defineProperty(window,'Hls',{configurable:true,get(){return H},set(C){H=class extends C{constructor(o){super(o);window.__h=this;
 this.on(C.Events.ERROR,(e,d)=>{D('err',d.fatal,d.details,(d.error&&d.error.message||'').slice(0,120));if(d.fatal)__e.push(d.details)});
 this.on(C.Events.LEVEL_SWITCHED,(e,d)=>D('muc',d.level,this.levels[d.level].videoCodec,this.levels[d.level].height));
 this.on(C.Events.BUFFER_CREATED,(e,d)=>D('bo dem',Object.keys(d.tracks).join('+')))}}}});'''
bad=0
with sync_playwright() as p:
  for k in range(N):
    b=p.chromium.launch(channel='chrome',headless=True,args=['--autoplay-policy=no-user-gesture-required'])
    pg=b.new_context(service_workers='block',viewport={'width':1280,'height':800}).new_page();log=[]
    pg.on('console',lambda m:m.text.startswith('DBG') and log.append(m.text[:260]))
    pg.route('**/media/hist*',lambda r:r.fulfill(json={}));pg.route('**/media/sub/live/*',lambda r:r.fulfill(json={'ok':True}))
    js=open(F,encoding='utf-8').read();pg.route(re.compile('/vplayer\\.js'),lambda r:r.fulfill(body=js,content_type='text/javascript; charset=utf-8'))
    pg.add_init_script(INIT);pg.goto(B+'/#/video/watch/'+ID,wait_until='commit');t=time.time()
    while time.time()-t<40 and not pg.evaluate("!!(typeof M!=='undefined'&&M.vid&&M.vid.readyState>=3)"): pg.wait_for_timeout(150)
    print(k,'các mức:',pg.evaluate("__h.levels.map(l=>(l.videoCodec||'?').slice(0,4)+l.height).join(' ')"))
    pg.evaluate("M.vid.currentTime=300;M.vid.play().catch(()=>{})");pg.wait_for_timeout(7000)
    for c in ('avc1','av01','avc1','hvc1','avc1'):   # mức 480p của từng kiểu nén (kiểu đã bị bỏ ⇒ qua)
        pg.evaluate("c=>{const i=__h.levels.findIndex(l=>(l.videoCodec||'').startsWith(c)&&l.height===480);D('EP',c,i);if(i>=0)__h.currentLevel=i}",c);pg.wait_for_timeout(6000)
    x=pg.evaluate("[M.vid.currentTime,M.vid.readyState,__e]");f=x[0]<310 or x[1]<3 or bool(x[2]);bad+=f
    print(k,'HONG' if f else 'tot',x,flush=True)
    if f and bad==1: print('\n'.join(log[:40]),flush=True)
    # ép lỗi nặng lúc đang xem và lúc đang dừng ⇒ phải quay lại đúng giây, giữ trạng thái dừng
    for dung in (False,True):
        t0=pg.evaluate("d=>{if(d)M.vid.pause();const t=M.vid.currentTime;__h.trigger(Hls.Events.ERROR,{type:'mediaError',details:'bufferAppendError',fatal:true,error:new Error('thu')});return t}",dung);pg.wait_for_timeout(9000)
        t1,rs,pa=pg.evaluate("[M.vid.currentTime,M.vid.readyState,M.vid.paused]");g=abs(t1-t0)>12 or rs<3 or pa!=dung;bad+=g
        print(k,'phuc hoi','HONG' if g else 'tot','dung' if dung else 'chay',round(t0,1),'->',round(t1,1),rs,pa,flush=True)
    b.close()
print('TONG hong',bad,'/',N)
