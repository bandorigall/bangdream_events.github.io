# 애니플러스 MyGO 콜라보 카페(2026.12~) 썸네일 크롭. 좌표는 '표시 좌표' × 배율
from PIL import Image
S='mygocafe2612/source/'; T='mygocafe2612/thumb/'
J={'menu.jpg':(1.0,{
 'd_soyo':(300,1330,540,1560),'d_taki':(660,1320,910,1560),'d_anon':(175,1640,350,1910),
 'd_tomori':(490,1650,660,1910),'d_rana':(795,1650,965,1910),'t_can':(1075,1440,1535,1760),
 's_soyo':(450,2110,720,2380),'s_taki':(980,2085,1225,2380),'s_anon':(140,2330,465,2600),
 's_tomori':(700,2330,975,2590),'s_rana':(1265,2290,1475,2600)}),
 'gift_special.jpg':(1684/1512,{'sp_omu':(30,1080,790,1600),'sp_plate':(1060,955,1415,1175),
 'b_postcard':(385,195,1125,610),'b_sticker':(115,1880,710,2110),'b_poster':(825,1835,1375,2150)}),
 'goods1.jpg':(1684/1586,{'g_badge':(185,175,630,710),'g_cleaner':(880,215,1485,690),'g_keyholder':(150,945,660,1480),
 'g_pad':(935,1005,1430,1405),'g_ministand':(60,1810,740,2170),'g_stand':(845,1740,1540,2290)}),
 'goods2.jpg':(1.0,{'g_mug':(55,200,795,740),'g_pcbook':(930,45,1570,765),'g_slogan':(70,1115,780,1430),'g_tshirt':(890,1025,1615,1525)})}
import os; os.chdir(os.path.dirname(os.path.abspath(__file__)))
for f,(k,boxes) in J.items():
  im=Image.open(S+f).convert('RGB')
  for n,b in boxes.items():
    c=im.crop(tuple(int(v*k) for v in b)); c.thumbnail((220,220),Image.LANCZOS)
    bg=Image.new('RGB',(220,220),im.getpixel((int(b[0]*k)+3,int(b[1]*k)+3)))
    bg.paste(c,((220-c.width)//2,(220-c.height)//2)); bg.save(T+n+'.jpg',quality=82)
