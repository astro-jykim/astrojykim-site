"""Panels of the research summary figure (templates/_summary.html), cut from assets/img/research/figure-1.png:
the printed labels are filled in from the pixels around them, the panels are enlarged 2x (Lanczos), and the
photo-hadronic diagram is redrawn as SVG. Needs numpy, scipy and Pillow. Run from the repository folder."""
import numpy as np, math
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage as nd
src=Image.open('assets/img/research/figure-1.png').convert('RGB'); A=np.asarray(src).astype(float).copy()
rng=np.random.default_rng(1)
def fill(mask,box):
    x0,y0,x1,y1=box; p=14; X0,Y0,X1,Y1=max(0,x0-p),max(0,y0-p),min(A.shape[1],x1+p),min(A.shape[0],y1+p)
    a=A[Y0:Y1,X0:X1]; m=np.zeros(a.shape[:2],bool); m[y0-Y0:y1-Y0,x0-X0:x1-X0]=mask
    idx=nd.distance_transform_edt(m,return_distances=False,return_indices=True); b=a[idx[0],idx[1]].copy()
    k=np.array([[0,1,0],[1,0,1],[0,1,0]])/4
    for _ in range(600):
        for c in range(3):
            s=nd.convolve(b[...,c],k,mode='nearest'); b[...,c][m]=s[m]
    b[m]+=rng.normal(0,2.0,(m.sum(),1)); A[Y0:Y1,X0:X1]=np.clip(b,0,255)
def untext(box,thr=165,sat=38,grow=3):
    x0,y0,x1,y1=box; a=A[y0:y1,x0:x1]; mn,mx=a.min(2),a.max(2)
    fill(nd.binary_dilation((mn>thr)&(mx-mn<sat),iterations=grow),box)
for b in [(143,250,199,293),(320,176,377,222),(866,281,924,330),(502,378,559,426)]: untext(b,150,60,3)
fill(np.ones((29,50),bool),(94,54,144,83)); A[626:660,95:525]=A[660:661,95:96]
for b in [(1784,36,2027,114),(1672,273,2028,349),(1666,556,2029,630)]: untext(b,170,45,3)
untext((903,704,1206,746),140,50,4)
bx=(1634,676,1818,848); a=A[bx[1]:bx[3],bx[0]:bx[2]]; yy,xx=np.mgrid[bx[1]:bx[3],bx[0]:bx[2]]
near=np.abs((xx-1640)*(683-843)-(yy-843)*(1806-1640))/math.hypot(166,160)<9; near|=(xx>1780)&(yy<706)
fill(nd.binary_dilation(near&(a[...,0]>90)&(a[...,2]<a[...,1]-22),iterations=2)&(near|(yy<706)),bx)
untext((1464,684,1846,766),125,55,4)
im=Image.fromarray(A.astype('uint8'))
def out(name,box,sharp=True,draw=None):
    c=im.crop(box); c=c.resize((c.width*2,c.height*2),Image.LANCZOS)
    if draw: draw(c,box)
    if sharp: c=c.filter(ImageFilter.UnsharpMask(2.2,70,2))
    c.save(f'assets/img/research/summary/{name}.jpg',quality=86,optimize=True,progressive=True); print(name,c.size)
