"""Private, offline portrait film study. Run as a module from the project root."""
import bisect
from functools import lru_cache
import json
from math import sin, cos, pi, hypot
import os
from pathlib import Path
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from scout.storage import digest, ffmpeg
from studio import importer, heart
from .speech import HERE

FPS = 24
W,H = 1080,1920
TOP,HEIGHT = 420,810
GOLD = '#ffcd38'
WHITE = '#fff8e8'
INK = '#10171b'
RED = '#ff7047'
NAVY = '#173340'
SEA = '#89bac1'
MUTED = '#b8c1c0'
FONT = '/System/Library/Fonts/'
FINGERPRINT = {
    'factory':'f16b67f78d7e69bd15aa8511264572c711acf5c0c10361d5d632e6038f6fdd23',
    'train':'fd04c6547a99e32d09d88e4feea790b0840612b554a464086f70056ba53f52ec'
}


def originals(root):
    # Tracking coordinates are valid only for these particular scans.
    lib = root/'library'
    report = importer.read_report(lib/'report.json')
    paths = {}
    for topic in report['topics']:
        name = topic['id']
        if name not in FINGERPRINT or topic['status']!='ready':
            continue
        s = topic['needs'][0]['sources'][0]
        from hashlib import sha256
        key = sha256(s['media_url'].encode()).hexdigest()
        receipt = json.loads((lib/'receipts'/f'{key}.json').read_text())
        importer._references(s, receipt, key)
        src = lib/s['original_path']
        if src.is_symlink() or digest(src) != s['sha256'] or s['sha256'] != FINGERPRINT[name]:
            raise ValueError('Unexpected scan. Recheck framing, terms and tracking.')
        paths[name] = src
    if set(paths) != set(FINGERPRINT):
        raise ValueError('Both verified originals are required.')
    return paths


def clamp(x):
    return min(1,max(0,x))


def ramp(t,a,b):
    return clamp((t-a)/(b-a))


def smooth(t,a,b):
    p=ramp(t,a,b)
    return p*p*(3-2*p)


def track(t,keys):
    for (a,x,y),(b,u,v) in zip(keys,keys[1:]):
        if t<=b:
            w=ramp(t,a,b)
            return x+(u-x)*w,y+(v-y)*w
    return keys[-1][1:]


@lru_cache(None)
def face(size,style='bold'):
    if style=='italic':
        return ImageFont.truetype(FONT+'Supplemental/Georgia Italic.ttf',size)
    file,n={'bold':('Avenir Next.ttc',0),'medium':('Avenir Next.ttc',2),
            'headline':('Avenir Next Condensed.ttc',8),'mono':('SFNSMono.ttf',0)}[style]
    return ImageFont.truetype(FONT+file,size,index=n)


def write(d,xy,text,size,color=WHITE,style='bold',anchor='lm'):
    d.text(xy,text,font=face(size,style),fill=color,anchor=anchor)


def frame_clock(seconds):
    ms=round(seconds*1000)
    return f'{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}'


