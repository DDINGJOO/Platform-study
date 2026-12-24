#!/usr/bin/env python3
"""그림을 고친 글을 검사하고 장면을 찍는다.
    fig-check.py <글.html> --id <글번호> --base <그림을 고치기 전 글> --out <장면 폴더> [--no-shots]
FAIL 이 하나라도 있으면 종료 코드 1. WARN 은 눈으로 보고 판단한다."""
import argparse, difflib, os, re, sys, xml.etree.ElementTree as ET
from pathlib import Path
ap=argparse.ArgumentParser(); ap.add_argument('path'); ap.add_argument('--id',required=True); ap.add_argument('--base',required=True); ap.add_argument('--out',required=True); ap.add_argument('--no-shots',action='store_true'); a=ap.parse_args()
path=a.path
new=open(path,encoding='utf-8').read(); old=open(a.base,encoding='utf-8').read(); kit=(Path(__file__).parent/'fm-kit.css').read_text(encoding='utf-8'); MARK=kit.strip().split('\n')[0]
F=[];Wn=[]
fail=F.append; warn=Wn.append
SVG=r'<svg\b.*?</svg>'; so,sn=re.findall(SVG,old,re.S),re.findall(SVG,new,re.S)
if len(sn)<len(so): fail(f'그림이 줄었다: {len(so)} → {len(sn)}')
elif len(sn)>len(so): warn(f'그림이 늘었다: {len(so)} → {len(sn)} (본문에 필요한 그림인지 확인)')
# 1. style: 원래 규칙은 그대로 두고 끝에만 덧붙인다. 이미 움직이던 글이면 공통 동작 모음부터 뒤는 다시 써도 된다
to,tn=re.findall(r'<style>(.*?)</style>',old,re.S),re.findall(r'<style>(.*?)</style>',new,re.S)
extra=''
if len(to)!=len(tn): fail(f'<style> 개수가 달라졌다: {len(to)} → {len(tn)}')
else:
    for i,(x,y) in enumerate(zip(to,tn)):
        x=x.split(MARK)[0]
        if not y.startswith(x.rstrip()): fail(f'<style> {i+1}번의 원래 규칙이 바뀌었다')
        elif i==0: extra=y[len(x.rstrip()):]
        elif y.strip()!=x.strip(): fail('덧붙이는 규칙은 첫 <style> 끝에만 넣는다')
if kit.strip() not in extra: fail('공통 동작 모음(kit.css)이 첫 <style> 끝에 그대로 들어 있지 않다')
own=extra.replace(kit.strip(),'')
if re.search(r'url\(|@import|<|expression',own): fail('덧붙인 규칙에 url(), @import, 태그가 있다')
pre=re.escape(a.id.replace('-',''))
bare=re.sub(r'/\*.*?\*/','',own,flags=re.S)
kf=set(re.findall(r'@keyframes\s+([\w-]+)',bare))
nokf=re.sub(r'@keyframes\s+[\w-]+\s*\{(?:[^{}]*\{[^{}]*\})*\s*\}','',bare)
sel=[s.strip() for r in re.findall(r'([^{}]+)\{',nokf) for s in r.split(',') if s.strip() and not s.strip().startswith('@') and 'prefers-reduced' not in s]
for s in sel:
    if not re.fullmatch(r'\.%s[a-z]-[\w-]+'%pre,s): fail(f'선택자는 .{pre}a-이름 꼴 하나만 쓴다: {s}')
for n in kf:
    if not n.startswith(pre): fail(f'@keyframes 이름은 {pre} 로 시작한다: {n}')
nomedia=re.sub(r'@media[^{]*\{(?:[^{}]*\{[^{}]*\})*\s*\}','',nokf)
if re.search(r'animation',nomedia): fail('animation 은 @media (prefers-reduced-motion: no-preference) 안에만 둔다')
own_cls={s.split()[0][1:] for s in sel}; kit_cls=set(re.findall(r'\.(fm[\w-]*)',kit))
# 2. svg 하나하나
ids=[];used=set()
for i,g in enumerate(sn,1):
    try: root=ET.fromstring(g if 'xmlns=' in g[:400] else g.replace('<svg','<svg xmlns="http://www.w3.org/2000/svg"',1))
    except ET.ParseError as e: fail(f'그림 {i}: XML 이 깨졌다 {e}'); continue
    if re.search(r'<(script|foreignObject|style|animate|image|iframe)\b|\son\w+=|javascript:',g,re.I): fail(f'그림 {i}: script·style·animate·image·이벤트 속성은 넣지 않는다')
    if not re.search(r'viewBox="',g): fail(f'그림 {i}: viewBox 가 없다')
    if re.search(r'style="[^"]*--',g): fail(f'그림 {i}: 인라인 style 에 CSS 변수를 쓰지 않는다')
    ids+=re.findall(r'\sid="([^"]+)"',g); here=set(re.findall(r'\sid="([^"]+)"',g))
    for r in set(re.findall(r'url\(#([^)]+)\)',g))-here: fail(f'그림 {i}: #{r} 가 이 그림 안에 없다')
    c={x for m in re.findall(r'class="([^"]*)"',g) for x in m.split()}; used|=c
    if 'fm' not in c: fail(f'그림 {i}: <svg class="fm"> 이 아니다')
    if not c-{'fm','fm-long','fm-mo'}: fail(f'그림 {i}: 움직이는 부분이 없다')
    for x in c-kit_cls-own_cls: fail(f'그림 {i}: 정의되지 않은 클래스 {x}')
    t=' '.join(root.itertext())
    if re.search(r'\b\d{2,3}[a-z]?-[a-z][\w-]*(\.txt|\.sh|\.ya?ml)?\b|\.txt\b|labs/',t): warn(f'그림 {i}: 내부 파일 이름처럼 보이는 글자: '+', '.join(m.group(0) for m in re.finditer(r'\b\d{2,3}[a-z]?-[a-z][\w-]*(\.txt|\.sh|\.ya?ml)?\b|\S*\.txt\b|labs/\S*',t)))
    if '—' in t: fail(f'그림 {i}: 엠대시')
