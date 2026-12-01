# AGF KOREA 2026 물판 썸네일 크롭
# 원본: source/bushi_goods1.jpg, bushi_goods2.jpg (bushiroad.com 부스 페이지, 3492x4945)
#       source/ournotes_goods.jpg (방갤 6707676 = @bangdreamon_KR 11/20 공지, 750x7500)
import os
from PIL import Image

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'agf2026')
S, T = os.path.join(D, 'source'), os.path.join(D, 'thumb')
os.makedirs(T, exist_ok=True)

def save(im, box, name):
    c = im.crop(box)
    c.thumbnail((240, 240))
    bg = Image.new('RGB', (240, 240), 'white')
    bg.paste(c, ((240 - c.width) // 2, (240 - c.height) // 2))
    bg.save(os.path.join(T, name + '.jpg'), quality=86)

# 부시로드 라인업: 머리말 600px 아래 4행(행 높이 1086), 셀 안 이미지 영역만
COL3 = [(81, 1166), (1203, 2288), (2324, 3409)]
COL4 = [(81, 885), (922, 1726), (1763, 2567), (2604, 3409)]
def cell(r, cols, c):
    y = 600 + r * 1086
    return (cols[c][0] + 20, y + 205, cols[c][1] - 20, y + 765)

g1 = Image.open(os.path.join(S, 'bushi_goods1.jpg')).convert('RGB')
names1 = ['kd_plush', 'kd_stand', 'kd_clip',
          'kd_keyholder', 'kd_split', 'kd_badgeset',
          'mg_diorama', 'mg_pouch', 'mg_stand',
          'mg_sns', 'mg_clearfile', 'mg_block']
for k, n in enumerate(names1):
    save(g1, cell(k // 3, COL3, k % 3), n)

g2 = Image.open(os.path.join(S, 'bushi_goods2.jpg')).convert('RGB')
names2 = ['mg_bigholo', 'mg_square', 'mg_badge',
          'mg_ticket', 'mg_bromide', 'on_panel',
          'on_stand', 'on_keyholder', 'on_namebadge']
for k, n in enumerate(names2):
    save(g2, cell(k // 3, COL3, k % 3), n)
for c, n in enumerate(['on_clearfile', 'on_block', 'on_shikishi', 'on_holobadge']):
    save(g2, cell(3, COL4, c), n)

# 아워 노트 부스 공지(750폭)
on = Image.open(os.path.join(S, 'ournotes_goods.jpg')).convert('RGB')
boxes = {
    'onb_petcard':  (60, 1290, 690, 1740),
    'onb_bigbadge': (100, 2960, 650, 3300),
    'onb_cardcase': (60, 3530, 690, 3950),
    'onb_live1':    (60, 4135, 355, 4425),
    'onb_live2':    (395, 4135, 690, 4425),
    'onb_kv1':      (60, 4615, 355, 4905),
    'onb_kv2':      (395, 4615, 690, 4905),
    'onb_p_mygo':   (80, 5090, 245, 5280),
    'onb_p_ave':    (300, 5090, 470, 5280),
    'onb_p_mgd':    (505, 5090, 695, 5280),
    'onb_p_mill':   (145, 5440, 335, 5630),
    'onb_p_dumb':   (410, 5440, 600, 5630),
    'onb_tote':     (60, 5795, 690, 6220),
}
for n, b in boxes.items():
    save(on, b, n)
print('ok', len(os.listdir(T)))

# 부시로드 크리에이티브 프레젠스 월드 부스(C01) 선행판매 — @BushiCreativeKR 12/1 (방갤 6744924)
# 원본 3277x4096 → 1600폭으로 줄여 source/bc_goods1~3.jpg 저장. 박스는 1725폭 화면 좌표 ×1.9
BC = {
    'bc_goods1': ('bc_raw1.jpg', {
        'bc_on_diorama': (70, 460, 585, 900), 'bc_on_clearfile': (605, 460, 1120, 900),
        'bc_casual_mygo': (1140, 460, 1655, 900), 'bc_casual_ave': (70, 1030, 850, 1490),
        'bc_casual_mgd': (872, 1030, 1655, 1490), 'bc_casual_mill': (70, 1620, 850, 2080),
        'bc_casual_dumb': (872, 1620, 1655, 2080)}),
    'bc_goods2': ('bc_raw2.jpg', {
        'bc_mm_tee': (70, 430, 585, 1040), 'bc_mm_metal': (605, 430, 1120, 1040),
        'bc_mm_towel': (1140, 430, 1655, 1040), 'bc_ave_blanket': (70, 1150, 1655, 2070)}),
    'bc_goods3': ('bc_raw3.jpg', {
        'bc_ro_diorama': (70, 430, 1120, 1040), 'bc_ro_towel': (1140, 430, 1655, 1040),
        'bc_ro_tee': (70, 1150, 1655, 2070)}),
}
for out, (raw, boxes) in BC.items():
    p = os.path.join(S, raw)
    if not os.path.exists(p):
        continue
    im = Image.open(p).convert('RGB')
    for n, b in boxes.items():
        save(im, tuple(int(v * 1.9) for v in b), n)
    im.thumbnail((1600, 2000)); im.save(os.path.join(S, out + '.jpg'), quality=85)
    os.remove(p)