def captions(root):
    # Every caption boundary is anchored to a take. For a two-part take,
    # choose a quiet gap near the phrase boundary, then check it in the edit.
    keys = (HERE/'script.txt').read_text().splitlines()
    with wave.open(str(root/'heart.wav')) as audio:
        assert audio.getframerate()==24000 and audio.getnchannels()==1
        signal=audio.readframes(audio.getnframes())
    import hashlib
    pos=0
    cues=[]
    times=[]
    for i,line in enumerate(keys):
        text=line.replace('/', ' ').replace('|',' ')
        h=hashlib.sha256(json.dumps([heart.cache_key(),text]).encode()).hexdigest()
        with wave.open(str(root/'speech'/(h+'.wav'))) as take:
            raw=take.readframes(take.getnframes())
        assert signal[pos:pos+len(raw)]==raw
        begin=pos/48000
        times.append(begin)
        pos+=len(raw)
        end=pos/48000
        parts=line.split('|')
        cuts=[begin]
        if len(parts)>1:
            samples=np.frombuffer(raw,dtype='<i2').astype(float)/32768
            rms=np.sqrt(np.mean(samples[:len(samples)//240*240].reshape(-1,240)**2,axis=1))
            z=np.arange(len(rms))/100
            for k in range(1,len(parts)):
                expected=(end-begin-.30)*len('|'.join(parts[:k]))/len(line)
                cost=np.convolve(rms,np.ones(7)/7,mode='same')+0.042*(z-expected)**2
                cost[(z<.6)|(z>end-begin-.9)|(z<cuts[-1]-begin+.63)]=1e3
                cuts.append(begin+cost.argmin()/100)
        if i==5:
            cuts[1]=begin+2.88  # Short rest after the year.
        cuts.append(end)
        for start,stop,words in zip(cuts,cuts[1:],parts):
            assert stop-start>.55
            cues.append((start,stop,words.replace('/','\n')))
    assert pos==len(signal)
    times.append(pos/48000)
    return cues,times


def save_subtitles(root,cues):
    srt=''.join(f'{i}\n{frame_clock(a)} --> {frame_clock(b)}\n{line}\n\n'
                for i,(a,b,line) in enumerate(cues,1))
    (root/'The-Second-Look.srt').write_text(srt)


# Ink and paper details are generated locally at output resolution.
@lru_cache(None)
def paper():
    y,x=np.mgrid[:H,:W]
    r=((x-490)/970)**2+((y-690)/1360)**2
    v=np.random.default_rng(47).normal(0,2.85,(H,W))+9*(1-r)
    data=np.stack([v+11,v+16,v+18],axis=-1).clip(0,255).astype('uint8')
    im=Image.fromarray(data)
    d=ImageDraw.Draw(im)
    # The small eye echoes the screening exercise.
    x0,y0=100,153
    pts=[(x0+37*cos(a),y0+21*sin(a)*abs(sin(a))**.36) for a in np.linspace(0,2*pi,80)]
    d.polygon(pts,fill=GOLD)
    d.ellipse((x0-15,y0-15,x0+15,y0+15),fill=INK)
    d.ellipse((x0-6,y0-6,x0+6,y0+6),fill=GOLD)
    write(d,(157,154),'S C O U T',32)
    write(d,(1006,154),'FILM NOTES   /   01',25,WHITE,'mono','rm')
    d.line((66,211,1014,211),fill='#5f6869',width=2)
    return im


def section(i):
    if i<3: return ('A little','test',0)
    if i<5: return ('Did you','see it?',3)
    if i<7: return ('The factory','gate',5)
    if i<10:return ('A closer','look',7)
    if i<12:return ('The quick','turn',10)
    if i<16:return ('Against the','flow',12)
    if i<21:return ('The','approach',16)
    if i<23:return ('A second','look',21)
    return ('One more','look',23)


@lru_cache(None)
def layout(i):
    page=paper().copy()
    d=ImageDraw.Draw(page)
    title,accent,j=section(i)
    n=110
    title=title.upper()
    while face(n,'headline').getlength(title)+face(n,'italic').getlength(accent)>920:
        n-=2
    write(d,(64,349),title,n,WHITE,'headline','ls')
    x=64+face(n,'headline').getlength(title)+25
    write(d,(x,349),accent,n,GOLD,'italic','ls')
    return page


ACCENTS=['checked skirt.','basket','her.','dog?','completely','Lyon,','factory.',
         'feet,','chase scene.','slow','left.','heading right.','front wheel.','paws,','spins around,',
         'bike','turn','curb,','left.','wrong way.','split second,','cross.','left.','train station.',
         'rails','dark shape?','moment.','bigger,','bigger,','lap.','train.','dog?', 'factory.',
         'Same speed.', 'basket.', 'unsee']


@lru_cache(None)
def cap_image(k,txt):
    img=Image.new('RGBA',(1080,218))
    d=ImageDraw.Draw(img)
    ls=txt.splitlines()
    n=68
    while max(face(n).getlength(line) for line in ls)>858:
        n-=1
    y=111-(len(ls)-1)*41
    for line in ls:
        font=face(n)
        x=519-font.getlength(line)/2
        accent=ACCENTS[k]
        if accent in line:
            before,_,after=line.partition(accent)
            for word,c in [(before,WHITE),(accent,GOLD),(after,WHITE)]:
                write(d,(x,y),word,n,c)
                x+=font.getlength(word)
        else:
            write(d,(x,y),line,n)
        y+=82
    return img


def overlay(page,t,i,k,cue,times,info):
    d=ImageDraw.Draw(page)
    left,right=info
    write(d,(62,1288),left,28,MUTED,'medium')
    write(d,(1000,1288),right,26,GOLD,'mono','rm')
    a,b,line=cue
    cap=cap_image(k,line)
    page.paste(cap,(0,round(1344+12*(1-smooth(t,a,a+.13)))),cap)
    # A thin, divided running line shows time through the piece.
    x=64+935*t/times[-1]
    d.line((64,1623,999,1623),fill='#404649',width=5)
    d.line((64,1623,x,1623),fill=GOLD,width=5)
    for j in (7,12,16,21):
        xj=round(64+935*times[j]/times[-1])
        d.rectangle((xj-5,1617,xj+5,1630),fill=INK)
    return page

def curve(d,points,progress,arrow=False,color=GOLD,w=11):
    """A drawn line with a dark keyline for visibility against white clothing."""
    if progress<=0: return
    pts=points[:max(2,int(len(points)*clamp(progress)))]
    end=pts[-1]
    dx,dy=(end[0]-pts[-5][0],end[1]-pts[-5][1]) if len(pts)>5 else (1,1)
    norm=hypot(dx,dy) or 1
    x,y=dx/norm,dy/norm
    for ink,weight in [(INK,w+7),(color,w)]:
        d.line(pts,fill=ink,width=weight,joint="curve")
        if arrow and progress>.25:
            sx,sy=end
            wings=[(sx-34*x+21*y,sy-34*y-21*x),end,(sx-34*x-21*y,sy-34*y+21*x)]
            d.line(wings,fill=ink,width=weight,joint='curve')


def arrow(d,a,b,offset,p):
    x,y=a
    u,v=b
    path=[(x+(u-x)*s+4*s*(1-s)*offset[0],y+(v-y)*s+4*s*(1-s)*offset[1]) for s in np.linspace(0,1,70)]
    curve(d,path,p,True)


def ring(d,x,y,rx,ry,p):
    path=[(x+rx*cos(a),y+ry*sin(a)+4*cos(a)*sin(a*2)) for a in np.linspace(-2.13,4.42,160)]
    curve(d,path,p,w=10)


def annotate(shot,t,s,i,times):
    d=ImageDraw.Draw(shot)
    if i==0 and .15<t<2.12:
        # Lower-left edge of the checked skirt, clear of the paired faces.
        x,y=track(s,[(2.2,742,515),(3.1,754,562),(4,735,570),(4.5,713,604)])
        arrow(d,(x-257,y-124),(x,y),(-24,61),smooth(t,.15,.56))
    if i==1 and 2.38<t<3.9:
        x,y=track(s,[(4.4,843,609),(5.1,830,629),(5.7,792,645),(6.2,778,662)])
        ring(d,x,y,76,82,smooth(t,2.38,2.76))
    if i==7 and 20.46<t<22.19:
        arrow(d,(145,382),(326,712),(-46,33),smooth(t,20.46,20.97))
    if i==8 and t>23.15:
        # Points below are in the original 1364 x 1024 scan.
        x,y=track(s,[(6,342,748),(6.17,393,755),(6.31,448,775),(6.48,502,795),(6.60,528,799)])
        ring(d,x,y-196,197,160,smooth(t,23.15,23.45))
    if 25.75<=t<26.71:
        arrow(d,(843,394),(611,557),(6,48),smooth(t,25.75,26.06))
    if 26.75<=t<27.45:
        ring(d,503,751,65,50,smooth(t,26.75,27.00))
    if i==17:
        if t<51.18:
            p=smooth(t,49.16,50.64)
            for x,y,x1,y1 in [(0,702,807,351),(345,810,832,353)]:
                pts=[(x+(x1-x)*u,y+(y1-y)*u) for u in np.linspace(0,1,140)]
                curve(d,pts,p,w=6)
        elif t<52.93:
            x,y=track(s,[(4.5,871,322),(5.8,857,320),(6.5,842,321)])
            ring(d,x,y,65,80,smooth(t,51.18,51.49))


# Original screen-printed motion diagram. Positions are illustrative.
@lru_cache(None)
def city():
    bg=Image.new("RGB",(W,HEIGHT),NAVY)
    d=ImageDraw.Draw(bg)
    for x in range(0,W,45):
        for y in range(0,HEIGHT,45):
            d.ellipse((x-1,y-1,x+1,y+1),fill='#39616a')
    for y in range(225,322,8):
        d.line((0,y,W,y),fill='#23404d',width=2)
    for x,w,h in [(34,56,157),(262,45,127),(700,45,111),(760,45,140),(969,45,184)]:
        d.polygon([(x-4,290),(x+3,h),(x+w-3,h),(x+w+4,290)],fill='#2c515b')
        d.rectangle((x-2,h,x+w+2,h+9),fill=SEA)
        for y in [h+17,h+28]:d.line((x+2,y,x+w-2,y),fill=NAVY,width=4)
    for x in range(-35,1100,165):
        d.polygon([(x,329),(x,267),(x+164,197),(x+164,329)],fill='#37626a')
        d.line([(x,265),(x+164,195),(x+164,265)],fill=SEA,width=4)
        for j in range(5):
            a=x+12+j*30
            d.rectangle((a,277,a+18,310),fill='#1a3944')
            d.line((a,293,a+18,293),fill='#47727c',width=3)
    d.rectangle((0,324,W,HEIGHT),fill='#132b36')
    for y in [327,496,717]:
        d.line((0,y,W,y),fill='#63848a',width=3)
    for x in range(-20,1100,75):
        d.line((x,717,x-35,743),fill='#37505b',width=3)
    for y in range(745,810,9):d.line((0,y,W,y),fill='#1f3942')
    return bg


def bike(d,x,y,phase):
    # Spokes rotate according to the distance travelled by the wheel.
    for cx in (x-99,x+99):
        for i in range(12):
            a=phase+i*pi/6
            d.line((cx,y,cx+80*cos(a),y+80*sin(a)),width=2,fill='#a75c4c')
        d.ellipse((cx-83,y-83,cx+83,y+83),outline=RED,width=9)
        d.ellipse((cx-8,y-8,cx+8,y+8),fill=WHITE)
    def line(seq,c=RED,w=9):
        d.line([(x+p,y+q) for p,q in seq],fill=c,width=w,joint='curve')
    line([(-99,0),(-64,-119),(-77,-151),(-108,-151)],WHITE,8)
    line([(-67,-106),(36,-106),(99,0),(-5,0),(-67,-106)])
    line([(-5,0),(40,-137)])
    line([(16,-138),(60,-138)],WHITE,13)
    d.ellipse((x-24,y-19,x+14,y+19),outline=WHITE,width=5)
    a=phase*1.4
    line([(-5-30*cos(a),-30*sin(a)),(-5+30*cos(a),30*sin(a))],WHITE,4)


def dog(d,x,y,phase,dir):
    # Side-view running cycle with alternating limbs and a raised tail.
    def p(a,b):return (x+dir*a,y+b)
    def poly(vertices,c=GOLD):d.polygon([p(*v) for v in vertices],fill=c)
    def stroke(vertices,w,c):d.line([p(*v) for v in vertices],width=w,fill=c,joint='curve')
    bob=5*abs(sin(phase))
    y-=bob
    def leg(a,forward,angle,c):
        swing=sin(angle)
        lift=max(0,cos(angle))*18
        foot=a+32*swing
        knee=a+14*swing+(12 if forward else -12)
        poly([(a-14,-7),(a+13,0),(knee+5,30-lift/2),(foot+3,58+bob-lift),
              (foot+14,61+bob-lift),(foot+14,67+bob-lift),(foot-6,67+bob-lift),
              (knee-7,32-lift/2)],c)
    leg(-45,False,phase+pi,'#c18d37')
    leg(46,True,phase,'#c18d37')
    stroke([(-52,-14),(-83,-19),(-105,-36+7*cos(phase)),(-112,-58+9*cos(phase))],10,GOLD)
    poly([(-66,1),(-62,-18),(-48,-28),(15,-23),(48,-29),(69,-61),(88,-50),(73,1),
          (59,20),(35,18),(2,9),(-28,13),(-54,22)])
    leg(-47,False,phase,GOLD)
    leg(43,True,phase+pi,GOLD)
    poly([(56,-49),(63,-69),(87,-72),(97,-60),(119,-56),(115,-42),(98,-36),(78,-32)])
    poly([(60,-67),(74,-65),(66,-46),(44,-43),(37,-49)],'#c18d37')
    stroke([(54,-40),(79,-27)],7,RED)
    for a,b,r in [(88,-59,4),(117,-56,5)]:
        u,v=p(a,b)
        d.ellipse((u-r,v-r,u+r,v+r),fill=INK)


def diagram(t,times):
    im=city().copy()
    d=ImageDraw.Draw(im)
    age=t-times[12]
    write(d,(56,66),'MOTION STUDY',30,WHITE,'mono')
    for j in range(3):
        off=(age*15+120*j)%360
        d.line((690+off,79+j*18,780+off,79+j*18),fill='#517882',width=3)
    # Marching paper cut-outs describe the stream on the curb.
    for j in range(10):
        x=1160-(j*147+age*135)%1470
        if age<2 and x<815-700*age:continue
        a=age*7+j
        y=396-abs(sin(a))*4
        c=WHITE if j%3 else SEA
        for phase in (a,a+pi):
            u=x+sin(phase)*20
            d.line([(x,y+28),(u-4,y+57),(u,y+84),(u-9,y+84)],width=9,fill=c,joint='curve')
        d.ellipse((x-14,y-38,x+14,y-10),fill=c)
        d.line((x-23,y-29,x+21,y-29),fill=c,width=6)
        d.polygon([(x-12,y-8),(x+12,y-8),(x+21,y+47),(x-22,y+47)],fill=c)
        d.line([(x,y-3),(x+sin(a)*16,y+25),(x+sin(a)*24-7,y+33)],fill=INK,width=5)
    if 1.6<age<4.12:
        for j in range(3):
            x=860-295*j
            arrow(d,(x+95,182),(x-48,182),(0,0),smooth(age,1.6+j*.2,2+j*.2))
    arrival=times[13]-.53
    turn=times[15]-.22
    dx,dy=track(t,
                [(arrival,-132,626),(times[13]+1.05,149,626),(turn-2,315,626),(turn,449,626),(turn+2.5,-140,626)])
    bx,_=track(t,[(times[14]-1.0,1290,0),(turn,786,0),(turn+2.6,180,0)])
    if t>=arrival:
        if t<turn:
            for x in range(25,int(dx)-120,31):d.line((x,625,x+15,625),fill=GOLD,width=5)
        else:
            for j in range(3):
                d.line((dx+142,603+j*20,dx+215+25*sin(10*t+j),603+j*20),fill=GOLD,width=4)
        dog(d,dx,dy,age*9,1 if t<turn else -1)
    if t>=times[14]-1.0:
        bike(d,bx,635,bx/82)
    if abs(t-turn)<.37:
        for j in range(6):
            a=-2.3+j*.31
            r=18+smooth(t,turn-.37,turn+.37)*44
            d.line((548+r*cos(a),541+r*sin(a),548+(r+22)*cos(a),541+(r+22)*sin(a)),fill=WHITE,width=5)
    return im

# Only the sample uses these substitutions. Preserve source timing and files.
REPAIRS={117:116, 161:160, 222:221, 223:224}


def shots(cuts):
    # All coordinates use a 24 fps timebase. The final real-time pass matches
    # the opening exactly at "Same shot". Frame 162 gets a marked study pause.
    return [
        (0,cuts[7],'factory',54,1,'wide'),
        (cuts[7],cuts[8],'factory',103,.5,'wide'),
        (cuts[8],618,'factory',142,.25,'detail'),
        (618,656,'factory',162,0,'detail'),
        (656,cuts[11],'factory',163,.25,'detail'),
        (cuts[11],cuts[12],'factory',187,1,'wide'),
        (cuts[12],cuts[16],'art',0,1,'diagram'),
        (cuts[16],cuts[23]-42,'train',0,1,'train'),
        (cuts[23]-42,cuts[-1],'factory',12,1,'wide')
    ]


def source_frames(path,start,speed,framing,count):
    fx={'train':'crop=2640:1980:600:88,scale=1080:810:flags=lanczos',
        'wide':'scale=1080:810:flags=lanczos',
        'detail':'crop=1080:810:0:196'}[framing]
    def source_index(n):
        f=start+int(n*speed)
        return f if framing=='train' else REPAIRS.get(f,f)

    command=[ffmpeg(),'-v','error','-nostdin','-xerror','-protocol_whitelist','file',
             '-i',str(path),'-an','-vf',f'fps=24,trim=start_frame={start},'+fx,
             '-frames:v',str(source_index(count-1)-start+1),'-f','rawvideo','-pix_fmt','rgb24','pipe:1']
    with subprocess.Popen(command,stdout=subprocess.PIPE) as dec:
        previous=start-1
        try:
            for n in range(count):
                idx=source_index(n)
                while previous<idx:
                    buf=dec.stdout.read(W*HEIGHT*3)
                    if len(buf)!=W*HEIGHT*3:raise RuntimeError('Incomplete source frame')
                    previous+=1
                yield Image.frombytes('RGB',(W,HEIGHT),buf)
        finally:
            dec.stdout.close()
        if dec.wait():raise RuntimeError('Decode failed')


def render(root,filename):
    paths=originals(root)
    cues,times=captions(root)
    save_subtitles(root,cues)
    cuts=[round(a*FPS) for a in times]
    boundaries=[round(a*FPS) for a,b,line in cues]
    plan=shots(cuts)
    if cuts[8]!=538 or cuts[-1]!=1724:
        raise ValueError("Narration timing changed. Recheck the tracked cues.")
    chapters=[]
    out=root/filename
    tmp=out.with_suffix('.part.mp4')
    cmd=[ffmpeg(),'-y','-nostdin','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s','1080x1920',
         '-r','24','-i','pipe:0','-i',str(root/'heart.wav'),'-map','0:v','-map','1:a',
         '-vf','scale=out_color_matrix=bt709,format=yuv420p','-c:v','libx264','-preset','fast','-crf','17',
         '-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-threads','5',
         '-af','loudnorm=I=-17:TP=-2:LRA=9','-ar','48000','-c:a','aac','-b:a','144k',
         '-metadata','title=The Second Look | Scout • Private review',
         '-metadata','comment=Excerpts by Louis Lumière and the Lumière brothers. Kokoro Heart narration. Private draft.',
         '-movflags','+faststart',str(tmp)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as enc:
        for first,last,reel,start,speed,framing in plan:
            count=last-first
            chapters.append(dict(reel=reel,first_frame=first,end_frame=last,
                                 source_in_frame=start if reel!='art' else None,speed=speed,framing=framing))
            print(first,last,reel,count,flush=True)
            if reel!='art':
                seq=source_frames(paths[reel],start,speed,framing,count)
            else:
                seq=(diagram(f/FPS,times) for f in range(first,last))
            for j,im in enumerate(seq):
                f=first+j
                t=f/FPS
                i=bisect.bisect_right(cuts,f)-1
                k=bisect.bisect_right(boundaries,f)-1
                page=layout(section(i)[2]).copy()
                annotate(im,t,(start+int(j*speed))/FPS,i,times)
                page.paste(im,(0,TOP))
                if reel=='factory':
                    info=('Workers Leaving the Factory', 'LYON  1895' if speed==1 else (f'REPLAY  {speed}×' if speed else 'FRAME STUDY'))
                elif reel=='train':info=('Arrival of a Train','LA CIOTAT  1897')
                else:info=('Illustrated paths','LYON  /  DIAGRAM')
                overlay(page,t,i,k,cues[k],times,info)
                enc.stdin.write(page.tobytes())
        enc.stdin.close()
        if enc.wait():raise RuntimeError('Encoding failed')
    subprocess.run([ffmpeg(),'-v','error','-xerror','-i',str(tmp),'-map','0:a','-map','0:v','-f','null','-'],check=True)
    tmp.replace(out)
    (out.with_suffix('.json')).write_text(json.dumps(dict(private_review=True,release_approved=False,
            source_hashes=FINGERPRINT,factory_repairs=REPAIRS,voice=heart.cache_key(),frames=cuts[-1],fps=FPS,
            shots=chapters,sha256=digest(out)),indent=2))


if __name__=='__main__':
    os.umask(0o077)
    render(Path(sys.argv[1]),sys.argv[2])
