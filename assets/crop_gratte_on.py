# 아워 노트 그라떼(한국 animate cafe 공식 메뉴판 hd2.jpg) 썸네일 크롭. 좌표 = 표시좌표 × 1.3484
from PIL import Image, ImageDraw
import os; os.chdir(os.path.dirname(os.path.abspath(__file__)))
k=3096/2296; im=Image.open('gratte_on/source/hd2.jpg').convert('RGB'); T='gratte_on/thumb/'
def save(box,name,size=220,circle=False):
    c=im.crop(tuple(int(v*k) for v in box)); c.thumbnail((size,size),Image.LANCZOS)
    bg=Image.new('RGB',(size,size),(255,255,255)); bg.paste(c,((size-c.width)//2,(size-c.height)//2)); bg.save(T+name+'.jpg',quality=84)
xs=[222,410,598,786,974]; ys=[678,862,1046,1230,1414]; r=84
for j,y in enumerate(ys):
    for i,x in enumerate(xs): save((x-r,y-r,x+r,y+r),f'd{j*5+i+1:02d}',160)
save((1395,95,1565,295),'m_latte'); save((1660,95,1840,285),'m_cookie'); save((1930,95,2105,295),'m_ice')
for n,b in enumerate([(1275,617,1673,895),(1693,617,2092,895),(1275,920,1673,1198),(1693,920,2092,1198),(1275,1223,1673,1502)]):
    save(b,f'b{n+1}',300)