def arrow(c,box):
    k=4; o=Image.new('RGBA',(c.width*k//2,c.height*k//2)); d=ImageDraw.Draw(o); f=lambda x,y:((x-box[0])*k,(y-box[1])*k)
    d.line([f(1817.4,676),f(1817.4,770)],fill=(205,205,210,255),width=6)
    d.line([f(1640,843),f(1806,683)],fill=(255,241,45,255),width=int(4.6*k)); d.polygon([f(1816,673),f(1793,680),f(1808,696)],fill=(255,241,45,255))
    o=o.resize(c.size,Image.LANCZOS); c.paste(o,(0,0),o)
out('universe',(0,78,1042,655)); out('alma',(1604,27,2026,256)); out('icecube',(1604,267,2031,435)); out('ska',(1604,449,2030,639))
out('p1',(37,706,604,987),False); out('p2',(795,713,1307,993)); out('p3',(1453,676,2021,993),True,arrow)

# ---- vector copy of the photo-hadronic diagram, in the pixel frame of the 4x crop
G,R,B,P='#2f8f2a','#c62828','#17178a','#a326b5'; o=[]
def head(x,y,a,c,L=46,W=15):
    ca,sa=math.cos(a),math.sin(a); pts=[(x,y),(x-L*ca+W*sa,y-L*sa-W*ca),(x-L*ca-W*sa,y-L*sa+W*ca)]
    o.append(f'<path fill="{c}" d="M'+' L'.join(f'{u:.0f} {v:.0f}' for u,v in pts)+'Z"/>')
def line(x0,y0,x1,y1,c,w=6,L=46,W=15):
    a=math.atan2(y1-y0,x1-x0); o.append(f'<path stroke="{c}" stroke-width="{w}" d="M{x0} {y0}L{x1-L*.8*math.cos(a):.0f} {y1-L*.8*math.sin(a):.0f}"/>'); head(x1,y1,a,c,L,W)
def curve(d,x,y,a,c): o.append(f'<path stroke="{c}" stroke-width="6" d="{d}"/>'); head(x,y,a,c)
def wave(x0,y0,x1,y1,n,amp=8):
    a=math.atan2(y1-y0,x1-x0); D=math.hypot(x1-x0,y1-y0)-34; q=[]
    for i in range(n*10+1):
        t=i/(n*10); s=amp*math.sin(2*math.pi*n*t); q.append(f'{x0+D*t*math.cos(a)-s*math.sin(a):.1f} {y0+D*t*math.sin(a)+s*math.cos(a):.1f}')
    o.append(f'<path stroke="{R}" stroke-width="5.5" d="M'+' L'.join(q)+'"/>'); head(x1,y1,a,R,42,14)
def txt(x,y,s,c='#111',z=70,w=400): o.append(f'<text x="{x}" y="{y}" fill="{c}" stroke="none" font-size="{z}" font-weight="{w}">{s}</text>')
sup=lambda s:f'<tspan dy="-24" font-size="56">{s}</tspan>'
for l in [(28,397,237,367),(335,353,520,328),(608,315,1022,260),(1245,226,1535,185),(28,445,372,492),(540,516,1702,680)]:
    o.append('<path stroke="#a59c92" stroke-width="4" d="M{} {}L{} {}"/>'.format(*l))
curve('M38 422C110 428 140 410 178 375',208,353,-.65,G); line(230,409,375,409,G); line(403,408,583,378,G)
wave(100,422,240,510,4); wave(245,505,392,420,4); wave(408,425,567,490,4)
line(620,447,855,430,B); line(877,417,1075,353,B); line(877,434,958,465,B); wave(713,530,850,440,4); wave(973,467,1150,482,4); wave(960,480,1410,757,11)
curve('M1158 485C1200 478 1225 455 1248 438',1275,420,-.6,G); curve('M1158 485C1200 495 1220 520 1240 537',1267,560,.72,G)
line(1110,382,1345,367,B); wave(1217,265,1340,352,3); line(1370,352,1515,310,B); line(1363,370,1573,398,B); line(1518,297,1718,198,P,10,76,26); line(1530,313,1620,333,G)
for x,y in [(90,342),(255,378),(527,358)]: txt(x,y,'e'+sup('−'),G,84)
txt(1292,490,'e'+sup('+'),G,84); txt(1292,602,'e'+sup('−'),G,84); txt(1628,395,'μ',G,84)
txt(657,395,'p',B,90); txt(892,350,'p',B,90); txt(846,542,'π'+sup('0'),B,88); txt(1352,306,'π'+sup('+'),B,88); txt(1758,246,'ν',P,104,600)
for x,y,s in [(48,578,'synchr.'),(370,542,'GeV'),(596,622,'synchr.'),(1008,222,'synchr.'),(1450,782,'PeV')]: txt(x,y,f'γ<tspan dy="30" font-size="60">{s}</tspan>',R,84)
txt(66,140,'Synchrotron'); txt(150,212,'Radiation'); txt(318,686,'Inverse'); txt(292,758,'Compton')
txt(648,205,'pγ → π'+sup('0')+'<tspan dy="24"> p</tspan>'); txt(1105,108,'pγ → π'+sup('+')+'<tspan dy="24">n</tspan>')
svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="28 17 1874 845" fill="none" stroke-linecap="round" stroke-linejoin="round" font-family="Inter, Helvetica Neue, Helvetica, Arial, sans-serif" role="img" aria-label="Photon and neutrino production in a jet: synchrotron radiation, inverse Compton scattering, and proton-photon interactions that make pions, gamma rays and neutrinos"><rect x="28" y="17" width="1874" height="845" fill="#fff"/>'+''.join(o).replace('<path stroke','<path fill="none" stroke')+'</svg>'
open('templates/_photohadronic.svg','w').write(svg)