import collections
shape=lambda g:collections.Counter(re.sub(r'\s+',' ',m) for m in re.findall(r'\sd="([^"]+)"',re.sub(r'<defs>.*?</defs>','',g,flags=re.S)))
for i,(x,y) in enumerate(zip(so,sn),1):
    gone=shape(x)-shape(y)
    if gone: warn(f'그림 {i}: 원래 있던 선·상자 {sum(gone.values())}개가 없거나 모양이 바뀌었다(일부러 옮긴 것인지 확인): '+' | '.join(k[:40] for k in list(gone)[:4]))
    dup=[k for k,v in shape(y).items() if v>shape(x).get(k,0) and v>1]
    if dup: warn(f'그림 {i}: 같은 도형이 두 번 그려진다: '+' | '.join(k[:40] for k in dup[:4]))
for x in {x for x in ids if ids.count(x)>1}: fail(f'id 가 겹친다: {x}')
for x in own_cls-used: warn(f'쓰이지 않는 클래스 {x}')
# 3. 그림 밖에서 달라진 문장
strip=lambda s:[l.strip() for l in re.sub(r'<[^>]+>','',re.sub(SVG,'\n[그림]\n',re.sub(r'<style>.*?</style>','',s,flags=re.S),flags=re.S)).split('\n') if l.strip()]
d=[l for l in difflib.unified_diff(strip(old),strip(new),lineterm='',n=0) if l[:1] in '+-' and l[:3] not in('+++','---')]
if d: print('그림 밖에서 달라진 줄(캡션·우회 문장·새 그림 자리만 있어야 한다):'); print('\n'.join('  '+l[:300] for l in d))
for cls in ('obsv-code','obsv-series'):
    blk=lambda s:re.findall(r'<div class="[^"]*\b%s\b.*?</div>'%cls,s,re.S)
    if blk(old)!=blk(new): fail(f'{cls} 블록이 바뀌었다')
# 4. 브라우저로 열어 본다
if not F:
    from playwright.sync_api import sync_playwright
    LOAD='''async()=>{document.querySelectorAll('img').forEach(i=>i.loading='eager');await Promise.all([...document.images].map(i=>i.complete?0:new Promise(r=>{i.onload=i.onerror=r;setTimeout(r,8000)})));await document.fonts.ready}'''
    JS='''()=>{const out=[];document.querySelectorAll('svg').forEach((s,i)=>{const vb=s.viewBox.baseVal,T=[...s.querySelectorAll('text')];
      const eo=e=>{let o=1;for(let n=e;n&&n!==s.parentNode;n=n.parentElement)o*=parseFloat(getComputedStyle(n).opacity);return o};
      const m=s.getScreenCTM().inverse();const box=e=>{const r=e.getBoundingClientRect(),p=s.createSVGPoint();p.x=r.left;p.y=r.top;const a=p.matrixTransform(m);p.x=r.right;p.y=r.bottom;const b=p.matrixTransform(m);return[a.x,a.y,b.x,b.y]};
      const P=[...s.querySelectorAll('path,rect')].filter(e=>!e.closest('defs')&&!e.closest('.fm-mo')).map(box).filter(b=>b[2]-b[0]>40&&b[3]-b[1]>16);
      const B=T.filter(e=>!e.closest('.fm-mo')).map(e=>[e.textContent.trim(),box(e),eo(e)]);
      B.forEach(([t,b,o],j)=>{if(o<.99)out.push(['F',i+1,'멈춘 상태에서 흐리거나 안 보이는 글자: '+t]);
        if(b[0]<vb.x-1||b[2]>vb.x+vb.width+1||b[1]<vb.y-1||b[3]>vb.y+vb.height+1)out.push(['F',i+1,'그림 밖으로 나간 글자: '+t]);
        const el=T.filter(e=>!e.closest('.fm-mo'))[j],r=el.getBoundingClientRect();window.scrollTo(0,window.scrollY+r.top-300);const q=el.getBoundingClientRect();
        let cov=0;[.15,.5,.85].forEach(f=>{const x=q.left+q.width*f,y=q.top+q.height*.55;const st=document.elementsFromPoint(x,y);const n=st.find(e=>e===el||el.contains(e)||(['path','rect','circle','ellipse','polygon'].includes(e.tagName)&&getComputedStyle(e).fill!=='none'&&parseFloat(getComputedStyle(e).fillOpacity)>.5&&eo(e)>.5));if(n&&n!==el&&!el.contains(n)&&(el.compareDocumentPosition(n)&4))cov++});
        if(cov)out.push(['F',i+1,'다른 도형에 덮인 글자: '+t]);
        const cx=(b[0]+b[2])/2,cy=(b[1]+b[3])/2;const h=P.filter(p=>p[0]<cx&&cx<p[2]&&p[1]<cy&&cy<p[3]).sort((x,y)=>(x[2]-x[0])*(x[3]-x[1])-(y[2]-y[0])*(y[3]-y[1]))[0];
        if(h&&(b[0]<h[0]+1||b[2]>h[2]-1))out.push(['W',i+1,'상자보다 넓은 글자: '+t]);
        for(let k=j+1;k<B.length;k++){const c=B[k][1];const w=Math.min(b[2],c[2])-Math.max(b[0],c[0]),v=Math.min(b[3],c[3])-Math.max(b[1],c[1]);if(w>3&&v>5)out.push(['W',i+1,'겹친 글자: '+t+' ↔ '+B[k][0]])}})});return out}'''
    out=Path(a.out).resolve()
    out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as p:
        b=p.chromium.launch(channel='chrome')
        c=b.new_context(reduced_motion='reduce',viewport={'width':760,'height':900}); q=c.new_page(); q.goto(Path(os.path.abspath(path)).as_uri()); q.evaluate(LOAD); q.wait_for_timeout(500)
        n=q.evaluate('document.getAnimations().length')
        if n: fail(f'움직임 줄이기를 켰는데도 {n}개가 움직인다')
        for lv,i,m in q.evaluate(JS): (fail if lv=='F' else warn)(f'그림 {i}: {m}')
        if not a.no_shots:
            pg=b.new_page(viewport={'width':760,'height':900}); pg.goto(Path(os.path.abspath(path)).as_uri()); pg.evaluate(LOAD); pg.wait_for_timeout(500)
            cyc=pg.evaluate('''()=>[...document.querySelectorAll('svg')].map(s=>Math.max(0,...document.getAnimations().filter(x=>s.contains(x.effect.target)).map(x=>x.effect.getComputedTiming().duration)))''')
            tiles=[]
            for i,T in enumerate(cyc):
                if T==0: fail(f'그림 {i+1}: 실제로 움직이는 것이 없다'); continue
                if T>20000: warn(f'그림 {i+1}: 한 바퀴가 {T/1000:.0f}초로 길다')
                for fr in (.02,.15,.3,.5,.8):
                    pg.evaluate("t=>document.getAnimations().forEach(x=>{x.pause();x.currentTime=t})",T*fr)
                    f=out/f'fig{i+1}-{int(fr*100):02d}.png'; pg.locator('svg').nth(i).screenshot(path=str(f)); tiles.append((i+1,f'{T*fr/1000:.1f}초',f))
                f=out/f'fig{i+1}-still.png'; q.locator('svg').nth(i).screenshot(path=str(f)); tiles.append((i+1,'멈춤',f))
            for i in range(1,len(cyc)+1):
                h=''.join(f'<figure style="margin:0"><img src="file://{f}" style="width:560px;border:1px solid #ccc"><figcaption>그림 {n} · {t}</figcaption></figure>' for n,t,f in tiles if n==i)
                s=out/'sheet.html'; s.write_text(f'<meta charset=utf-8><body style="margin:8px;display:grid;grid-template-columns:560px 560px;gap:8px;font:14px sans-serif">{h}',encoding='utf-8')
                pg2=b.new_page(viewport={'width':1144,'height':600}); pg2.goto(f'file://{s}'); pg2.screenshot(path=str(out/f'sheet{i}.png'),full_page=True); pg2.close()
            print('장면 모음:',' '.join(str(out/f'sheet{i}.png') for i in range(1,len(cyc)+1)))
        b.close()
for x in Wn: print('WARN',x)
for x in F: print('FAIL',x)
print('OK' if not F else f'{len(F)}건 실패'); sys.exit(bool(F))
