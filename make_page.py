import csv
import json
from datetime import datetime, timedelta
import urllib.parse

def build_events_data(csv_filename):
    """CSV 한 개를 읽어 events_data 리스트로 변환한다.
    해외용 CSV처럼 '네이버지도'/'다음지도' 열이 없어도 안전하게 동작한다.
    (해당 열이 없으면 map_targets에 n_link/k_link가 비어 버튼이 자동으로 안 나온다)
    """
    events_data = []

    raw_rows = []
    try:
        with open(csv_filename, newline='', encoding='utf-8-sig') as csvfile:  # -sig: BOM이 붙어도 첫 헤더('이벤트명')가 깨지지 않게
            reader = csv.DictReader(csvfile)
            for row in reader:
                raw_rows.append(row)
    except FileNotFoundError:
        print(f"[i] CSV file not found (skipped): {csv_filename}")
        return events_data

    # [정렬 로직] '시작기간' 열을 기준으로 정렬
    raw_rows.sort(key=lambda x: x.get('시작기간', '9999-12-31').strip())

    # 정렬된 데이터를 바탕으로 events_data 생성
    for idx, row in enumerate(raw_rows):
        title = row.get('이벤트명', '')
        start = row.get('시작기간', '').strip()
        end = row.get('종료기간', '').strip()
        raw_location = row.get('장소', '')
        main_link_raw = row.get('통합정보모음', '')
        note = row.get('비고', '')

        # 날짜 포맷팅
        try:
            end_date_obj = datetime.strptime(end, "%Y-%m-%d").date()
            cal_end = (end_date_obj + timedelta(days=1)).strftime("%Y-%m-%d")
        except ValueError:
            cal_end = end

        # -----------------------------------------------------------
        # [변경됨] JSON 형식의 문자열을 리스트로 변환
        # -----------------------------------------------------------
        # 변경 - JSON 파싱 실패 시 평문 문자열도 리스트로 감싸서 반환
        def safe_json_load(text):
            if not text or text.strip() == '': return []
            try:
                result = json.loads(text)
                return result if isinstance(result, list) else [result]
            except json.JSONDecodeError:
                return [text.strip()]  # ← "검색", "37.5, 127.0" 같은 평문도 처리

        # 통합정보모음: 단일 URL 또는 리스트. "라벨|URL" 형식이면 버튼 이름에 라벨 사용
        def parse_main_links(text):
            out = []
            for it in safe_json_load(text):
                if isinstance(it, str) and '|' in it:
                    lbl, _, u = it.partition('|')
                    out.append({'label': lbl.strip(), 'url': u.strip()})
                else:
                    out.append({'label': '', 'url': it})
            return out
        main_links = parse_main_links(main_link_raw)
        # 예매처: 통합정보모음과 동일 형식("라벨|URL" 또는 리스트). 별도 예매 버튼으로 노출
        ticket_links = parse_main_links(row.get('예매처', ''))

        naver_links = safe_json_load(row.get('네이버지도', '[]'))
        kakao_links = safe_json_load(row.get('다음지도', '[]'))
        coord_strs = safe_json_load(row.get('좌표', '[]'))
        
        # 장소 이름 분리
        loc_names = [x.strip() for x in raw_location.split(',')]

        # 데이터 중 가장 긴 길이를 기준으로 반복 (링크가 3개면 3번, 1개면 1번)
        max_len = max(len(naver_links), len(kakao_links), len(coord_strs), len(loc_names), 1)

        map_targets = []
        
        for i in range(max_len):
            # 1. 장소 이름 매칭
            if i < len(loc_names):
                loc_name = loc_names[i]
            else:
                # 이름이 모자르면 첫 번째 이름을 쓰거나 '장소 N'으로 표기
                loc_name = loc_names[0] if loc_names else f"장소 {i+1}"

            # 2. 링크 매칭
            raw_n = naver_links[i] if i < len(naver_links) else ''
            raw_k = kakao_links[i] if i < len(kakao_links) else ''

            encoded_loc = urllib.parse.quote(loc_name)

            n_link = f"https://map.naver.com/p/search/{encoded_loc}" if raw_n == '검색' else raw_n
            k_link = f"https://map.kakao.com/?q={encoded_loc}"       if raw_k == '검색' else raw_k

            # 3. 좌표 파싱 (문자열 "37.5, 127.0" -> float 변환)
            lat, lng = None, None
            if i < len(coord_strs):
                c_str = coord_strs[i]
                if c_str and ',' in c_str:
                    try:
                        lat_str, lng_str = c_str.split(',')
                        lat = float(lat_str)
                        lng = float(lng_str)
                    except ValueError:
                        pass

            # 유효한 정보가 하나라도 있으면 추가
            if n_link or k_link or (lat and lng):
                map_targets.append({
                    'name': loc_name,
                    'n_link': n_link,
                    'k_link': k_link,
                    'lat': lat,
                    'lng': lng
                })
        # -----------------------------------------------------------

        events_data.append({
            'id': idx,
            'title': title,
            'start': start,
            'end': end,
            'cal_end': cal_end,
            'location_text': raw_location,
            'map_targets': map_targets,
            'main_links': main_links,
            'ticket_links': ticket_links,
            'note': note,
            # 콜라보 카페 이벤트에만 굿즈/메뉴 계산기 버튼을 노출
            'has_goods': ('콜라보 카페' in title),
            # 코믹월드 335(아워 노트 ZA02 부스)에만 부스 가이드 버튼을 노출
            # (사설 부스 행은 공식 굿즈 데이터와 무관하므로 '아워 노트' 조건으로 배제)
            'has_cw': ('코믹월드 335' in title and '아워 노트' in title),
            # 코믹월드 WINTER 2026 — 뱅드림 관련 부스 위치 배치도 (comicw.net/map 좌표)
            'has_cwmap': ('코믹월드 WINTER 2026' in title),
            # 카드 게임 페스티벌 2026 in KOREA — 무겐다이 뮤타입 물판/추첨 계산기
            'has_cgf': ('카드 게임 페스티벌' in title),
            # AGF KOREA 2026 — 부시로드 부스(사인회 추첨) / 아워 노트 부스 물판 계산기
            'has_agf': ('AGF KOREA 2026' in title),
            # 애니플러스 MyGO 콜라보 카페(2026.12~) — 메뉴판형 계산기
            'has_mgc': ("It's MyGO!!!!!」 콜라보 카페" in title),
            # 아워 노트 그라떼(한국 animate cafe 3점) — 도안 25종 메뉴판
            # 무지카 극장판 그라떼(2026.12.26~) — 같은 메뉴판 모달, 데이터만 'am'
            'has_gon': ('on' if title == '아워 노트 그라떼' else
                        'am' if ('prima aurora' in title and '그라떼' in title) else '')
        })

    return events_data


def generate_final_page(korea_csv, overseas_csv, output_filename):
    # 1. 현재 시간 (생성 시점 기록용)
    now = datetime.now()
    current_time_str = now.strftime("%Y.%m.%d %H:%M:%S")

    # 한국 / 해외 두 데이터셋 빌드
    korea_events = build_events_data(korea_csv)
    overseas_events = build_events_data(overseas_csv)

    # JSON 데이터 생성
    json_korea = json.dumps(korea_events, ensure_ascii=False)
    json_overseas = json.dumps(overseas_events, ensure_ascii=False)

    # -----------------------------------------------------------
    # 콜라보 카페 굿즈/메뉴 계산기 데이터
    # cat: 분류 / thumb: 썸네일 / full: 원본(라이트박스용)
    # -----------------------------------------------------------
    T = 'assets/cafe/thumb/'
    S = 'assets/cafe/source/'
    cafe_goods = [
        {'id': 'drink_star',  'cat': '메뉴', 'name': '마이고의 별을 향한 드링크',        'price': 6900,  'thumb': T+'menu_drink_star.jpg',  'full': S+'menu.jpg'},
        {'id': 'drink_cross', 'cat': '메뉴', 'name': '마이고 아베무지카 교차하는 운명의 드링크', 'price': 6900, 'thumb': T+'menu_drink_cross.jpg', 'full': S+'menu.jpg'},
        {'id': 'drink_grail', 'cat': '메뉴', 'name': '아베무지카의 성배 드링크',          'price': 6900,  'thumb': T+'menu_drink_grail.jpg', 'full': S+'menu.jpg', 'bday': True},
        {'id': 'parfait',     'cat': '메뉴', 'name': '푸른 하늘의 나침반 파르페',         'price': 9900,  'thumb': T+'menu_parfait.jpg',     'full': S+'menu.jpg'},
        {'id': 'burger',      'cat': '메뉴', 'name': '개연의 만찬 햄버거',               'price': 13900, 'thumb': T+'menu_burger.jpg',      'full': S+'menu.jpg', 'bday': True},
        {'id': 'badge',       'cat': '굿즈', 'name': '트레이딩 캔뱃지 (10종 랜덤)',      'price': 8000,  'thumb': T+'goods_badge.jpg',      'full': S+'goods_badge_keyring.jpg'},
        {'id': 'keyring',     'cat': '굿즈', 'name': '트레이딩 CD형 키링 (10종 랜덤)',   'price': 13900, 'thumb': T+'goods_keyring.jpg',    'full': S+'goods_badge_keyring.jpg'},
        {'id': 'stand',       'cat': '굿즈', 'name': '아크릴 스탠드 (10종)',            'price': 18900, 'thumb': T+'goods_stand.jpg',      'full': S+'goods_stand_block.jpg', 'bday': '돌로리스 선택 시'},
        {'id': 'block',       'cat': '굿즈', 'name': '아크릴 블록 (2종)',              'price': 34900, 'thumb': T+'goods_block.jpg',      'full': S+'goods_stand_block.jpg', 'bday': '아베무지카 · 확인필요'},
    ]
    cafe_goods_json = json.dumps(cafe_goods, ensure_ascii=False)
    # 특전 안내 이미지 (라이트박스로 열어 확인)
    cafe_bonus = {
        'coaster': S+'bonus_coaster.jpg',          # 메뉴 구매 특전(코스터·돌로리스 생일)
        'postcard_poster': S+'bonus_postcard_poster.jpg',  # 4만/8만 엽서·포스터
    }
    cafe_bonus_json = json.dumps(cafe_bonus, ensure_ascii=False)

    # -----------------------------------------------------------
    # 코믹월드 335 일산 · 아워 노트 ZA02 부스 데이터
    # 출처: 공식 X(@bangdreamon_KR) 2026-08-07 참가 정보 공개 이미지 2장
    # CT/CS: 크롭 썸네일 / 원본(라이트박스)
    # -----------------------------------------------------------
    CT = 'assets/comicw335/thumb/'
    CS = 'assets/comicw335/source/'
    # 캐릭터 아크릴 스탠드 25종 (공지 이미지 배치 순서 = 밴드 순서)
    cw_chars = [
        ('takamatsu_tomori', '타카마츠 토모리'), ('chihaya_anon', '치하야 아논'),
        ('kaname_rana', '카나메 라나'),          ('nagasaki_soyo', '나가사키 소요'),
        ('shiina_taki', '시이나 타키'),          ('misumi_uika', '미스미 우이카'),
        ('wakaba_mutsumi', '와카바 무츠미'),     ('yahata_umiri', '야하타 우미리'),
        ('yutenji_nyamu', '유텐지 냐무'),        ('togawa_sakiko', '토가와 사키코'),
        ('nakamachi_arare', '나카마치 아라레'),  ('miyanaga_nonoka', '미야나가 노노카'),
        ('minetsuki_ritsu', '미네츠키 리츠'),    ('fuji_miyako', '후지 미야코'),
        ('sengoku_yuno', '센고쿠 유노'),         ('shiomi_hotaru', '시오미 호타루'),
        ('izawa_natsume', '이자와 나츠메'),      ('kotohira_nagi', '코토히라 나기'),
        ('hamasaki_mahoro', '하마사키 마호로'),  ('izumi_houka', '이즈미 호우카'),
        ('suga_raika', '스가 라이카'),           ('mahashi_miku', '마하시 미쿠'),
        ('yakura_yomogi', '야쿠라 요모기'),      ('umezato_chieri', '우메자토 치에리'),
        ('shinomiya_shizuku', '시노미야 시즈쿠'),
    ]
    cw_goods = [
        {'id': 'acryl_' + cid, 'cat': '캐릭터 아크릴 스탠드 (₩24,000 · 총 25종)',
         'name': kname, 'price': 24000, 'size': '본체 약 W80×H150mm / 받침대 약 W60×H45mm',
         'thumb': CT + 'acryl_' + cid + '.jpg', 'full': CS + 'sale.jpg'}
        for cid, kname in cw_chars
    ] + [
        {'id': 'acryl_bg', 'cat': '그 외 판매 굿즈', 'name': '배경 아크릴 스탠드 (1종)',
         'price': 26000, 'size': '약 W210×H150mm',
         'thumb': CT + 'acryl_background.jpg', 'full': CS + 'sale.jpg'},
        {'id': 'holderfile', 'cat': '그 외 판매 굿즈', 'name': '홀더파일 (1종)',
         'price': 6000, 'size': 'A4',
         'thumb': CT + 'holderfile.jpg', 'full': CS + 'sale.jpg'},
    ]
    # 현장 이벤트: 조건 체크 → 받을 수 있는 증정 굿즈 자동 계산
    cw_missions = [
        {'id': 'preorder', 'label': '사전예약 완료 화면 인증',
         'desc': '부스에서 사전예약 완료 화면을 보여주면 증정',
         'gives': [['hologram', 1]]},
        {'id': 'sns', 'label': '부스 사진·영상 SNS 업로드',
         'desc': '#뱅드림 #아워노트 해시태그와 함께 업로드 시 추가 증정',
         'gives': [['hologram', 1]]},
        {'id': 'live_join', 'label': '프리 라이브 참가 (공식 계정 팔로우)',
         'desc': '플랫폼 무관 공식 계정 팔로우 + 게임 내 프리 라이브 도전',
         'gives': [['hologram', 1]]},
        {'id': 'live_fc', 'label': '프리 라이브 풀 콤보(FC) 달성',
         'desc': '난이도와 관계없이 FC 달성 시 추가 증정',
         'gives': [['holderfile', 1]]},
        {'id': 'live_fc27', 'label': '난이도 27 이상 + 풀 콤보(FC)',
         'desc': '고난도 FC 달성 시 추가 증정',
         'gives': [['diary', 1]]},
    ]
    cw_prizes = {
        'hologram':   {'name': '아워 노트 보컬 홀로그램 티켓 (무작위 1종)', 'thumb': CT + 'prize_hologram.jpg'},
        'holderfile': {'name': '아워 노트 보컬 홀더파일 (무작위 1종)',      'thumb': CT + 'prize_holderfile.jpg'},
        'diary':      {'name': '아워 노트 밴드 다이어리 (무작위 1종)',      'thumb': CT + 'prize_diary.jpg'},
    }
    cw_info = {
        'booth': 'ZA02',
        'place': '일산 킨텍스 제1전시장',
        'date': '2026.08.15(토) ~ 08.16(일)',
        'limit': 5,
        'event_img': CS + 'event.jpg',
        'sale_img': CS + 'sale.jpg',
        'rules': [
            '현장 판매 구역 혼잡 방지를 위해 구매 시간을 적절히 분산해 주세요.',
            '1인 1회 대기 기준, <b>품목별 최대 5개</b>까지 구매 가능합니다.',
            '상품은 매일 준비된 수량 한정 판매이며, 당일 품절분은 다음 날 재입고될 수 있습니다.',
            '결제 후 현장에서 상품 상태 확인 필수 · <b>부스를 벗어난 이후에는 교환/환불 불가</b>입니다.',
            '이벤트 증정 굿즈도 매일 수량이 한정되어 있으며 선착순 증정입니다.',
        ],
    }
    cw_json = json.dumps({'goods': cw_goods, 'missions': cw_missions,
                          'prizes': cw_prizes, 'info': cw_info}, ensure_ascii=False)

    # -----------------------------------------------------------
    # 카드 게임 페스티벌 2026 in KOREA · 무겐다이 뮤타입 물판 데이터
    # 출처: 공식 X(@BUSHIASIA_KR) 2026-08-19 굿즈 라인업/추첨 안내 이미지 2장
    # 굿즈 3만원 구매당 퀴즈쇼&사인회 추첨권 1회(최대 5회) → 자동 계산
    # -----------------------------------------------------------
    GT = 'assets/cgf2026/thumb/'
    GS = 'assets/cgf2026/source/'
    cgf_goods = [
        {'id': 'diorama',        'name': '디오라마 아크릴 스탠드',        'price': 50000, 'size': '약 W150×H190×D70mm', 'kind': '단품',   'thumb': GT+'diorama.jpg'},
        {'id': 'pouch',          'name': '파우치',                      'price': 25000, 'size': '약 W140×H110mm',    'kind': '단품',   'thumb': GT+'pouch.jpg'},
        {'id': 'acryl_stand',    'name': '아크릴 스탠드',                'price': 20000, 'size': '본체 약 W75×H150mm / 받침대 약 W60×H60mm', 'kind': '종류별', 'thumb': GT+'acryl_stand.jpg'},
        {'id': 'acryl_keyring',  'name': 'SNS풍 아크릴 키체인',          'price': 12500, 'size': '약 W70×H100mm',     'kind': '종류별', 'thumb': GT+'acryl_keyring.jpg'},
        {'id': 'clearfile',      'name': '클리어 파일',                  'price': 6000,  'size': '약 W210×H300mm',    'kind': '단품',   'thumb': GT+'clearfile.jpg'},
        {'id': 'acryl_block',    'name': '트레이딩 아크릴 블록',          'price': 11000, 'size': '약 W70×H50×D8mm',   'kind': '랜덤',   'thumb': GT+'acryl_block.jpg'},
        {'id': 'badge_big_holo', 'name': '트레이딩 빅 홀로그래픽 캔뱃지',  'price': 8500,  'size': '직경 약 W75mm',      'kind': '랜덤',   'thumb': GT+'badge_big_holo.jpg'},
        {'id': 'badge_square',   'name': '트레이딩 사각 홀로그램 캔뱃지',  'price': 6000,  'size': '약 W70×H100mm',     'kind': '랜덤',   'thumb': GT+'badge_square.jpg'},
        {'id': 'badge_trading',  'name': '트레이딩 캔뱃지 (통상·홀로 ver.)', 'price': 6000, 'size': '공지 표기 약 W150×H190×D70mm', 'kind': '랜덤', 'thumb': GT+'badge_trading.jpg'},
        {'id': 'ticket_card',    'name': '트레이딩 티켓 스타일 카드',      'price': 6000,  'size': '약 W80×H210mm',     'kind': '랜덤',   'thumb': GT+'ticket_card.jpg'},
        {'id': 'bromide',        'name': '트레이딩 브로마이드',           'price': 4500,  'size': '약 W140×H110mm',    'kind': '랜덤',   'thumb': GT+'bromide.jpg'},
    ]
    cgf_info = {
        'place': '서울 양재 aT센터 제2전시장',
        'date': '2026.08.22(토) ~ 08.23(일)',
        'per_draw': 30000,      # 추첨권 1회 기준 금액
        'max_draw': 5,          # 1회 구매당 최대 추첨 횟수
        'draw_time': '8/23(일) 10:00 ~ 14:30 · 추첨 부스',
        'show_time': '8/23(일) 15:00 ~ 16:30 · 스테이지',
        'guests': '나카마치 아라레 · 센고쿠 유노',
        'goods_img': GS + 'goods.jpg',
        'lottery_img': GS + 'lottery.jpg',
        'rules': [
            '추첨은 <b>8/23(일)에만</b> 진행되며, 물판 코너에서 무겐다이 뮤타입 굿즈를 <b>3만원 구매할 때마다 추첨 1회</b>(1회 구매당 최대 5회)를 받습니다.',
            '추첨 부스의 추첨기를 돌려 <b>해당 색(빨강·하늘·노랑·보라)</b>이 나오면 당첨 → 퀴즈쇼 &amp; 사인회 참가.',
            '<b>구매 1건당 최대 1회만 당첨</b>되며 중복 당첨은 불가합니다. 추첨은 조기 종료될 수 있습니다.',
            '당첨자 확인을 위해 이름·연락처 등 개인정보 수집 및 확인이 진행됩니다.',
            '사인은 부시로드측이 준비한 포스트카드에만 가능하며, 퀴즈쇼 경품은 게스트 포스트카드입니다.',
            '모든 이벤트 참가에는 당일 사용 가능한 행사 티켓이 필요합니다.',
        ],
    }
    cgf_json = json.dumps({'goods': cgf_goods, 'info': cgf_info}, ensure_ascii=False)

    # -----------------------------------------------------------
    # 애니플러스 「BanG Dream! It's MyGO!!!!!」 콜라보 카페 (2026.12.24~2027.2.7, 합정·서면)
    # 출처: 공식 X @ANIPLUS_SHOP 2026-12-01 (2127674414452076742) 이미지 4장
    # 카페 메뉴: 메뉴 주문 시 엽서 10종 중 1종 랜덤(1~2주차) / 스페셜 메뉴 → 아크릴 플레이트 + 카페 특전 1
    # 샵 굿즈: 단일 영수증 2만원↑ 스티커, 5만원↑ 포스터 (예: 12만원 → 포스터 2·스티커 6)
    # -----------------------------------------------------------
    MT = 'assets/mygocafe2612/thumb/'
    MS = 'assets/mygocafe2612/source/'
    def mc(i, sec, n, p, desc='', ch='', src='menu.jpg', note=''):
        return {'id': i, 'sec': sec, 'name': n, 'price': p, 'desc': desc, 'ch': ch,
                'note': note, 'thumb': MT + i + '.jpg', 'full': MS + src}
    mgc_menu = [
        mc('sp_omu', 'Special Menu', '함께 나아가는 MyGO!!!!! 블루 오므라이스', 26000,
           '닭고기 · 갈릭 라이스 · 달걀 · 치즈 · 블루 베샤멜 소스', 'all', 'gift_special.jpg',
           '특전 아크릴 플레이트 포함 · 매일 한정 수량'),
        mc('d_soyo', 'Drink', '우아한 소요의 다즐링 티&쿠키세트', 7000, '다즐링 홍차 · 얼그레이 쿠키', 'soyo'),
        mc('d_taki', 'Drink', '시크한 타키의 아이스 아메리카노', 7000, '에스프레소 · 로투스 쿠키', 'taki'),
        mc('d_anon', 'Drink', '무한 긍정 아논의 딸기 라떼', 7000, '우유 · 딸기 · 휘핑크림 · 벚꽃 스프링클', 'anon'),
        mc('d_tomori', 'Drink', '천체관측 토모리의 별사탕 에이드', 7000, '리치 · 별사탕 · 사이다 · 바닐라 아이스크림', 'tomori'),
        mc('d_rana', 'Drink', '마이페이스 라나의 말차 레몬 에이드', 7000, '말차 · 레몬 · 사이다 · 로즈마리', 'rana'),
        mc('t_can', 'Take-out Only', '미아라도 나아가는 MyGO!!!!! 블루 레몬 에이드', 5000,
           '블루레몬 시럽 · 블루큐라소 · 사이다', 'all', note='캔 부착 스티커 6종 중 랜덤'),
        mc('s_anon', 'Dessert', '아논의 ANON TOKYO 스타일 과일 베이글', 11000, '크랜베리 베이글 · 크림치즈 · 딸기 · 바나나 · 복숭아', 'anon'),
        mc('s_soyo', 'Dessert', '소요의 티타임 얼그레이 케이크', 11000, '얼그레이 파운드케이크 · 밀크티 크림 · 건조 레몬', 'soyo'),
        mc('s_tomori', 'Dessert', '토모리의 돌멩이 수집 초코 케이크', 11000, '코코아 허니케이크 · 초콜릿 소스 · 초코볼 · 오레오', 'tomori'),
        mc('s_taki', 'Dessert', '타키의 특제 행인두부 파르페', 11000, '행인두부 · 두유 크림 · 블루베리 · 살구 · 아몬드', 'taki'),
        mc('s_rana', 'Dessert', '라나의 원픽 말차 파르페', 11000, '녹차 아이스크림 · 녹차 스콘 · 찹쌀떡 · 바나나 · 라즈베리', 'rana'),
    ]
    mgc_goods = [
        mc('g_badge', 'Goods', '랜덤 캔뱃지', 5000, '약 58×58mm · 1봉 1개입', src='goods1.jpg', note='10종 랜덤'),
        mc('g_cleaner', 'Goods', '멀티 클리너', 5000, '150×180mm', src='goods1.jpg', note='5종'),
        mc('g_keyholder', 'Goods', '아크릴 키홀더', 8000, '약 50×80mm', src='goods1.jpg', note='5종'),
        mc('g_pad', 'Goods', '마우스 패드', 8000, '270×220mm', src='goods1.jpg'),
        mc('g_ministand', 'Goods', '자립형 아크릴 스탠드', 10000, '본체 약 50×80mm', src='goods1.jpg', note='5종'),
        mc('g_stand', 'Goods', '아크릴 스탠드', 18000, '본체 약 70×160mm · 받침 50×50mm', src='goods1.jpg', note='5종'),
        mc('g_mug', 'Goods', '머그컵', 18000, '355ml', src='goods2.jpg'),
        mc('g_pcbook', 'Goods', '엽서북', 18000, '150×100mm · 20매', src='goods2.jpg'),
        mc('g_slogan', 'Goods', '응원 슬로건', 25000, '1000×200mm', src='goods2.jpg'),
        mc('g_tshirt', 'Goods', '티셔츠', 45000, 'XL (Free)', src='goods2.jpg'),
    ]
    mgc_json = json.dumps({
        'menu': mgc_menu, 'goods': mgc_goods,
        'bonus': {'postcard': MT + 'b_postcard.jpg', 'sticker': MT + 'b_sticker.jpg',
                  'poster': MT + 'b_poster.jpg', 'plate': MT + 'sp_plate.jpg'},
        'imgs': [['메뉴판', MS + 'menu.jpg'], ['특전 · 스페셜', MS + 'gift_special.jpg'],
                 ['굿즈 1', MS + 'goods1.jpg'], ['굿즈 2', MS + 'goods2.jpg']],
        'rules': [
            '엽서(1~2주차 10종 랜덤)·스페셜 메뉴는 <b>1~2주차</b> 기준 공지. 3주차 이후 구성은 미공개.',
            '엽서는 "메뉴 주문 시 1종" 공지라 <b>메뉴 1개당 1장</b>으로 계산(매장 운영 기준 확인).',
            '블루 오므라이스는 매일 한정 수량, 조기 소진 가능. 주문 시 아크릴 플레이트 + 그 주 카페 특전 1개.',
            '굿즈 특전은 <b>단일 영수증</b> 기준(합산 불가), 온·오프라인 합산 불가, 수량 한정 조기 소진 가능.',
            '굿즈 특전은 금액에 따라 추가 증정(예: 12만원 → 포스터 2장·스티커 6장).',
        ],
        'src': '공식 X @ANIPLUS_SHOP 12/1 콜라보 카페 개최 공지',
    }, ensure_ascii=False)

    # -----------------------------------------------------------
    # 아워 노트 그라떼 (animate cafe 홍대·잠실롯데·부산, 2026.11.27~12.20) — 한국 공식만 사용
    # 출처: @animatecafe_kor 11/10·11/26 메뉴판 이미지 (일본 그라떼 공식은 기간·특전이 달라 쓰지 않음)
    # 메뉴 1점당 브로마이드 1장 랜덤(전 5종)
    # -----------------------------------------------------------
    NT = 'assets/gratte_on/thumb/'
    NS = 'assets/gratte_on/source/'
    gon_on = {
        'ey': 'BanG Dream! Our Notes × Gratte', 'title': '아워 노트 그라떼 메뉴판 · 계산기',
        'meta': '<span>📍 animate cafe 홍대 · 잠실롯데 · 부산</span><span>2026.11.27(금) ~ 12.20(일)</span>',
        'perk': {'label': '구매 특전 브로마이드', 'per': 'menu', 'desc': '메뉴 1점당 1장 · 전 5종 랜덤 · 선택 불가'},
        'menus': [
            {'id': 'latte', 'name': '그라떼', 'price': 7000, 'thumb': NT + 'm_latte.jpg',
             'bases': ['아이스 아메리카노', '아이스 초코라떼', '아이스 딸기라떼', '소다 에이드', '메론 소다']},
            {'id': 'cookie', 'name': '아이싱 쿠키', 'price': 6500, 'thumb': NT + 'm_cookie.jpg', 'bases': []},
            {'id': 'ice', 'name': '아이스크림', 'price': 7000, 'thumb': NT + 'm_ice.jpg',
             'bases': ['바닐라', '초코', '녹차', '딸기', '망고']},
        ],
        'bands': [['MyGO!!!!!', 1, '#3f8fd8'], ['Ave Mujica', 6, '#c0305a'], ['무겐다이 뮤타입', 11, '#ff6f9f'],
                  ['millsage', 16, '#9a72d6'], ['일가 Dumb Rock!', 21, '#f39a2b']],
        'thumb': NT, 'bromides': [NT + f'b{i}.jpg' for i in range(1, 6)],
        'imgs': [['메뉴판', NS + 'hd2.jpg'], ['키 비주얼', NS + 'hd1.jpg'], ['쿠키 실물(홍대)', NS + 'hd3.jpg'],
                 ['쿠키 실물(잠실)', NS + 'js3.jpg'], ['쿠키 실물(부산)', NS + 'bs3.jpg']],
        'rules': ['메뉴 <b>1점당</b> 브로마이드 1장 랜덤(전 5종).', '특전은 선택 불가, 소진 시 배포 종료.',
                  '랜덤 특전 특성상 같은 그림이 나올 수 있음.', '내용은 사정에 따라 변경·연기·중지될 수 있음.'],
        'src': 'animate cafe 공식 X(@animatecafe_kor·_js·_bs) 11/10·11/26 공지',
    }

    # 영화 Ave Mujica prima aurora 그라떼 (animate cafe 홍대·잠실롯데·부산, 2026.12.26~2027.1.24)
    # 출처: @animatecafe_js 12/22 공지 이미지 3장(키 비주얼·메뉴판·스페셜 특전)
    # 특전 = 그라떼 구매 금액 15,000원당 일러스트 카드 1장(전 5종) / 유상: 메뉴 1개당 +7,500원 아크릴 코스터(전 10종)
    AT = 'assets/gratte_am/thumb/'
    AS = 'assets/gratte_am/source/'
    AV = '?v=20261226f'  # 썸네일 교체 시 올림(같은 파일명이라 브라우저·CDN 캐시가 옛 그림을 줌)
    gon_am = {
        'ey': 'Ave Mujica prima aurora × Gratte', 'title': '무지카 그라떼 메뉴판 · 계산기',
        'meta': '<span>📍 animate cafe 홍대 · 잠실롯데 · 부산</span><span>2026.12.26(토) ~ 2027.1.24(일)</span>',
        'perk': {'label': '스페셜 특전 일러스트 카드', 'per': 15000,
                 'desc': '그라떼 구매 금액 15,000원당 1장 · 전 5종 랜덤 · 선택 불가', 'tall': True},
        'addon': {'name': '랜덤 아크릴 코스터', 'price': 7500, 'imgs': [AT + f'k{i:02d}.jpg' + AV for i in range(1, 11)],
                  'desc': '메뉴 1개당 +7,500원으로 1개 구매 가능 · 전 10종 랜덤 · 선택 불가'},
        'menus': [
            {'id': 'latte', 'name': '그라떼', 'price': 7000, 'thumb': AT + 'm_latte.jpg' + AV,
             'bases': ['아이스 아메리카노', '아이스 초코라떼', '아이스 딸기라떼', '소다 에이드', '메론 소다']},
            {'id': 'cookie', 'name': '아이싱 쿠키', 'price': 6500, 'thumb': AT + 'm_cookie.jpg' + AV, 'bases': []},
            {'id': 'ice', 'name': '아이스크림', 'price': 7000, 'thumb': AT + 'm_ice.jpg' + AV,
             'bases': ['바닐라', '초코', '녹차', '딸기', '망고']},
        ],
        'bands': [['Ave Mujica 도안', 1, '#8c1d3a', 10]],
        'thumb': AT, 'ver': AV, 'bromides': [AT + f'c{i}.jpg' + AV for i in range(1, 6)],
        'imgs': [['메뉴판', AS + 'hd2.jpg'], ['스페셜 특전', AS + 'hd3.jpg'], ['키 비주얼', AS + 'hd1.jpg']],
        'rules': ['그라떼 구매 금액 <b>15,000원당</b> 일러스트 카드 1장 랜덤(전 5종).',
                  '유상 특전: 메뉴 1개당 +7,500원으로 랜덤 아크릴 코스터 1개(전 10종).',
                  '아이싱 쿠키는 일일 한정 수량.', '특전은 선택 불가, 소진 시 종료.', '매장 상황에 따라 정리권 안내·구매 제한이 있을 수 있음.',
                  '내용은 사정에 따라 변경·연기·중지될 수 있음.'],
        'src': 'animate cafe 잠실롯데점 공식 X(@animatecafe_js) 12/22 공지',
    }
    gon_json = json.dumps({'on': gon_on, 'am': gon_am}, ensure_ascii=False)

    # -----------------------------------------------------------
    # AGF KOREA 2026 · 물판 계산기 (부스 2곳, 계산대·특전이 따로)
    # ① 부시로드 부스(Bushiroad EXPO): bushiroad.com 2026bushiroadexpo_korea_booth/special_kr
    #    사인회 추첨(12/5 아이바 아이나 · 12/6 와타세 유즈키) = 1회 결제 2만원당 1회(최대 5회)
    # ② 아워 노트 부스(3홀 A34): @bangdreamon_KR 11/20 공지(방갤 6707676 원본)
    #    1회 결제 5만원 이상 → 밴드 투명 카드(1회 결제당 최대 5장), 품목별 최대 5개
    # box: 박스 가격(있으면 팩·박스 따로 담음)
    # -----------------------------------------------------------
    AT = 'assets/agf2026/thumb/'
    AS = 'assets/agf2026/source/'
    def ag(i, g, n, p, box=None, src='bushi_goods1.jpg', note=''):
        d = {'id': i, 'group': g, 'name': n, 'price': p, 'thumb': AT + i + '.jpg', 'full': AS + src}
        if box: d['box'] = box
        if note: d['note'] = note
        return d
    KD, MG, ON = '키다니 사장 66th birthday', '무겐다이 뮤타입 · all the world ver.', '아워 노트'
    agf_bushi = [
        ag('kd_plush', KD, '인형 키링', 27000),
        ag('kd_stand', KD, '아크릴 스탠드', 20500, note='3종'),
        ag('kd_clip', KD, '앞머리 클립핀', 9500),
        ag('kd_keyholder', KD, '키홀더', 9500),
        ag('kd_split', KD, '분리형 키홀더', 9500),
        ag('kd_badgeset', KD, '캔뱃지 세트', 19500),
        ag('mg_diorama', MG, '디오라마 아크릴 스탠드', 27000),
        ag('mg_pouch', MG, '파우치', 21500),
        ag('mg_stand', MG, '아크릴 스탠드', 21500, note='5종'),
        ag('mg_sns', MG, 'SNS 스타일 아크릴 키홀더', 14000, note='5종'),
        ag('mg_clearfile', MG, '클리어파일', 7000),
        ag('mg_block', MG, '트레이딩 아크릴 블록', 12500, 62500),
        ag('mg_bigholo', MG, '트레이딩 빅 홀로그램 캔뱃지', 9500, 47500, 'bushi_goods2.jpg'),
        ag('mg_square', MG, '트레이딩 사각 홀로그램 캔뱃지', 7000, 35000, 'bushi_goods2.jpg'),
        ag('mg_badge', MG, '트레이딩 캔뱃지', 7000, 70000, 'bushi_goods2.jpg'),
        ag('mg_ticket', MG, '트레이딩 티켓형 카드', 7000, 70000, 'bushi_goods2.jpg'),
        ag('mg_bromide', MG, '트레이딩 브로마이드', 5000, 50000, 'bushi_goods2.jpg'),
        ag('on_panel', ON, '아크릴 패널', 32500, src='bushi_goods2.jpg'),
        ag('on_stand', ON, '아크릴 스탠드', 21000, src='bushi_goods2.jpg', note='5종'),
        ag('on_keyholder', ON, '아크릴 키홀더', 10500, src='bushi_goods2.jpg', note='5종'),
        ag('on_namebadge', ON, '아크릴 네임 뱃지', 10000, src='bushi_goods2.jpg', note='5종'),
        ag('on_clearfile', ON, '클리어 파일', 10500, src='bushi_goods2.jpg', note='공지 10,000원 → 현장 10,500원'),
        ag('on_block', ON, '트레이딩 아크릴 블록', 7000, 35000, 'bushi_goods2.jpg'),
        ag('on_shikishi', ON, '트레이딩 미니 클리어 색지', 10500, 52500, 'bushi_goods2.jpg'),
        ag('on_holobadge', ON, '트레이딩 홀로그램 캔뱃지', 7000, 70000, 'bushi_goods2.jpg'),
    ]
    OG = 'ournotes_goods.jpg'
    agf_ournotes = [
        ag('onb_bigbadge', '배지 · 케이스', '특대 배지 vol.1', 9900, src=OG, note='5종 · 지름 약 15cm'),
        ag('onb_cardcase', '배지 · 케이스', '카드 케이스 vol.1', 11900, src=OG, note='5종'),
        ag('onb_live1', '트레이딩 캔뱃지 (랜덤)', '라이브 의상 VER. VOL.1', 6500, src=OG, note='10종'),
        ag('onb_live2', '트레이딩 캔뱃지 (랜덤)', '라이브 의상 VER. VOL.2', 6500, src=OG, note='15종'),
        ag('onb_kv1', '트레이딩 캔뱃지 (랜덤)', '키 비주얼 VER. VOL.1', 6500, src=OG, note='12종'),
        ag('onb_kv2', '트레이딩 캔뱃지 (랜덤)', '키 비주얼 VER. VOL.2', 6500, src=OG, note='12종'),
        ag('onb_p_mygo', '비닐 파우치 라이브 의상', 'MyGO!!!!!', 20500, src=OG),
        ag('onb_p_ave', '비닐 파우치 라이브 의상', 'Ave Mujica', 20500, src=OG),
        ag('onb_p_mgd', '비닐 파우치 라이브 의상', '무겐다이 뮤타입', 20500, src=OG),
        ag('onb_p_mill', '비닐 파우치 라이브 의상', 'millsage', 20500, src=OG),
        ag('onb_p_dumb', '비닐 파우치 라이브 의상', '일가 Dumb Rock!', 20500, src=OG),
        ag('onb_tote', '가방', '메쉬 라인 토트백', 38000, src=OG),
    ]
    # ③ 부시로드 크리에이티브 프레젠스 월드 부스(C01) 선행판매 — @BushiCreativeKR 12/1 (방갤 6744924)
    #    = 부시로드 상품 판매 구역(같은 계산대)으로 보고 bushi 탭에 합침. 가격 미공개(0)는 '가격 미공개' 표시
    ON2, MM, AVE, RO = '아워 노트', 'MyGO!!!!! × Ave Mujica 합동 라이브', 'Ave Mujica', 'Roselia 아시아 투어 「Neuweltfahrt」'
    B1, B2, B3 = 'bc_goods1.jpg', 'bc_goods2.jpg', 'bc_goods3.jpg'
    agf_bc = [
        ag('bc_on_diorama', ON2, '디오라마 아크릴 스탠드 teaser visual ver.', 23500, src=B1),
        ag('bc_on_clearfile', ON2, '클리어 파일 teaser visual ver.', 6500, src=B1),
        ag('bc_casual_mygo', ON2, '아크릴 스탠드 사복 ver. MyGO!!!!!', 21000, src=B1, note='5종'),
        ag('bc_casual_ave', ON2, '아크릴 스탠드 사복 ver. Ave Mujica', 21000, src=B1, note='5종'),
        ag('bc_casual_mgd', ON2, '아크릴 스탠드 사복 ver. 무겐다이 뮤타입', 21000, src=B1, note='5종'),
        ag('bc_casual_mill', ON2, '아크릴 스탠드 사복 ver. millsage', 21000, src=B1, note='5종'),
        ag('bc_casual_dumb', ON2, '아크릴 스탠드 사복 ver. 일가 Dumb Rock!', 21000, src=B1, note='5종'),
        ag('bc_mm_tee', MM, '합동 라이브 티셔츠 Ave Mujica ver.', 54600, src=B2, note='M/L/XL'),
        ag('bc_mm_metal', MM, '합동 라이브 기념 메탈 키홀더', 19500, src=B2),
        ag('bc_mm_towel', MM, '합동 라이브 타월', 0, src=B2),
        ag('bc_ave_blanket', AVE, '후드 판초 담요 Ave Mujica', 104000, src=B2, note='프리사이즈'),
        ag('bc_ro_diorama', RO, '디오라마 아크릴 스탠드', 20800, src=B3, note='5종'),
        ag('bc_ro_towel', RO, '머플러 타월', 39000, src=B3),
        ag('bc_ro_tee', RO, '롱 티셔츠', 54600, src=B3, note='M/L/XL'),
    ]
    agf_json = json.dumps({
        'bushi': {
            'label': '부시로드 부스', 'place': '판매 C01 프레젠스월드(1홀) · 추첨·코스터 D02(2홀)',
            'date': '12/4(금) ~ 12/6(일)', 'goods': agf_bushi + agf_bc, 'limit': 0,
            'imgs': [['굿즈 라인업 1', AS + 'bushi_goods1.jpg'], ['굿즈 라인업 2', AS + 'bushi_goods2.jpg'], ['선행판매 1', AS + B1], ['선행판매 2', AS + B2], ['선행판매 3', AS + B3], ['특전·이벤트', AS + 'bc_event.jpg']],
            'src': 'bushiroad.com Bushiroad EXPO 2026 in Korea 부스·스페셜 페이지 + @BushiCreativeKR 12/1 선행판매 리스트 + 현장 가격표(방갤 6752000)',
            'rules': [
                '물판은 부시로드 크리에이티브가 <b>C01 프레젠스월드 부스(1홀)</b>에서 진행. 추첨 접수·코스터 수령은 <b>부시로드 부스 D02(2홀)</b>.',
                '선행판매 상품 가격은 12/4 현장 가격표 사진(방갤 6752000) 기준. 아워 노트 클리어 파일은 공식 라인업 10,000원이지만 현장 가격표가 10,500원이라 현장가로 반영(방갤 6752075). 합동 라이브 타월은 사진 26장 전수 확인에도 없어 <b>가격 미공개</b>로 둠. Ave Mujica 판초 담요는 첫날 <b>임시 품절</b>(재입고 예정 표기). 같은 계산대 판매로 보고 추첨에 포함(공식 문구로 명시되진 않음).',
                'SNS 기대평 이벤트(12/1~12/3): @BushiCreativeKR 팔로우 + 기대 상품 댓글 → Ave Mujica 후드 판초 담요 1명 추첨.',
                '사인회 추첨은 <b>그날 영수증</b>만 가능(토=아이바 아이나, 일=와타세 유즈키). 영수증 합산 불가.',
                '당첨(빨간 카드)되면 그 자리에서 추첨 종료, 남은 기회는 사라짐.',
                '사인회 각 16:45~ 부시로드 부스, 날마다 30명. 당첨 수량 소진 시 접수 마감.',
                '사인은 부스가 준비한 색지에만, To. 이름은 영문 10자 이내.',
            ],
        },
        'ournotes': {
            'label': '아워 노트 부스', 'place': 'A34 · 3홀 아워 노트 부스',
            'date': '12/4(금) ~ 12/6(일)', 'goods': agf_ournotes, 'limit': 5,
            'imgs': [['현장 굿즈 판매 공지', AS + OG]],
            'src': '공식 X @bangdreamon_KR 11/20 AGF 부스 공지',
            'rules': [
                '1인 1회 대기 기준 <b>품목별 최대 5개</b>.',
                '투명 카드는 총 600장 한정, 소진 시 종료.',
                '부스를 벗어나면 교환·환불 불가. 결제 후 바로 상태 확인.',
                '실제 디자인은 감수 중이라 이미지와 다를 수 있음.',
            ],
        },
    }, ensure_ascii=False)

    # 추가 CSS (일반 문자열 → 중괄호 그대로 사용)
    extra_css = """
        /* ===== 굿즈 계산기 모달 ===== */
        .cwm-note { padding:10px 16px; font-size:.85rem; color:#555; }
        .cwm-scroll { overflow:auto; max-height:62vh; border-top:1px solid #eee; border-bottom:1px solid #eee; }
        .cwm-wrap { position:relative; width:1500px; max-width:none; }
        .cwm-wrap img { width:100%; display:block; }
        .cwm-pin { display:none; position:absolute; transform:translate(-50%,-100%); background:#e5383b; color:#fff; font-size:12px; font-weight:800; padding:2px 6px; border-radius:6px; white-space:nowrap; border:2px solid #fff; box-shadow:0 1px 4px rgba(0,0,0,.4); cursor:pointer; }
        .cwm-pin::after { content:''; position:absolute; left:50%; bottom:-7px; transform:translateX(-50%); border:5px solid transparent; border-top-color:#e5383b; }
        .cwm-pin.on { display:block; background:#ffb703; color:#000; z-index:5; animation:cwmblink .5s 6 alternate; }
        @keyframes cwmblink { from { transform:translate(-50%,-100%) scale(1); } to { transform:translate(-50%,-100%) scale(1.5); } }
        .cwm-list { display:grid; grid-template-columns:repeat(auto-fill,minmax(250px,1fr)); gap:8px; padding:12px 16px; }
        .cwm-item { text-align:left; border:1px solid #d6e4f0; background:#f5f9fd; border-radius:10px; padding:8px 10px; cursor:pointer; font-size:.88rem; }
        .cwm-item b { color:#1d6fa4; margin-right:6px; }
        .cwm-item small { display:block; color:#666; margin-top:2px; }
        .cwm-item a { font-size:.8rem; }
        .gm-overlay { display:none; position:fixed; inset:0; background:rgba(0,0,0,0.55); z-index:2000; align-items:center; justify-content:center; padding:20px; box-sizing:border-box; }
        .gm-box { background:#fff; width:min(820px,100%); max-height:90vh; max-height:calc(100dvh - 16px); border-radius:16px; overflow:hidden; display:flex; flex-direction:column; box-shadow:0 10px 40px rgba(0,0,0,0.3); }
        .gm-header { display:flex; align-items:center; justify-content:space-between; padding:16px 20px; background:linear-gradient(135deg,#ff4081,#ff80ab); color:#fff; font-weight:800; font-size:1.1rem; }
        .gm-close { background:rgba(255,255,255,0.25); border:none; color:#fff; width:44px; height:44px; border-radius:50%; font-size:1.1rem; cursor:pointer; flex-shrink:0; }
        .gm-body { display:flex; min-height:0; flex:1; }
        .gm-list { flex:1.3; overflow-y:auto; padding:14px; border-right:1px solid #eee; }
        .gm-cart { flex:1; overflow-y:auto; padding:14px; background:#fcfafc; display:flex; flex-direction:column; }
        .gm-cat { font-weight:800; color:#ff4081; margin:10px 4px 6px; font-size:0.95rem; }
        .gm-item { display:flex; align-items:center; gap:10px; padding:8px; border:1px solid #eee; border-radius:10px; margin-bottom:8px; }
        .gm-thumb { width:52px; height:52px; object-fit:cover; border-radius:8px; cursor:zoom-in; background:#f3f3f3; flex-shrink:0; }
        .gm-info { flex:1; cursor:pointer; min-width:0; }
        .gm-name { font-size:0.88rem; font-weight:600; word-break:keep-all; }
        .gm-bday-badge { display:inline-block; margin-left:5px; padding:1px 6px; border-radius:999px; background:#fff0d9; color:#c47a00; font-size:0.68rem; font-weight:700; white-space:nowrap; }
        .gm-price { font-size:0.82rem; color:#888; }
        .gm-add { border:none; background:#ff4081; color:#fff; border-radius:8px; padding:8px 12px; font-weight:700; cursor:pointer; flex-shrink:0; }
        .gm-add:hover { opacity:0.9; }
        .gm-cart h3 { margin:0 0 10px; font-size:1rem; }
        .gm-empty { color:#666; text-align:center; padding:30px 0; font-size:0.85rem; }
        .gm-cart-row { display:flex; align-items:center; gap:6px; padding:7px 0; border-bottom:1px dashed #eee; font-size:0.82rem; }
        .gm-cart-name { flex:1; word-break:keep-all; }
        .gm-qtybox { display:flex; align-items:center; gap:6px; }
        .gm-qtybox button { width:36px; height:36px; font-size:1rem; border:1px solid #ddd; background:#fff; border-radius:6px; cursor:pointer; font-weight:700; }
        .gm-cart-sub { width:74px; text-align:right; font-weight:600; }
        .gm-total { margin-top:auto; padding-top:14px; font-size:1.05rem; text-align:right; }
        .gm-total b { color:#ff4081; font-size:1.25rem; }
        .gm-bonus-title { margin-top:14px; font-weight:800; font-size:0.9rem; color:#444; }
        .gm-bonus-row { margin-top:8px; padding:9px 11px; border-radius:8px; background:#f1f1f1; color:#666; font-size:0.85rem; }
        .gm-bonus-row.on { background:#fff0f5; color:#d81b60; font-weight:700; }
        .gm-bonus-row.clickable { cursor:pointer; }
        .gm-bonus-row.clickable:hover { outline:2px solid #ff80ab; }
        .gm-bonus-row span { font-weight:400; font-size:0.75rem; color:#b08; }
        .gm-hint { margin-top:8px; font-size:0.78rem; color:#ff8a00; text-align:right; }
        .gm-note { margin-top:12px; font-size:0.72rem; color:#666; line-height:1.4; }
        .gm-lightbox { display:none; position:fixed; inset:0; background:rgba(0,0,0,0.85); z-index:3000; align-items:center; justify-content:center; cursor:zoom-out; padding:20px; }
        .gm-lightbox img { max-width:95%; max-height:95%; border-radius:8px; }
        [data-lb] { cursor:zoom-in; }
        .cw-card, .cw-card img { cursor:pointer; }
        .gm-overlay [role=button]:focus-visible, .gm-lightbox:focus-visible { outline:3px solid #1a73e8; outline-offset:2px; }
        @media (max-width:680px) {
            .gm-overlay { padding:8px; }
            .gm-header { padding:10px 12px 10px 16px; font-size:1rem; }
            /* 모바일: 목록/장바구니 각각 스크롤하던 이중 스크롤 → 본문 하나만 스크롤 */
            .gm-body { flex-direction:column; overflow-y:auto; overscroll-behavior:contain; }
            .gm-list, .gm-cart { flex:none; overflow:visible; }
            .gm-list { border-right:none; border-bottom:1px solid #eee; }
            .gm-total { margin-top:12px; }
        }

        /* ===== 카드 게임 페스티벌 2026 · 무겐다이 뮤타입 물판 ===== */
        .cg-header { background:linear-gradient(135deg,#38b6ff,#b39bff 55%,#ff7fc4); }
        .cg-box { width:min(940px,100%); }
        .cg-meta { display:flex; flex-wrap:wrap; gap:6px; padding:11px 14px; background:#f2f9ff; border-bottom:1px solid #eee; }
        .cg-chip { background:#fff; border:1px solid #cfe7ff; color:#1b7fc4; border-radius:999px; padding:4px 10px; font-size:0.78rem; font-weight:700; }
        .cg-chip b { color:#e0348b; }
        .cg-chip.link { cursor:zoom-in; border-color:#ffc9e6; color:#d81b7a; }
        .cg-row { display:flex; align-items:center; gap:10px; border:1px solid #eee; border-radius:10px; padding:8px; margin-bottom:8px; }
        .cg-row img { width:84px; height:62px; object-fit:contain; cursor:zoom-in; flex-shrink:0; background:#fafafa; border-radius:6px; }
        .cg-row .nm { font-size:0.86rem; font-weight:700; word-break:keep-all; }
        .cg-row .sz { font-size:0.72rem; color:#666; margin-top:2px; }
        .cg-tag { display:inline-block; margin-left:5px; padding:1px 6px; border-radius:999px; font-size:0.68rem; font-weight:700; background:#eef4ff; color:#5b6bd6; }
        .cg-tag.rand { background:#fff0f7; color:#d81b7a; }
        .cg-draw { margin-top:12px; padding:12px; border-radius:12px; background:linear-gradient(135deg,#f2f9ff,#ffeef7); border:1px solid #e2eefc; text-align:center; }
        .cg-draw .big { font-size:1.6rem; font-weight:900; color:#e0348b; }
        .cg-draw .sub { font-size:0.78rem; color:#777; margin-top:4px; word-break:keep-all; }
        .cg-bar { height:8px; border-radius:999px; background:#e9e9ef; overflow:hidden; margin-top:9px; }
        .cg-bar i { display:block; height:100%; background:linear-gradient(90deg,#38b6ff,#ff7fc4); }
        .cg-rules { margin-top:12px; font-size:0.73rem; color:#666; line-height:1.55; }
        .cg-rules li { margin-bottom:3px; }
        .cg-src { margin-top:9px; font-size:0.7rem; color:#666; }
        /* 애니플러스 MyGO 콜라보 카페 — 메뉴판 (크림 종이 + 블루 어닝) */
        #mgc-modal { --mb:#2f7fc1; --mb-d:#1d5f99; --paper:#fbf8f1; --ink:#23384d; --mute:#7f8a96; --line:#e4e0d6;
            --c-anon:#f28bb0; --c-soyo:#e0b74a; --c-tomori:#5aa9e0; --c-taki:#8c7bd6; --c-rana:#6cc36c; --c-all:#2f7fc1; }
        .mc-box { width:min(980px,100%); background:var(--paper); color:var(--ink); }
        .mc-awning { height:30px; flex-shrink:0; background:repeating-linear-gradient(90deg,var(--mb) 0 34px,#fff 34px 68px);
            -webkit-mask:radial-gradient(17px 13px at 17px 100%,#0000 98%,#000) 0 0/34px 100%; mask:radial-gradient(17px 13px at 17px 100%,#0000 98%,#000) 0 0/34px 100%; }
        .mc-head { display:flex; align-items:flex-start; gap:10px; padding:6px 14px 0 22px; }
        .mc-head .tt { flex:1; }
        .mc-head .ey { font:italic 700 0.8rem/1 Georgia,serif; color:var(--mb); letter-spacing:.04em; }
        .mc-head h2 { margin:4px 0 0; font-size:1.15rem; font-weight:900; letter-spacing:-0.01em; }
        .mc-close { width:40px; height:40px; border:none; background:#fff; border-radius:50%; font-size:1rem; cursor:pointer; color:#445; box-shadow:0 1px 3px rgba(0,0,0,.08); flex-shrink:0; }
        .mc-meta { display:flex; flex-wrap:wrap; gap:4px 12px; padding:8px 22px 12px; font-size:0.78rem; color:var(--mute); border-bottom:1px dashed var(--line); }
        .mc-meta a { color:var(--mb); cursor:zoom-in; text-decoration:underline; text-underline-offset:2px; }
        .mc-tabs { display:flex; gap:6px; padding:12px 22px 0; }
        .mc-tab { flex:1; border:1.5px solid var(--mb); background:#fff; color:var(--mb); border-radius:999px; padding:9px 8px; font-weight:800; font-size:0.88rem; cursor:pointer; }
        .mc-tab[aria-selected=true] { background:var(--mb); color:#fff; }
        .mc-tab small { font-weight:600; opacity:.8; margin-left:4px; }
        .mc-list { flex:1.5; overflow-y:auto; padding:4px 22px 20px; }
        .mc-sec { display:flex; align-items:center; gap:12px; margin:20px 0 10px; font:italic 700 1.35rem/1 Georgia,'Times New Roman',serif; color:var(--mb); }
        .mc-sec::before, .mc-sec::after { content:''; flex:1; height:1px; background:var(--mb); opacity:.35; }
        .mc-sec small { font:600 0.7rem/1 system-ui,sans-serif; color:var(--mute); font-style:normal; }
        .mc-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(150px,1fr)); gap:12px; }
        .mc-card { background:#fff; border-radius:14px; overflow:hidden; border:1px solid var(--line); display:flex; flex-direction:column; transition:border-color .15s, box-shadow .15s; }
        .mc-card.on { border-color:var(--cc); box-shadow:0 0 0 2px color-mix(in srgb,var(--cc) 30%,transparent); }
        .mc-card .ph { position:relative; aspect-ratio:1; background:#f4f1ea; cursor:zoom-in; }
        .mc-card .ph img { width:100%; height:100%; object-fit:cover; display:block; }
        .mc-card .ph .q { position:absolute; top:8px; right:8px; min-width:24px; height:24px; padding:0 7px; border-radius:999px; background:var(--cc); color:#fff; font-size:0.78rem; font-weight:800; display:none; align-items:center; justify-content:center; }
        .mc-card.on .ph .q { display:flex; }
        .mc-card .bd { padding:9px 10px 10px; border-top:3px solid var(--cc); display:flex; flex-direction:column; gap:3px; flex:1; }
        .mc-card .nm { font-size:0.84rem; font-weight:800; line-height:1.3; word-break:keep-all; }
        .mc-card .ds { font-size:0.7rem; color:var(--mute); line-height:1.35; word-break:keep-all; }
        .mc-card .nt { font-size:0.68rem; color:var(--mb-d); background:#eaf3fb; border-radius:6px; padding:2px 6px; align-self:flex-start; }
        .mc-card .ft { display:flex; align-items:center; justify-content:space-between; margin-top:auto; padding-top:6px; }
        .mc-card .pr { font-weight:900; font-size:0.92rem; }
        .mc-step { display:inline-flex; align-items:center; border:1px solid var(--line); border-radius:999px; overflow:hidden; }
        .mc-step button { width:30px; height:30px; border:none; background:#fff; font-size:1rem; cursor:pointer; color:var(--ink); }
        .mc-step button:disabled { color:#ccc; cursor:default; }
        .mc-step b { min-width:18px; text-align:center; font-size:0.82rem; }
        .mc-card.special { grid-column:1/-1; flex-direction:row; background:linear-gradient(120deg,#e6f2fc,#fff 60%); border-color:#bcdaf2; }
        .mc-card.special .ph { width:44%; max-width:260px; aspect-ratio:auto; min-height:150px; flex-shrink:0; }
        .mc-card.special .bd { border-top:none; border-left:3px solid var(--mb); padding:14px 16px; justify-content:center; }
        .mc-card.special .nm { font-size:1.02rem; color:var(--mb-d); }
        .mc-card.special .pr { font-size:1.15rem; }
        .mc-card.special .badge { font:italic 700 0.75rem/1 Georgia,serif; color:#fff; background:var(--mb); border-radius:4px; padding:3px 7px; align-self:flex-start; }
        .mc-sum { flex:1; overflow-y:auto; padding:18px 20px; background:#fff; border-left:1px dashed var(--line); display:flex; flex-direction:column; gap:12px; }
        .mc-rc { border:1px solid var(--line); border-radius:12px; padding:12px 14px; background:var(--paper); }
        .mc-rc h4 { margin:0 0 6px; font-size:0.78rem; color:var(--mute); font-weight:800; display:flex; justify-content:space-between; }
        .mc-rc .tot { display:flex; justify-content:space-between; align-items:baseline; border-top:1px dashed #cfc9bb; margin-top:6px; padding-top:8px; }
        .mc-rc .tot b { font-size:1.35rem; font-weight:900; }
        .mc-items { font-size:0.78rem; color:#555; }
        .mc-items div { display:flex; justify-content:space-between; gap:8px; padding:2px 0; }
        .mc-items .x { color:var(--mute); }
        .mc-empty { font-size:0.78rem; color:var(--mute); text-align:center; padding:8px 0; }
        .mc-perks { display:flex; flex-direction:column; gap:6px; margin-top:8px; }
        .mc-pk { display:flex; align-items:center; gap:10px; background:#fff; border:1px solid var(--line); border-radius:10px; padding:6px 8px; }
        .mc-pk.hot { border-color:var(--mb); background:#eef6fd; }
        .mc-pk img { width:40px; height:40px; border-radius:8px; object-fit:cover; cursor:zoom-in; flex-shrink:0; }
        .mc-pk .t { flex:1; min-width:0; font-size:0.78rem; font-weight:700; }
        .mc-pk .t small { display:block; font-weight:400; color:var(--mute); font-size:0.7rem; margin-top:1px; word-break:keep-all; }
        .mc-pk > b { font-size:1.1rem; color:var(--mb); }
        .mc-bar { height:5px; border-radius:999px; background:#e7e3da; overflow:hidden; margin-top:4px; }
        .mc-bar i { display:block; height:100%; background:var(--mb); transition:width .2s; }
        .mc-sum details { font-size:0.74rem; color:#666; }
        .mc-sum summary { cursor:pointer; font-weight:700; color:#555; }
        .mc-sum details ul { padding-left:16px; margin:6px 0 0; line-height:1.55; }
        .mc-reset { align-self:flex-start; border:none; background:none; color:var(--mute); font-size:0.75rem; text-decoration:underline; cursor:pointer; padding:0; }
        .mc-bottom { display:none; }
        @media (max-width: 768px) {
            .mc-head { padding:4px 10px 0 16px; }
            .mc-meta, .mc-tabs { padding-left:16px; padding-right:16px; }
            .mc-list { padding:0 16px 12px; flex:none; overflow:visible; }
            .mc-grid { grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px; }
            .mc-card.special { flex-direction:column; }
            .mc-card.special .ph { width:100%; max-width:none; aspect-ratio:16/9; }
            .mc-card.special .bd { border-left:none; border-top:3px solid var(--mb); }
            .mc-sum { flex:none; overflow:visible; border-left:none; border-top:1px dashed var(--line); padding:14px 16px 72px; }
            .mc-bottom { display:flex; position:sticky; bottom:0; align-items:center; justify-content:space-between; gap:10px; padding:10px 16px; background:#fff; border-top:1px solid var(--line); font-size:0.84rem; }
            .mc-bottom b { color:var(--mb); }
            .mc-bottom button { border:none; background:var(--mb); color:#fff; border-radius:999px; padding:8px 14px; font-weight:700; cursor:pointer; }
        }
        /* 아워 노트 그라떼 — 메뉴판 (공식 메뉴판 톤: 네이비 + 라벤더 핑크) */
        #gon-modal { --nv:#454a78; --nv-d:#2f3360; --pk:#f6edf3; --line:#e7dde6; --mute:#8a8599; }
        .gn-box { width:min(980px,100%); background:#fff; color:#2b2d4a; }
        .gn-head { display:flex; align-items:center; gap:12px; padding:16px 14px 14px 22px; background:linear-gradient(110deg,#5b63c9 0%,#8f86d4 45%,#d6a6cf 100%); color:#fff; }
        .gn-head .tt { flex:1; }
        .gn-head .ey { font:italic 700 0.8rem/1 Georgia,serif; opacity:.9; letter-spacing:.03em; }
        .gn-head h2 { margin:5px 0 0; font-size:1.15rem; font-weight:900; }
        .gn-close { width:40px; height:40px; border:none; background:rgba(255,255,255,.22); color:#fff; border-radius:50%; font-size:1rem; cursor:pointer; flex-shrink:0; }
        .gn-meta { display:flex; flex-wrap:wrap; gap:4px 12px; padding:9px 22px; font-size:0.78rem; color:var(--mute); background:var(--pk); }
        .gn-meta a { color:var(--nv); cursor:zoom-in; text-decoration:underline; text-underline-offset:2px; }
        .gn-list { flex:1.5; overflow-y:auto; padding:6px 22px 20px; }
        .gn-step-t { display:flex; align-items:center; gap:8px; margin:16px 0 10px; font-weight:800; font-size:0.9rem; color:var(--nv-d); }
        .gn-step-t i { font-style:normal; width:22px; height:22px; border-radius:50%; background:var(--nv); color:#fff; font-size:0.75rem; display:inline-flex; align-items:center; justify-content:center; }
        .gn-menus { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:10px; }
        .gn-menu { border:2px solid var(--line); border-radius:16px; background:#fff; padding:10px 8px 10px; text-align:center; cursor:pointer; transition:border-color .15s, background .15s; font:inherit; color:inherit; }
        .gn-menu img { width:100%; max-width:120px; aspect-ratio:1; object-fit:contain; display:block; margin:0 auto 4px; mix-blend-mode:multiply; }
        .gn-menu .n { font-weight:800; font-size:0.88rem; }
        .gn-menu .p { font-weight:900; font-size:1.05rem; color:var(--nv); }
        .gn-menu[aria-pressed=true] { border-color:var(--nv); background:var(--pk); box-shadow:0 0 0 3px rgba(69,74,120,.12); }
        .gn-bases { display:flex; flex-wrap:wrap; gap:6px; margin-top:10px; }
        .gn-base { border:1.5px solid var(--line); background:#fff; border-radius:999px; padding:6px 12px; font-size:0.8rem; cursor:pointer; color:#444; }
        .gn-base[aria-pressed=true] { border-color:var(--nv); background:var(--nv); color:#fff; font-weight:700; }
        .gn-band { display:flex; align-items:center; gap:8px; margin:14px 0 6px; font-size:0.78rem; font-weight:800; color:var(--bc); }
        .gn-band::after { content:''; flex:1; height:2px; border-radius:2px; background:var(--bc); opacity:.25; }
        .gn-designs { display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:8px; }
        .gn-d { position:relative; border:none; padding:0; background:none; cursor:pointer; border-radius:50%; aspect-ratio:1; }
        .gn-d img { width:100%; height:100%; border-radius:50%; object-fit:cover; display:block; box-shadow:0 0 0 2px #fff, 0 0 0 3px var(--bc); transition:transform .12s; }
        .gn-d:hover img { transform:scale(1.05); }
        .gn-d:active img { transform:scale(.95); }
        .gn-d .q { position:absolute; right:-2px; top:-2px; min-width:22px; height:22px; padding:0 6px; border-radius:999px; background:var(--bc); color:#fff; font-size:0.72rem; font-weight:800; display:none; align-items:center; justify-content:center; box-shadow:0 0 0 2px #fff; }
        .gn-d.on .q { display:flex; }
        .gn-tip { font-size:0.74rem; color:var(--mute); margin-top:4px; }
        .gn-sum { flex:1; overflow-y:auto; padding:18px 20px; background:var(--pk); display:flex; flex-direction:column; gap:12px; }
        .gn-rc { background:#fff; border-radius:14px; padding:12px 14px; border:1px solid var(--line); }
        .gn-rc h4 { margin:0 0 6px; font-size:0.78rem; color:var(--mute); display:flex; justify-content:space-between; }
        .gn-line { display:flex; align-items:center; gap:8px; padding:6px 0; border-bottom:1px dashed var(--line); font-size:0.8rem; }
        .gn-line img { width:34px; height:34px; border-radius:50%; flex-shrink:0; }
        .gn-line .t { flex:1; min-width:0; line-height:1.3; }
        .gn-line .t small { display:block; color:var(--mute); font-size:0.7rem; }
        .gn-qty { display:inline-flex; align-items:center; border:1px solid var(--line); border-radius:999px; }
        .gn-qty button { width:28px; height:28px; border:none; background:none; cursor:pointer; font-size:0.95rem; }
        .gn-qty b { min-width:16px; text-align:center; font-size:0.8rem; }
        .gn-tot { display:flex; justify-content:space-between; align-items:baseline; padding-top:8px; }
        .gn-tot b { font-size:1.4rem; font-weight:900; color:var(--nv-d); }
        .gn-empty { font-size:0.78rem; color:var(--mute); text-align:center; padding:10px 0; }
        .gn-br { background:#fff; border-radius:14px; padding:12px 14px; border:1px solid var(--line); }
        .gn-br.hot { border-color:var(--nv); }
        .gn-br .pt { display:flex; justify-content:space-between; align-items:baseline; font-weight:800; font-size:0.85rem; }
        .gn-br .pt b { font-size:1.3rem; color:var(--nv); }
        .gn-br .imgs { display:grid; grid-template-columns:repeat(5,1fr); gap:4px; margin-top:8px; }
        .gn-br .imgs img { width:100%; aspect-ratio:1.42; object-fit:cover; border-radius:5px; cursor:zoom-in; }
        .gn-br .pd { font-size:0.72rem; color:var(--mute); margin-top:6px; }
    .gn-br .imgs img.tall { aspect-ratio:0.7; object-fit:contain; background:#f4eef2; }
    .gn-br .imgs img.round { aspect-ratio:1; object-fit:contain; }
    .gn-br .pd span { white-space:nowrap; }
        .gn-sum details { font-size:0.74rem; color:#666; }
        .gn-sum summary { cursor:pointer; font-weight:700; color:#555; }
        .gn-sum details ul { padding-left:16px; margin:6px 0 0; line-height:1.55; }
        .gn-reset { align-self:flex-start; border:none; background:none; color:var(--mute); font-size:0.75rem; text-decoration:underline; cursor:pointer; padding:0; }
        .gn-bottom { display:none; }
        @media (max-width: 768px) {
            .gn-head { padding:14px 10px 12px 16px; }
            .gn-meta { padding:8px 16px; }
            .gn-list { padding:0 16px 12px; flex:none; overflow:visible; }
            .gn-designs { gap:7px; }
            .gn-sum { flex:none; overflow:visible; padding:14px 16px 72px; }
            .gn-bottom { display:flex; position:sticky; bottom:0; align-items:center; justify-content:space-between; gap:10px; padding:10px 16px; background:#fff; border-top:1px solid var(--line); font-size:0.84rem; }
            .gn-bottom b { color:var(--nv); }
            .gn-bottom button { border:none; background:var(--nv); color:#fff; border-radius:999px; padding:8px 14px; font-weight:700; cursor:pointer; }
        }
        /* AGF 2026 물판 계산기 — 흰 바탕 + 강조색 하나(--ag) */
        #agf-modal { --ag:#6d4aff; --ag-soft:#f3f0ff; --line:#ececf1; --mute:#8a8a96; }
        #agf-modal[data-tab=ournotes] { --ag:#d6408f; --ag-soft:#fdf0f6; }
        .ag-box { width:min(900px,100%); }
        .ag-head { display:flex; align-items:center; gap:10px; padding:14px 14px 0 20px; }
        .ag-title { font-weight:800; font-size:1.05rem; flex:1; }
        .ag-close { width:40px; height:40px; border:none; background:#f4f4f7; border-radius:50%; font-size:1rem; cursor:pointer; color:#444; }
        .ag-tabs { display:flex; gap:4px; margin:12px 20px 0; padding:4px; background:#f4f4f7; border-radius:12px; }
        .ag-tab { flex:1; border:none; background:none; padding:10px 8px; border-radius:9px; font-weight:700; font-size:0.9rem; color:#666; cursor:pointer; }
        .ag-tab[aria-selected=true] { background:#fff; color:var(--ag); box-shadow:0 1px 4px rgba(0,0,0,0.08); }
        .ag-meta { display:flex; flex-wrap:wrap; gap:4px 12px; padding:10px 20px 12px; font-size:0.78rem; color:var(--mute); border-bottom:1px solid var(--line); }
        .ag-meta a { color:var(--ag); cursor:zoom-in; text-decoration:underline; text-underline-offset:2px; }
        .ag-list { flex:1.35; overflow-y:auto; padding:4px 20px 16px; }
        .ag-grp { font-size:0.74rem; font-weight:800; color:var(--mute); letter-spacing:0.02em; margin:16px 0 4px; }
        .ag-row { display:flex; align-items:center; gap:12px; padding:8px 0; border-bottom:1px solid var(--line); }
        .ag-row img { width:52px; height:52px; border-radius:10px; object-fit:cover; background:#f6f6f8; cursor:zoom-in; flex-shrink:0; }
        .ag-row .tx { flex:1; min-width:0; }
        .ag-row .nm { font-size:0.88rem; font-weight:600; word-break:keep-all; }
        .ag-row .nt { font-size:0.72rem; color:var(--mute); margin-left:4px; font-weight:400; }
        .ag-opt { display:flex; align-items:center; justify-content:space-between; gap:8px; margin-top:4px; }
        .ag-opt .pr { font-size:0.8rem; color:#555; }
        .ag-opt .pr small { color:var(--mute); margin-right:4px; }
        .ag-step { display:inline-flex; align-items:center; border:1px solid var(--line); border-radius:999px; overflow:hidden; flex-shrink:0; }
        .ag-step button { width:34px; height:32px; border:none; background:#fff; font-size:1rem; cursor:pointer; color:#333; }
        .ag-step button:disabled { color:#ccc; cursor:default; }
        .ag-step b { min-width:22px; text-align:center; font-size:0.85rem; }
        .ag-step.on { border-color:var(--ag); }
        .ag-step.on b { color:var(--ag); }
        .ag-sum { flex:1; overflow-y:auto; padding:16px 20px; background:#fafafb; border-left:1px solid var(--line); display:flex; flex-direction:column; gap:12px; }
        .ag-total { display:flex; align-items:baseline; justify-content:space-between; }
        .ag-total span { font-size:0.82rem; color:var(--mute); }
        .ag-total b { font-size:1.5rem; font-weight:900; }
        .ag-items { font-size:0.8rem; color:#555; max-height:180px; overflow-y:auto; }
        .ag-items div { display:flex; justify-content:space-between; gap:8px; padding:3px 0; }
        .ag-items .x { color:var(--mute); }
        .ag-empty { font-size:0.8rem; color:var(--mute); text-align:center; padding:14px 0; }
        .ag-perk { background:#fff; border:1px solid var(--line); border-radius:12px; padding:12px; }
        .ag-perk.hot { border-color:var(--ag); background:var(--ag-soft); }
        .ag-perk .pt { display:flex; justify-content:space-between; align-items:baseline; font-size:0.85rem; font-weight:700; }
        .ag-perk .pt b { font-size:1.25rem; color:var(--ag); }
        .ag-perk .pd { font-size:0.74rem; color:var(--mute); margin-top:4px; word-break:keep-all; line-height:1.45; }
        .ag-perk .pd b { color:#333; }
        .ag-bar { height:6px; border-radius:999px; background:#ececf1; overflow:hidden; margin-top:8px; }
        .ag-bar i { display:block; height:100%; background:var(--ag); transition:width .2s; }
        .ag-warn { font-size:0.76rem; color:#c25400; }
        .ag-sum details { font-size:0.74rem; color:#666; }
        .ag-sum summary { cursor:pointer; font-weight:700; color:#555; }
        .ag-sum details ul { padding-left:16px; margin:6px 0 0; line-height:1.55; }
        .ag-reset { align-self:flex-start; border:none; background:none; color:var(--mute); font-size:0.75rem; text-decoration:underline; cursor:pointer; padding:0; }
        .ag-bottom { display:none; }
        @media (max-width:680px) {
            .ag-head { padding:10px 10px 0 16px; }
            .ag-tabs { margin:10px 16px 0; }
            .ag-meta { padding:8px 16px 10px; }
            .ag-list { padding:0 16px 12px; flex:none; overflow:visible; }
            .ag-sum { flex:none; overflow:visible; }
            .ag-sum { border-left:none; border-top:1px solid var(--line); padding:14px 16px 70px; }
            .ag-bottom { display:flex; position:sticky; bottom:0; align-items:center; justify-content:space-between; gap:10px; padding:10px 16px; background:#fff; border-top:1px solid var(--line); font-size:0.85rem; }
            .ag-bottom b { color:var(--ag); }
            .ag-bottom button { border:none; background:var(--ag); color:#fff; border-radius:999px; padding:8px 14px; font-weight:700; cursor:pointer; }
        }

        /* ===== 코믹월드 335 부스 가이드 ===== */
        .cw-header { background:linear-gradient(135deg,#6a5cff,#c07bff 55%,#ff8ad1); }
        .cw-box { width:min(940px,100%); }
        .cw-meta { display:flex; flex-wrap:wrap; gap:6px; padding:11px 14px; background:#f6f3ff; border-bottom:1px solid #eee; }
        .cw-chip { background:#fff; border:1px solid #e3dcff; color:#5b46c9; border-radius:999px; padding:4px 10px; font-size:0.78rem; font-weight:700; }
        .cw-chip b { color:#e0348b; }
        .cw-chip.link { cursor:zoom-in; border-color:#ffc9e6; color:#d81b7a; }
        .cw-cat { font-weight:800; color:#6a5cff; margin:12px 4px 8px; font-size:0.92rem; }
        .cw-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(96px,1fr)); gap:8px; }
        .cw-card { border:1px solid #eee; border-radius:10px; padding:6px 4px 7px; text-align:center; cursor:pointer; background:#fff; transition:.15s; }
        .cw-card:hover { border-color:#c07bff; transform:translateY(-2px); }
        .cw-card.picked { border-color:#6a5cff; background:#f4f1ff; box-shadow:0 0 0 2px #ded5ff inset; }
        .cw-card img { width:100%; height:106px; object-fit:contain; }
        .cw-card .nm { font-size:0.72rem; font-weight:600; margin-top:3px; word-break:keep-all; line-height:1.25; }
        .cw-card .qty { display:inline-block; margin-top:3px; font-size:0.7rem; font-weight:800; color:#6a5cff; }
        .cw-row { display:flex; align-items:center; gap:10px; border:1px solid #eee; border-radius:10px; padding:8px; margin-bottom:8px; }
        .cw-row img { width:76px; height:56px; object-fit:contain; cursor:zoom-in; flex-shrink:0; }
        .cw-row .nm { font-size:0.86rem; font-weight:700; }
        .cw-row .sz { font-size:0.72rem; color:#666; }
        .cw-mission { display:flex; gap:9px; align-items:flex-start; padding:8px 9px; border:1px solid #eee; border-radius:10px; margin-bottom:7px; cursor:pointer; }
        .cw-mission.on { border-color:#ff8ad1; background:#fff4fa; }
        .cw-mission input { margin-top:3px; accent-color:#e0348b; }
        .cw-mission .ml { font-size:0.82rem; font-weight:700; word-break:keep-all; }
        .cw-mission .md { font-size:0.72rem; color:#666; margin-top:2px; word-break:keep-all; }
        .cw-prize { display:flex; align-items:center; gap:9px; padding:7px; border-radius:9px; background:#f7f7f7; margin-top:7px; }
        .cw-prize.on { background:#fff0f7; }
        .cw-prize img { width:56px; height:40px; object-fit:contain; cursor:zoom-in; }
        .cw-prize .pn { flex:1; font-size:0.78rem; word-break:keep-all; }
        .cw-prize .pc { font-weight:800; color:#e0348b; font-size:0.86rem; }
        .cw-warn { margin-top:8px; font-size:0.75rem; color:#e0348b; font-weight:700; text-align:right; }
        .cw-rules { margin-top:12px; font-size:0.73rem; color:#666; line-height:1.55; }
        .cw-rules li { margin-bottom:3px; }
        .cw-src { margin-top:9px; font-size:0.7rem; color:#666; }
    """

    # 모달 HTML
    modal_html = """
<div id="goods-modal" class="gm-overlay" role="dialog" aria-modal="true" aria-labelledby="goods-modal-title" onclick="if(event.target===this)closeGoodsModal()">
  <div class="gm-box">
    <div class="gm-header">
      <span id="goods-modal-title">🛒 콜라보 카페 굿즈 · 메뉴 계산기</span>
      <button type="button" class="gm-close" aria-label="닫기" onclick="closeGoodsModal()">✕</button>
    </div>
    <div class="gm-body">
      <div class="gm-list" id="gm-list"></div>
      <div class="gm-cart">
        <h3>🧾 장바구니</h3>
        <div class="gm-cart-items" id="gm-cart-items"></div>
        <div class="gm-total" id="gm-total"></div>
        <div id="gm-bonus"></div>
      </div>
    </div>
  </div>
</div>
<div id="cw-modal" class="gm-overlay" role="dialog" aria-modal="true" aria-labelledby="cw-modal-title" onclick="if(event.target===this)closeCwModal()">
  <div class="gm-box cw-box">
    <div class="gm-header cw-header">
      <span id="cw-modal-title">🎪 코믹월드 335 · 아워 노트 부스 가이드</span>
      <button type="button" class="gm-close" aria-label="닫기" onclick="closeCwModal()">✕</button>
    </div>
    <div class="cw-meta" id="cw-meta"></div>
    <div class="gm-body">
      <div class="gm-list" id="cw-list"></div>
      <div class="gm-cart">
        <h3>🧾 구매 목록</h3>
        <div class="gm-cart-items" id="cw-cart-items"></div>
        <div class="gm-total" id="cw-total"></div>
        <div id="cw-warn"></div>
        <h3 style="margin-top:16px;">🎁 현장 이벤트 (해당 항목 체크)</h3>
        <div id="cw-missions"></div>
        <div id="cw-prizes"></div>
        <ol class="cw-rules" id="cw-rules"></ol>
        <div class="cw-src">※ 이미지·정보 출처: 공식 X @bangdreamon_KR (2026-08-07 참가 정보 공개). 실제 굿즈 디자인·색상은 실물과 다를 수 있습니다.</div>
      </div>
    </div>
  </div>
</div>
<div id="cwmap-modal" class="gm-overlay" role="dialog" aria-modal="true" aria-labelledby="cwmap-modal-title" onclick="if(event.target===this)closeOverlay('cwmap-modal')">
  <div class="gm-box" style="width:min(1200px,100%);">
    <div class="gm-header" style="background:linear-gradient(135deg,#1d6fa4,#4aa3df);">
      <span id="cwmap-modal-title">🗺️ 코믹월드 WINTER 2026 · 뱅드림 부스 위치</span>
      <button type="button" class="gm-close" aria-label="닫기" onclick="closeOverlay('cwmap-modal')">✕</button>
    </div>
    <div style="overflow:auto;flex:1;">
      <div class="cwm-note">킨텍스 제1전시장 · 공식 배치도(VER 0.7) 기준, 방갤 홍보글에 부스 번호가 적힌 부스만. 목록을 누르면 위치가 깜빡입니다. 모두 공식이 아닌 개인(동인) 부스. 출처: <a href="https://comicw.net/map/" target="_blank" rel="noopener">comicw.net/map</a></div>
      <div class="cwm-scroll" id="cwm-scroll"><div class="cwm-wrap" id="cwm-wrap"><img src="assets/comicw/winter2026_map_pins.jpg" alt="코믹월드 WINTER 2026 배치도" loading="lazy"></div></div>
      <div class="cwm-list" id="cwm-list"></div>
    </div>
  </div>
</div>
<div id="cg-modal" class="gm-overlay" role="dialog" aria-modal="true" aria-labelledby="cg-modal-title" onclick="if(event.target===this)closeCgModal()">
  <div class="gm-box cg-box">
    <div class="gm-header cg-header">
      <span id="cg-modal-title">🛸 무겐다이 뮤타입 물판 · 사인회 추첨 계산기</span>
      <button type="button" class="gm-close" aria-label="닫기" onclick="closeCgModal()">✕</button>
    </div>
    <div class="cg-meta" id="cg-meta"></div>
    <div class="gm-body">
      <div class="gm-list" id="cg-list"></div>
      <div class="gm-cart">
        <h3>🧾 구매 목록</h3>
        <div class="gm-cart-items" id="cg-cart-items"></div>
        <div class="gm-total" id="cg-total"></div>
        <div id="cg-draw"></div>
        <ol class="cg-rules" id="cg-rules"></ol>
        <div class="cg-src">※ 이미지·정보 출처: 공식 X @BUSHIASIA_KR (2026-08-19 굿즈 라인업 · 추첨 이벤트 공지). 판매 수량·구매 제한은 별도 공지가 없어 반영되지 않았습니다.</div>
      </div>
    </div>
  </div>
</div>
<div id="agf-modal" class="gm-overlay" role="dialog" aria-modal="true" aria-labelledby="agf-modal-title" data-tab="bushi" onclick="if(event.target===this)closeAgfModal()">
  <div class="gm-box ag-box">
    <div class="ag-head">
      <span class="ag-title" id="agf-modal-title">AGF 2026 물판 계산기</span>
      <button type="button" class="ag-close" aria-label="닫기" onclick="closeAgfModal()">✕</button>
    </div>
    <div class="ag-tabs" role="tablist">
      <button type="button" class="ag-tab" role="tab" data-t="bushi" onclick="agfTab('bushi')">부시로드 물판(C01) · 사인회</button>
      <button type="button" class="ag-tab" role="tab" data-t="ournotes" onclick="agfTab('ournotes')">아워 노트 A34</button>
    </div>
    <div class="ag-meta" id="agf-meta"></div>
    <div class="gm-body" id="agf-body">
      <div class="ag-list" id="agf-list"></div>
      <div class="ag-sum" id="agf-sum"></div>
      <div class="ag-bottom" id="agf-bottom"></div>
    </div>
  </div>
</div>
<div id="mgc-modal" class="gm-overlay" role="dialog" aria-modal="true" aria-labelledby="mgc-modal-title" onclick="if(event.target===this)closeMgcModal()">
  <div class="gm-box mc-box">
    <div class="mc-awning" aria-hidden="true"></div>
    <div class="mc-head">
      <div class="tt"><div class="ey">BanG Dream! It's MyGO!!!!! × ANIPLUS</div><h2 id="mgc-modal-title">콜라보 카페 메뉴판 · 계산기</h2></div>
      <button type="button" class="mc-close" aria-label="닫기" onclick="closeMgcModal()">✕</button>
    </div>
    <div class="mc-meta" id="mgc-meta"></div>
    <div class="mc-tabs" role="tablist">
      <button type="button" class="mc-tab" role="tab" data-t="menu" onclick="mgcTab('menu')">☕ 카페 메뉴<small id="mgc-cnt-menu"></small></button>
      <button type="button" class="mc-tab" role="tab" data-t="goods" onclick="mgcTab('goods')">🛍 굿즈<small id="mgc-cnt-goods"></small></button>
    </div>
    <div class="gm-body" id="mgc-body">
      <div class="mc-list" id="mgc-list"></div>
      <div class="mc-sum" id="mgc-sum"></div>
      <div class="mc-bottom" id="mgc-bottom"></div>
    </div>
  </div>
</div>
<div id="gon-modal" class="gm-overlay" role="dialog" aria-modal="true" aria-labelledby="gon-modal-title" onclick="if(event.target===this)closeGonModal()">
  <div class="gm-box gn-box">
    <div class="gn-head">
      <div class="tt"><div class="ey">BanG Dream! Our Notes × Gratte</div><h2 id="gon-modal-title">아워 노트 그라떼 메뉴판 · 계산기</h2></div>
      <button type="button" class="gn-close" aria-label="닫기" onclick="closeGonModal()">✕</button>
    </div>
    <div class="gn-meta" id="gon-meta"></div>
    <div class="gm-body" id="gon-body">
      <div class="gn-list" id="gon-list"></div>
      <div class="gn-sum" id="gon-sum"></div>
      <div class="gn-bottom" id="gon-bottom"></div>
    </div>
  </div>
</div>
<div id="gm-lightbox" class="gm-lightbox" role="dialog" aria-modal="true" aria-label="원본 이미지 (클릭하거나 ESC로 닫기)" tabindex="-1" onclick="closeLightbox()"><img id="gm-lightbox-img" alt="원본 이미지"></div>
"""

    # 계산기 JS (일반 문자열)
    goods_js = """
    const CAFE_GOODS = __CAFE_GOODS__;
    const CAFE_BONUS = __CAFE_BONUS__;
    let gmCart = {};

    function openGoodsModal() { buildGoodsList(); renderCart(); openOverlay('goods-modal'); }
    function closeGoodsModal() { closeOverlay('goods-modal'); }

    function buildGoodsList() {
        const wrap = document.getElementById('gm-list');
        if (wrap.dataset.built) return;
        const cats = {};
        CAFE_GOODS.forEach(g => { (cats[g.cat] = cats[g.cat] || []).push(g); });
        let html = '';
        for (const c in cats) {
            html += `<div class="gm-cat">${esc(c)}</div>`;
            cats[c].forEach(g => {
                const bdayBadge = g.bday
                    ? `<span class="gm-bday-badge" title="돌로리스 생일 특전 대상 (6/26~7/2)">🎂 생일특전${typeof g.bday==='string' ? ' ('+g.bday+')' : ''}</span>`
                    : '';
                html += `<div class="gm-item">
                    <img src="${esc(g.thumb)}" class="gm-thumb" alt="${esc(g.name)} 이미지" data-lb="${esc(g.full)}" tabindex="0" role="button">
                    <div class="gm-info" onclick="addToCart('${g.id}')">
                        <div class="gm-name">${esc(g.name)}${bdayBadge}</div>
                        <div class="gm-price">${g.price.toLocaleString()}원</div>
                    </div>
                    <button type="button" class="gm-add" onclick="addToCart('${g.id}')">담기</button>
                </div>`;
            });
        }
        wrap.innerHTML = html;
        wrap.dataset.built = '1';
    }

    function addToCart(id) { gmCart[id] = (gmCart[id] || 0) + 1; renderCart(); }
    function changeQty(id, d) { gmCart[id] = (gmCart[id] || 0) + d; if (gmCart[id] <= 0) delete gmCart[id]; renderCart(); }

    function renderCart() {
        const box = document.getElementById('gm-cart-items');
        const ids = Object.keys(gmCart);
        if (ids.length === 0) {
            box.innerHTML = '<div class="gm-empty">왼쪽에서 상품을 담아보세요</div>';
        } else {
            let h = '';
            ids.forEach(id => {
                const g = CAFE_GOODS.find(x => x.id === id);
                const q = gmCart[id];
                h += `<div class="gm-cart-row">
                    <span class="gm-cart-name">${esc(g.name)}</span>
                    <span class="gm-qtybox">
                        <button type="button" aria-label="하나 빼기" onclick="changeQty(\'${id}\',-1)">−</button><b>${q}</b><button type="button" aria-label="하나 더" onclick="changeQty(\'${id}\',1)">＋</button>
                    </span>
                    <span class="gm-cart-sub">${(g.price*q).toLocaleString()}원</span>
                </div>`;
            });
            box.innerHTML = h;
        }
        const total = ids.reduce((s, id) => s + CAFE_GOODS.find(x => x.id === id).price * gmCart[id], 0);
        document.getElementById('gm-total').innerHTML = `합계 <b>${total.toLocaleString()}원</b>`;

        // 메뉴 수량만큼 메뉴 구매 특전(코스터) 자동 증정 (메뉴 1개당 1장)
        const menuQty = ids.reduce((s, id) => s + (CAFE_GOODS.find(x => x.id === id).cat === '메뉴' ? gmCart[id] : 0), 0);
        const card = Math.floor(total / 40000);
        const poster = Math.floor(total / 80000);
        let b = '<div class="gm-bonus-title">🎁 받을 수 있는 특전</div>';
        if (menuQty > 0) {
            b += `<div class="gm-bonus-row on clickable" data-lb="${esc(CAFE_BONUS.coaster)}" tabindex="0" role="button">🥤 메뉴 구매 특전 코스터 <b>${menuQty}장</b> <span>(메뉴 1개당 1장 · 클릭하여 보기)</span></div>`;
        }

        // 돌로리스 생일 특전 (기간 한정: 2026-06-26 ~ 2026-07-02)
        // 조건: 성배 드링크 / 개연의 만찬 햄버거 구매 시 생일 엽서 증정
        const bdayStart = new Date('2026-06-26T00:00:00');
        const bdayEnd = new Date('2026-07-02T23:59:59');
        const inBday = (new Date() >= bdayStart) && (new Date() <= bdayEnd);
        const hasBday = ids.some(id => CAFE_GOODS.find(x => x.id === id).bday);
        if (hasBday) {
            const bdayTag = inBday ? '증정' : '대상 (기간 외)';
            b += `<div class="gm-bonus-row ${inBday?'on':''} clickable" data-lb="${esc(CAFE_BONUS.coaster)}" tabindex="0" role="button">🎂 돌로리스 생일 엽서 <b>${bdayTag}</b> <span>(6/26~7/2 한정 · 성배 드링크·개연의 만찬 햄버거·돌로리스 굿즈(랜덤굿즈 제외) 구매 시 1장 · 클릭하여 보기)</span></div>`;
        }
        b += `<div class="gm-bonus-row ${card>0?'on':''} clickable" data-lb="${esc(CAFE_BONUS.postcard_poster)}" tabindex="0" role="button">🎴 홀로그램 엽서 <b>${card}장</b> <span>(4만원당 1장 · 클릭하여 보기)</span></div>`;
        b += `<div class="gm-bonus-row ${poster>0?'on':''} clickable" data-lb="${esc(CAFE_BONUS.postcard_poster)}" tabindex="0" role="button">🖼️ A3 펄 포스터 <b>${poster}장</b> <span>(8만원당 1장 · 클릭하여 보기)</span></div>`;
        if (total > 0 && total % 40000 !== 0) {
            b += `<div class="gm-hint">${(40000-(total%40000)).toLocaleString()}원 더 담으면 엽서 1장 추가</div>`;
        }
        b += `<div class="gm-note">※ 코스터는 1~2주차 MyGO!!!!! / 3~4주차 Ave Mujica 전 6종 중 랜덤. 엽서·포스터는 굿즈+메뉴 합산 결제금액 기준 랜덤 증정. 돌로리스 생일 엽서(6/26~7/2)는 성배 드링크·햄버거 외 돌로리스 굿즈(랜덤굿즈 제외) 구매 시에도 증정.</div>`;
        document.getElementById('gm-bonus').innerHTML = b;
    }

    // ---- 모달 공통: 열기/닫기, 포커스, 배경 스크롤 잠금, ESC ----
    let lastFocus = null, lbFocus = null;
    const OVERLAYS = ['goods-modal', 'cw-modal', 'cwmap-modal', 'cg-modal', 'agf-modal', 'mgc-modal', 'gon-modal'];
    function syncBodyLock() {
        const anyOpen = OVERLAYS.concat(['gm-lightbox']).some(id => document.getElementById(id).style.display === 'flex');
        document.body.classList.toggle('modal-open', anyOpen);
    }
    function openOverlay(id) {
        lastFocus = document.activeElement;
        const el = document.getElementById(id);
        el.style.display = 'flex';
        syncBodyLock();
        const c = el.querySelector('.gm-close');
        if (c) c.focus();
    }
    function closeOverlay(id) {
        document.getElementById(id).style.display = 'none';
        syncBodyLock();
        if (lastFocus && lastFocus.focus) lastFocus.focus();
    }
    function showLightbox(src) {
        lbFocus = document.activeElement;
        document.getElementById('gm-lightbox-img').src = src;
        const lb = document.getElementById('gm-lightbox');
        lb.style.display = 'flex';
        syncBodyLock();
        lb.focus();
    }
    function closeLightbox() {
        document.getElementById('gm-lightbox').style.display = 'none';
        syncBodyLock();
        if (lbFocus && lbFocus.focus) lbFocus.focus();
    }
    // data-lb="이미지경로" 요소 클릭 → 라이트박스 (onclick 문자열에 URL 직접 삽입 안 함)
    document.addEventListener('click', function (e) {
        const t = e.target.closest('[data-lb]');
        if (!t) return;
        e.stopPropagation();
        showLightbox(t.dataset.lb);
    });
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Tab') {
            const lbOpen = document.getElementById('gm-lightbox').style.display === 'flex';
            const oid = lbOpen ? null : OVERLAYS.find(id => document.getElementById(id).style.display === 'flex');
            if (lbOpen) { e.preventDefault(); return; }  // 라이트박스는 포커스 고정
            if (oid) {
                const box = document.getElementById(oid);
                const f = [...box.querySelectorAll('button, a[href], input, [tabindex]:not([tabindex="-1"])')]
                    .filter(el => el.offsetParent !== null);
                if (!f.length) return;
                const first = f[0], last = f[f.length - 1];
                if (e.shiftKey && (document.activeElement === first || !box.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
                else if (!e.shiftKey && (document.activeElement === last || !box.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
            }
            return;
        }
        if (e.key === 'Escape') {
            // 라이트박스가 위에 떠 있으면 그것부터 닫는다
            if (document.getElementById('gm-lightbox').style.display === 'flex') { closeLightbox(); return; }
            const open = OVERLAYS.find(id => document.getElementById(id).style.display === 'flex');
            if (open) closeOverlay(open);
            return;
        }
        // div/span/img 에 role=button 을 붙인 요소는 Enter/Space 로도 동작
        if ((e.key === 'Enter' || e.key === ' ') && e.target.matches && e.target.matches('[role=button]:not(button):not(a)')) {
            if (e.target.classList.contains('event-card')) return;  // 카드는 자체 핸들러
            e.preventDefault();
            e.target.click();
        }
    });
    """
    # ---- 코믹월드 335 부스 가이드 JS ----
    goods_js += """
    const CW = __CW_DATA__;
    let cwCart = {}, cwMission = {};

    const CWMAP_BOOTHS = [{"no":"BF-75·76","name":"독수리 크림빵집","genre":"아워노트 굿즈","x":62.679,"y":77.451,"gall":6767283},{"no":"BG-07·08","name":"파스텔 걸즈","genre":"뱅드림","x":31.062,"y":75.852,"gall":6742755},{"no":"BM-19","name":"걸즈밴드 유니버스","genre":"뱅드림·봇치·케이온·걸밴크","x":36.405,"y":62.774,"gall":6758002},{"no":"CI-07·08","name":"대걸즈밴드시대","genre":"뱅드림·걸밴크","x":21.821,"y":54.327,"gall":6770897},{"no":"CN-36","name":"신봤다(뽀뽀왕)","genre":"명일방주·뱅드림","x":30.507,"y":39.04,"gall":6770716},{"no":"CR-11","name":"활성산소(써지)","genre":"블루아카·스텔라이브·뱅드림","x":36.992,"y":52.589,"gall":6747966},{"no":"CT-11","name":"스텔뱅드림이좋아(풀공방)","genre":"뱅드림·스텔라이브","x":40.305,"y":52.622,"gall":6729180}];
    function openCwmapModal() {
        const wrap = document.getElementById('cwm-wrap'), list = document.getElementById('cwm-list');
        if (!list.childElementCount) {
            CWMAP_BOOTHS.forEach((b, i) => {
                const pin = document.createElement('div');
                pin.className = 'cwm-pin'; pin.id = 'cwm-pin-' + i; pin.textContent = b.no.split('·')[0];
                pin.style.left = b.x + '%'; pin.style.top = b.y + '%'; pin.title = b.no + ' ' + b.name;
                pin.onclick = () => focusCwmap(i);
                wrap.appendChild(pin);
                const it = document.createElement('div');
                it.className = 'cwm-item'; it.setAttribute('role', 'button'); it.tabIndex = 0;
                it.innerHTML = '<b>' + b.no + '</b>' + esc(b.name) + '<small>' + esc(b.genre) + '</small>'
                    + (b.gall ? '<a href="https://gall.dcinside.com/mgallery/board/view/?id=bang_dream&no=' + b.gall + '" target="_blank" rel="noopener" onclick="event.stopPropagation()">갤 홍보글 ↗</a>' : '');
                it.onclick = () => focusCwmap(i);
                it.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); focusCwmap(i); } };
                list.appendChild(it);
            });
        }
        openOverlay('cwmap-modal');
    }
    function focusCwmap(i) {
        document.querySelectorAll('.cwm-pin.on').forEach(p => p.classList.remove('on'));
        const pin = document.getElementById('cwm-pin-' + i), sc = document.getElementById('cwm-scroll');
        void pin.offsetWidth; pin.classList.add('on');
        sc.scrollTo({ left: pin.offsetLeft - sc.clientWidth / 2, top: pin.offsetTop - sc.clientHeight / 2, behavior: 'smooth' });
        sc.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
    function openCwModal() { buildCwModal(); renderCw(); openOverlay('cw-modal'); }
    function closeCwModal() { closeOverlay('cw-modal'); }

    function buildCwModal() {
        const meta = document.getElementById('cw-meta');
        if (meta.dataset.built) return;
        const i = CW.info;
        meta.innerHTML = `<span class="cw-chip">📍 ${esc(i.place)} <b>${esc(i.booth)}</b></span>
            <span class="cw-chip">📅 ${esc(i.date)}</span>
            <span class="cw-chip">🛍️ 품목별 최대 ${i.limit}개</span>
            <span class="cw-chip link" data-lb="${esc(i.event_img)}" tabindex="0" role="button">🖼️ 이벤트 공지 원본</span>
            <span class="cw-chip link" data-lb="${esc(i.sale_img)}" tabindex="0" role="button">🖼️ 판매 공지 원본</span>`;

        const cats = {};
        CW.goods.forEach(g => { (cats[g.cat] = cats[g.cat] || []).push(g); });
        let html = '';
        for (const c in cats) {
            const isChar = c.indexOf('캐릭터') === 0;
            html += `<div class="cw-cat">${esc(c)}</div>`;
            if (isChar) {
                html += '<div class="cw-grid">';
                cats[c].forEach(g => {
                    html += `<div class="cw-card" id="cwc-${g.id}" tabindex="0" role="button" aria-label="${esc(g.name)} 담기" onclick="cwAdd('${g.id}')" title="클릭: 담기">
                        <img src="${esc(g.thumb)}" alt="${esc(g.name)}">
                        <div class="nm">${esc(g.name)}</div>
                        <div class="qty" id="cwq-${g.id}"></div>
                    </div>`;
                });
                html += '</div>';
            } else {
                cats[c].forEach(g => {
                    html += `<div class="cw-row">
                        <img src="${esc(g.thumb)}" data-lb="${esc(g.full)}" tabindex="0" role="button" alt="${esc(g.name)}">
                        <div style="flex:1;cursor:pointer;" onclick="cwAdd('${g.id}')">
                            <div class="nm">${esc(g.name)}</div>
                            <div class="sz">${esc(g.size)} · ${g.price.toLocaleString()}원</div>
                        </div>
                        <button type="button" class="gm-add" style="background:#6a5cff;" onclick="cwAdd('${g.id}')">담기</button>
                    </div>`;
                });
            }
        }
        document.getElementById('cw-list').innerHTML = html;

        document.getElementById('cw-missions').innerHTML = CW.missions.map(m =>
            `<label class="cw-mission" id="cwm-${m.id}">
                <input type="checkbox" onchange="cwToggle('${m.id}', this.checked)">
                <span><span class="ml">${esc(m.label)}</span><span class="md">${esc(m.desc)}</span></span>
            </label>`).join('');

        document.getElementById('cw-rules').innerHTML =
            CW.info.rules.map(r => `<li>${r}</li>`).join('');
        meta.dataset.built = '1';
    }

    function cwAdd(id) {
        const lim = CW.info.limit;
        cwCart[id] = Math.min((cwCart[id] || 0) + 1, lim);
        renderCw();
    }
    function cwQty(id, d) { cwCart[id] = (cwCart[id] || 0) + d; if (cwCart[id] <= 0) delete cwCart[id]; renderCw(); }
    function cwToggle(id, on) { cwMission[id] = on; document.getElementById('cwm-'+id).classList.toggle('on', on); renderCw(); }

    function renderCw() {
        const ids = Object.keys(cwCart);
        const find = id => CW.goods.find(g => g.id === id);

        // 카드 선택 상태 갱신
        CW.goods.forEach(g => {
            const card = document.getElementById('cwc-' + g.id);
            if (!card) return;
            const q = cwCart[g.id] || 0;
            card.classList.toggle('picked', q > 0);
            document.getElementById('cwq-' + g.id).textContent = q ? '× ' + q : '';
        });

        const box = document.getElementById('cw-cart-items');
        if (ids.length === 0) {
            box.innerHTML = '<div class="gm-empty">왼쪽에서 굿즈를 담아보세요<br>(캐릭터 카드는 클릭하면 담깁니다)</div>';
        } else {
            box.innerHTML = ids.map(id => {
                const g = find(id), q = cwCart[id];
                return `<div class="gm-cart-row">
                    <span class="gm-cart-name">${esc(g.name)}</span>
                    <span class="gm-qtybox">
                        <button type="button" aria-label="하나 빼기" onclick="cwQty(\'${id}\',-1)">−</button><b>${q}</b><button type="button" aria-label="하나 더" onclick="cwQty(\'${id}\',1)">＋</button>
                    </span>
                    <span class="gm-cart-sub">${(g.price*q).toLocaleString()}원</span>
                </div>`;
            }).join('');
        }
        const total = ids.reduce((s, id) => s + find(id).price * cwCart[id], 0);
        const count = ids.reduce((s, id) => s + cwCart[id], 0);
        document.getElementById('cw-total').innerHTML =
            `${count}점 · 합계 <b>${total.toLocaleString()}원</b>`;
        const maxed = ids.filter(id => cwCart[id] >= CW.info.limit).length;
        document.getElementById('cw-warn').innerHTML = maxed
            ? `<div class="cw-warn">⚠️ ${maxed}개 품목이 1회 대기 한도(품목별 ${CW.info.limit}개)에 도달했습니다 — 더 사려면 재줄서기 필요</div>` : '';

        // 현장 이벤트 → 받을 수 있는 증정 굿즈 집계
        const got = {};
        CW.missions.forEach(m => {
            if (!cwMission[m.id]) return;
            m.gives.forEach(([p, n]) => { got[p] = (got[p] || 0) + n; });
        });
        document.getElementById('cw-prizes').innerHTML = Object.keys(CW.prizes).map(k => {
            const p = CW.prizes[k], n = got[k] || 0;
            return `<div class="cw-prize ${n?'on':''}">
                <img src="${esc(p.thumb)}" data-lb="${esc(CW.info.event_img)}" tabindex="0" role="button" alt="${esc(p.name)}">
                <span class="pn">${esc(p.name)}</span><span class="pc">${n}개</span>
            </div>`;
        }).join('');
    }
    """

    # ---- 카드 게임 페스티벌 2026 · 무겐다이 뮤타입 물판 JS ----
    goods_js += """
    const CG = __CG_DATA__;
    let cgCart = {};

    function openCgModal() { buildCgModal(); renderCg(); openOverlay('cg-modal'); }
    function closeCgModal() { closeOverlay('cg-modal'); }

    function buildCgModal() {
        const meta = document.getElementById('cg-meta');
        if (meta.dataset.built) return;
        const i = CG.info;
        meta.innerHTML = `<span class="cg-chip">📍 ${esc(i.place)}</span>
            <span class="cg-chip">🎲 추첨 <b>${esc(i.draw_time)}</b></span>
            <span class="cg-chip">🎤 퀴즈쇼&amp;사인회 ${esc(i.show_time)}</span>
            <span class="cg-chip">👤 ${esc(i.guests)}</span>
            <span class="cg-chip link" data-lb="${esc(i.goods_img)}" tabindex="0" role="button">🖼️ 굿즈 공지 원본</span>
            <span class="cg-chip link" data-lb="${esc(i.lottery_img)}" tabindex="0" role="button">🖼️ 추첨 공지 원본</span>`;

        document.getElementById('cg-list').innerHTML = CG.goods.map(g => {
            const tag = g.kind === '랜덤' ? '<span class="cg-tag rand">랜덤</span>'
                      : (g.kind === '종류별' ? '<span class="cg-tag">종류별</span>' : '');
            return `<div class="cg-row">
                <img src="${esc(g.thumb)}" data-lb="${esc(CG.info.goods_img)}" tabindex="0" role="button" alt="${esc(g.name)}">
                <div style="flex:1;cursor:pointer;" onclick="cgAdd('${g.id}')">
                    <div class="nm">${esc(g.name)}${tag}</div>
                    <div class="sz">${esc(g.size)} · ${g.price.toLocaleString()}원</div>
                </div>
                <button type="button" class="gm-add" style="background:#38b6ff;" onclick="cgAdd('${g.id}')">담기</button>
            </div>`;
        }).join('');

        document.getElementById('cg-rules').innerHTML =
            CG.info.rules.map(r => `<li>${r}</li>`).join('');
        meta.dataset.built = '1';
    }

    function cgAdd(id) { cgCart[id] = (cgCart[id] || 0) + 1; renderCg(); }
    function cgQty(id, d) { cgCart[id] = (cgCart[id] || 0) + d; if (cgCart[id] <= 0) delete cgCart[id]; renderCg(); }

    function renderCg() {
        const ids = Object.keys(cgCart);
        const find = id => CG.goods.find(g => g.id === id);
        const box = document.getElementById('cg-cart-items');
        if (ids.length === 0) {
            box.innerHTML = '<div class="gm-empty">왼쪽에서 굿즈를 담아보세요<br>3만원마다 사인회 추첨권 1회!</div>';
        } else {
            box.innerHTML = ids.map(id => {
                const g = find(id), q = cgCart[id];
                return `<div class="gm-cart-row">
                    <span class="gm-cart-name">${esc(g.name)}</span>
                    <span class="gm-qtybox">
                        <button type="button" aria-label="하나 빼기" onclick="cgQty(\'${id}\',-1)">−</button><b>${q}</b><button type="button" aria-label="하나 더" onclick="cgQty(\'${id}\',1)">＋</button>
                    </span>
                    <span class="gm-cart-sub">${(g.price*q).toLocaleString()}원</span>
                </div>`;
            }).join('');
        }
        const total = ids.reduce((s, id) => s + find(id).price * cgCart[id], 0);
        const count = ids.reduce((s, id) => s + cgCart[id], 0);
        document.getElementById('cg-total').innerHTML =
            `${count}점 · 합계 <b>${total.toLocaleString()}원</b>`;

        const per = CG.info.per_draw, max = CG.info.max_draw;
        const raw = Math.floor(total / per);
        const draws = Math.min(raw, max);
        const rest = total % per;
        let sub;
        if (raw >= max) {
            sub = `1회 구매 기준 최대 ${max}회에 도달했습니다. 더 받으려면 <b>결제를 나눠서</b> 진행해야 합니다.`;
        } else if (total === 0) {
            sub = `${per.toLocaleString()}원 구매마다 추첨 1회 (1회 구매당 최대 ${max}회)`;
        } else {
            sub = `다음 추첨권까지 <b>${(per - rest).toLocaleString()}원</b> 남았습니다.`;
        }
        const pct = raw >= max ? 100 : Math.round(rest / per * 100);
        document.getElementById('cg-draw').innerHTML = `<div class="cg-draw">
            🎲 예상 추첨 횟수 <span class="big">${draws}회</span>
            <div class="cg-bar"><i style="width:${pct}%"></i></div>
            <div class="sub">${sub}</div>
        </div>`;
    }
    """
    # ---- AGF KOREA 2026 물판 계산기 JS (탭 2개, 장바구니도 따로) ----
    goods_js += """
    const AGF = __AGF_DATA__;
    const agfCart = { bushi: {}, ournotes: {} };
    let agfCur = 'bushi';

    function openAgfModal() { agfTab(agfCur); openOverlay('agf-modal'); }
    function closeAgfModal() { closeOverlay('agf-modal'); }

    function agfTab(t) {
        agfCur = t;
        const D = AGF[t];
        document.getElementById('agf-modal').dataset.tab = t;
        document.querySelectorAll('#agf-modal .ag-tab').forEach(b => b.setAttribute('aria-selected', b.dataset.t === t));
        document.getElementById('agf-meta').innerHTML =
            `<span style="font-weight:800;color:var(--ag);background:var(--ag-soft);padding:3px 9px;border-radius:8px;font-size:1.02em">📍 부스 ${esc(D.place)}</span><span>${esc(D.date)}</span>` +
            D.imgs.map(([l, u]) => `<a data-lb="${esc(u)}" tabindex="0" role="button">${esc(l)}</a>`).join('');
        let grp = '';
        document.getElementById('agf-list').innerHTML = D.goods.map(g => {
            const head = g.group !== grp ? `<div class="ag-grp">${esc(grp = g.group)}</div>` : '';
            const opt = (key, label, price) => `<div class="ag-opt">
                    <span class="pr">${label ? `<small>${label}</small>` : ''}${price.toLocaleString()}원</span>
                    <span class="ag-step" id="ags-${key}">
                        <button type="button" aria-label="빼기" onclick="agfQty('${key}',-1)">−</button><b>0</b><button type="button" aria-label="더하기" onclick="agfQty('${key}',1)">＋</button>
                    </span></div>`;
            return `${head}<div class="ag-row">
                <img src="${esc(g.thumb)}" data-lb="${esc(g.full)}" tabindex="0" role="button" alt="${esc(g.name)}" loading="lazy">
                <div class="tx">
                    <div class="nm">${esc(g.name)}${g.note ? `<span class="nt">${esc(g.note)}</span>` : ''}</div>
                    ${!g.price ? '<div class="ag-opt"><span class="pr" style="color:#999">가격 미공개</span></div>' : opt(g.id, g.box ? '팩' : '', g.price)}${g.box ? opt(g.id + '__box', '박스', g.box) : ''}
                </div></div>`;
        }).join('');
        renderAgf();
        document.getElementById('agf-body').scrollTop = 0;
        document.getElementById('agf-list').scrollTop = 0;
    }

    function agfItem(key) {
        const box = key.endsWith('__box'), id = box ? key.slice(0, -5) : key;
        const g = AGF[agfCur].goods.find(x => x.id === id);
        return { g, box, price: box ? g.box : g.price, name: g.name + (box ? ' (박스)' : '') };
    }
    function agfQty(key, d) {
        const c = agfCart[agfCur], lim = AGF[agfCur].limit;
        const n = Math.max(0, (c[key] || 0) + d);
        if (lim && n > lim) return;
        if (n) c[key] = n; else delete c[key];
        renderAgf();
    }
    function agfReset() { agfCart[agfCur] = {}; renderAgf(); }

    // 결제 1회분 기준 특전 카드
    function agfPerk(title, got, max, per, total, desc, unit) {
        const raw = Math.floor(total / per);
        const rest = total % per;
        const full = raw >= max;
        const pct = full ? 100 : Math.round(rest / per * 100);
        const next = total === 0 ? `${per.toLocaleString()}원마다 ${unit} 1`
            : full ? `결제 1회 최대치${raw > max ? ` · 나눠 결제하면 최대 <b>${raw}${unit}</b>` : ''}`
            : `다음까지 <b>${(per - rest).toLocaleString()}원</b>`;
        return `<div class="ag-perk ${got ? 'hot' : ''}">
            <div class="pt"><span>${title}</span><b>${got}${unit}</b></div>
            <div class="ag-bar"><i style="width:${pct}%"></i></div>
            <div class="pd">${next}</div>
            <div class="pd">${desc}</div></div>`;
    }

    function renderAgf() {
        const D = AGF[agfCur], c = agfCart[agfCur], keys = Object.keys(c);
        const total = keys.reduce((s, k) => s + agfItem(k).price * c[k], 0);
        const count = keys.reduce((s, k) => s + c[k], 0);
        D.goods.forEach(g => [g.id, g.id + '__box'].forEach(k => {
            const el = document.getElementById('ags-' + k);
            if (!el) return;
            const n = c[k] || 0;
            el.querySelector('b').textContent = n;
            el.classList.toggle('on', n > 0);
            el.children[0].disabled = n === 0;
            el.children[2].disabled = !!(D.limit && n >= D.limit);
        }));

        let perks = '';
        if (agfCur === 'bushi') {
            perks += agfPerk('사인회 추첨', Math.min(5, Math.floor(total / 20000)), 5, 20000, total,
                '<b>12/5(토) 아이바 아이나 · 12/6(일) 와타세 유즈키</b><br>각 16:45~, 30명 · 1회 결제 2만원당 1회, 최대 5회', '회');
            perks += agfPerk('특제 아크릴 코스터', Math.min(2, Math.floor(total / 40000)), 2, 40000, total,
                '1회 결제 4만원 이상 증정 · 결제당 최대 2개(전 5종 랜덤). 2개째 기준은 4만원당 1개로 계산', '개');
            perks += `<div class="ag-perk ${total ? 'hot' : ''}"><div class="pt"><span>특제 쇼핑백</span><b>${total ? 1 : 0}개</b></div>
                <div class="pd">결제 1회당 1개</div></div>`;
        } else {
            perks += agfPerk('밴드 투명 카드 VOL.1', Math.min(5, Math.floor(total / 50000)), 5, 50000, total,
                '1회 결제 5만원 이상 증정 · 결제당 최대 5장(전 5종 랜덤, 600장 한정). 5만원당 1장으로 계산', '장');
        }
        const lines = keys.length
            ? `<div class="ag-items">${keys.map(k => { const it = agfItem(k);
                return `<div><span>${esc(it.name)} <span class="x">×${c[k]}</span></span><span>${(it.price * c[k]).toLocaleString()}원</span></div>`; }).join('')}</div>`
            : '<div class="ag-empty">＋ 를 눌러 담아보세요</div>';
        const warn = D.limit && keys.some(k => c[k] >= D.limit) ? `<div class="ag-warn">품목별 최대 ${D.limit}개까지 구매 가능</div>` : '';

        document.getElementById('agf-sum').innerHTML = `
            <div class="ag-total"><span>${count}점</span><b>${total.toLocaleString()}원</b></div>
            ${lines}${warn}${perks}
            ${keys.length ? '<button type="button" class="ag-reset" onclick="agfReset()">비우기</button>' : ''}
            <details><summary>구매 규칙</summary><ul>${D.rules.map(r => `<li>${r}</li>`).join('')}</ul>
            <div style="margin-top:6px;color:#999;">출처: ${esc(D.src)}</div></details>`;
        const main = agfCur === 'bushi' ? `추첨 ${Math.min(5, Math.floor(total / 20000))}회` : `카드 ${Math.min(5, Math.floor(total / 50000))}장`;
        document.getElementById('agf-bottom').innerHTML =
            `<span><b>${total.toLocaleString()}원</b> · ${main}</span>
             <button type="button" onclick="document.getElementById('agf-sum').scrollIntoView({behavior:'smooth'})">합계 보기</button>`;
    }
    """
    # ---- 애니플러스 MyGO 콜라보 카페 메뉴판 JS (카페 / 굿즈 영수증 따로) ----
    goods_js += """
    const MGC = __MGC_DATA__;
    const mgcCart = { menu: {}, goods: {} };
    let mgcCur = 'menu';
    const MGC_SEC_NOTE = { 'Special Menu': '1~2주차 · 매일 한정', 'Take-out Only': '포장 전용', 'Goods': '애니플러스 오프라인 샵' };

    function openMgcModal() {
        document.getElementById('mgc-meta').innerHTML =
            '<span>📍 애니플러스 합정점 · 부산 서면점</span><span>2026.12.24(목) ~ 2027.2.7(일)</span>' +
            MGC.imgs.map(([l, u]) => `<a data-lb="${esc(u)}" tabindex="0" role="button">${esc(l)}</a>`).join('');
        mgcTab(mgcCur); openOverlay('mgc-modal');
    }
    function closeMgcModal() { closeOverlay('mgc-modal'); }

    function mgcTab(t) {
        mgcCur = t;
        document.querySelectorAll('#mgc-modal .mc-tab').forEach(b => b.setAttribute('aria-selected', b.dataset.t === t));
        const list = MGC[t];
        const secs = [...new Set(list.map(g => g.sec))];
        document.getElementById('mgc-list').innerHTML = secs.map(sec => {
            const cards = list.filter(g => g.sec === sec).map(g => {
                const sp = g.sec === 'Special Menu';
                return `<div class="mc-card ${sp ? 'special' : ''}" id="mgcc-${g.id}" style="--cc:var(--c-${g.ch || 'all'})">
                    <div class="ph" data-lb="${esc(g.full)}" tabindex="0" role="button" aria-label="${esc(g.name)} 원본 이미지">
                        <img src="${esc(g.thumb)}" alt="" loading="lazy"><span class="q"></span></div>
                    <div class="bd">
                        ${sp ? '<span class="badge">Special</span>' : ''}
                        <div class="nm">${esc(g.name)}</div>
                        ${g.desc ? `<div class="ds">${esc(g.desc)}</div>` : ''}
                        ${g.note ? `<span class="nt">${esc(g.note)}</span>` : ''}
                        <div class="ft"><span class="pr">${g.price.toLocaleString()}원</span>
                            <span class="mc-step"><button type="button" aria-label="${esc(g.name)} 빼기" onclick="mgcQty('${g.id}',-1)">−</button><b>0</b><button type="button" aria-label="${esc(g.name)} 더하기" onclick="mgcQty('${g.id}',1)">＋</button></span>
                        </div></div></div>`;
            }).join('');
            return `<div class="mc-sec">${esc(sec)}${MGC_SEC_NOTE[sec] ? `<small>${MGC_SEC_NOTE[sec]}</small>` : ''}</div><div class="mc-grid">${cards}</div>`;
        }).join('');
        renderMgc();
        document.getElementById('mgc-body').scrollTop = 0;
        document.getElementById('mgc-list').scrollTop = 0;
    }

    function mgcFind(id) { return MGC.menu.find(x => x.id === id) || MGC.goods.find(x => x.id === id); }
    function mgcQty(id, d) {
        const c = mgcCart[mgcCur], n = Math.max(0, (c[id] || 0) + d);
        if (n) c[id] = n; else delete c[id];
        renderMgc();
    }
    function mgcReset(t) { mgcCart[t] = {}; renderMgc(); }
    function mgcTotals(t) {
        const c = mgcCart[t], ks = Object.keys(c);
        return { ks, total: ks.reduce((s, k) => s + mgcFind(k).price * c[k], 0), count: ks.reduce((s, k) => s + c[k], 0) };
    }
    function mgcPk(img, title, sub, got, unit, bar) {
        return `<div class="mc-pk ${got ? 'hot' : ''}"><img src="${esc(img)}" data-lb="${esc(img)}" tabindex="0" role="button" alt="">
            <div class="t">${title}<small>${sub}</small>${bar != null ? `<div class="mc-bar"><i style="width:${bar}%"></i></div>` : ''}</div><b>${got}${unit}</b></div>`;
    }
    function mgcStep(total, per) {
        if (!total) return [`${(per / 10000)}만원마다 1`, 0];
        const r = total % per;
        return [`다음까지 ${(per - r).toLocaleString()}원`, Math.round(r / per * 100)];
    }

    // (참고) 합정 딜라이트스퀘어 건물 자체 사은품 행사 — 콜라보 카페 특전 아님, 방갤 6805452 포스터 사진 기준
    const DLT = [[300000, '브리츠 블루투스 스피커'], [200000, '필립스 키즈 헤드폰'], [150000, '포트메리온 접시'],
                 [100000, '필립스 보풀제거기'], [70000, '바세린 로션 1L 또는 캡슐세제'], [30000, '액체세제']];
    function mgcDelight(sum) {
        const hit = DLT.find(([p]) => sum >= p), next = [...DLT].reverse().find(([p]) => sum < p);
        const lo = hit ? hit[0] : 0, bar = next ? Math.round((sum - lo) / (next[0] - lo) * 100) : 100;
        const sub = next ? `${next[1]}까지 ${(next[0] - sum).toLocaleString()}원` : '최고 단계';
        return `<div class="mc-rc"><h4><span>🎁 (참고) 합정 건물 사은품</span><span>12/19~12/31</span></h4>
            <div class="mc-perks"><div class="mc-pk ${hit ? 'hot' : ''}" style="grid-template-columns:1fr auto;">
                <div class="t">${hit ? esc(hit[1]) : '3만원부터 증정'}<small>카페+굿즈 합산 ${sum.toLocaleString()}원 · ${sub}</small>
                <div class="mc-bar"><i style="width:${bar}%"></i></div></div>
                <b style="font-size:0.85rem;">${hit ? hit[0] / 10000 + '만원↑' : '-'}</b></div></div>
            <div style="margin-top:8px;padding:6px 9px;border-radius:8px;background:#fdecea;color:#b3261e;font-size:0.78rem;font-weight:700;">⚠ 조기 품절 가능 · 12/27 오후 3만원 세제·7만원 캡슐세제 품절 후기 · 재고는 현장 확인</div>
            <div style="margin-top:6px;color:#888;font-size:0.72rem;line-height:1.5;">콜라보 카페 특전이 아닌 딜라이트스퀘어 자체 행사 · 합정점만 · 2차 상가동·교보 영수증 합산(1차 상가동 제외) · 사은품 1개 · 13:00~20:00 2차 상가 지급 장소 ·
                <a href="https://gall.dcinside.com/mgallery/board/view/?id=bang_dream&no=6805452" target="_blank" rel="noopener" style="color:inherit;">포스터 사진(방갤)</a></div></div>`;
    }

    function renderMgc() {
        [...MGC.menu, ...MGC.goods].forEach(g => {
            const el = document.getElementById('mgcc-' + g.id);
            if (!el) return;
            const n = mgcCart[mgcCur][g.id] || 0;
            el.classList.toggle('on', n > 0);
            el.querySelector('.q').textContent = '×' + n;
            el.querySelector('.mc-step b').textContent = n;
            el.querySelector('.mc-step button').disabled = n === 0;
        });
        const M = mgcTotals('menu'), G = mgcTotals('goods'), B = MGC.bonus;
        document.getElementById('mgc-cnt-menu').textContent = M.count ? M.count : '';
        document.getElementById('mgc-cnt-goods').textContent = G.count ? G.count : '';
        const lines = (t, T) => T.ks.length
            ? `<div class="mc-items">${T.ks.map(k => { const g = mgcFind(k);
                return `<div><span>${esc(g.name)} <span class="x">×${mgcCart[t][k]}</span></span><span>${(g.price * mgcCart[t][k]).toLocaleString()}</span></div>`; }).join('')}</div>`
            : `<div class="mc-empty">＋ 를 눌러 담아보세요</div>`;

        const omu = mgcCart.menu.sp_omu || 0, can = mgcCart.menu.t_can || 0;
        let mp = mgcPk(B.postcard, '카페 엽서 (1~2주차)', '10종 중 랜덤 · 메뉴 1개당 1장 기준', M.count, '장');
        if (omu) mp += mgcPk(B.plate, '특전 아크릴 플레이트', '블루 오므라이스 주문 시', omu, '개');
        if (can) mp += mgcPk(MGC.menu.find(x => x.id === 't_can').thumb, '캔 부착 스티커', '6종 중 랜덤', can, '장');

        const st = Math.floor(G.total / 20000), po = Math.floor(G.total / 50000);
        const [s1, b1] = mgcStep(G.total, 20000), [s2, b2] = mgcStep(G.total, 50000);
        const gp = mgcPk(B.sticker, 'BACKSTAGE PASS 스티커', `5종 랜덤 · 2만원당 1장 · ${s1}`, st, '장', b1)
                 + mgcPk(B.poster, '홀로그램 A4 포스터', `4종 랜덤 · 5만원당 1장 · ${s2}`, po, '장', b2);

        document.getElementById('mgc-sum').innerHTML = `
            <div class="mc-rc"><h4><span>☕ 카페 영수증</span><span>${M.count}개</span></h4>${lines('menu', M)}
                <div class="tot"><span>합계</span><b>${M.total.toLocaleString()}원</b></div>
                <div class="mc-perks">${mp}</div>
                ${M.ks.length ? `<button type="button" class="mc-reset" onclick="mgcReset('menu')">메뉴 비우기</button>` : ''}</div>
            <div class="mc-rc"><h4><span>🛍 굿즈 영수증 (단일 결제 기준)</span><span>${G.count}점</span></h4>${lines('goods', G)}
                <div class="tot"><span>합계</span><b>${G.total.toLocaleString()}원</b></div>
                <div class="mc-perks">${gp}</div>
                ${G.ks.length ? `<button type="button" class="mc-reset" onclick="mgcReset('goods')">굿즈 비우기</button>` : ''}</div>
            ${M.total && G.total ? `<div style="text-align:right;font-size:0.82rem;color:#555;">총 <b style="font-size:1.05rem;color:var(--ink)">${(M.total + G.total).toLocaleString()}원</b></div>` : ''}
            ${mgcDelight(M.total + G.total)}
            <details><summary>특전 · 구매 규칙</summary><ul>${MGC.rules.map(r => `<li>${r}</li>`).join('')}</ul>
            <div style="margin-top:6px;color:#999;">출처: ${esc(MGC.src)}</div></details>`;
        document.getElementById('mgc-bottom').innerHTML =
            `<span>카페 <b>${M.total.toLocaleString()}</b> · 굿즈 <b>${G.total.toLocaleString()}</b>원</span>
             <button type="button" onclick="document.getElementById('mgc-sum').scrollIntoView({behavior:'smooth'})">영수증 보기</button>`;
    }
    """
    # ---- 아워 노트 그라떼 메뉴판 JS: 메뉴·베이스 고르고 도안 누르면 담김 ----
    goods_js += """
    const GONS = __GON_DATA__;
    let GON = GONS.on, gonKey = 'on', gonAddon = 0;
    const gonCart = {};           // key = menu|base|design → qty
    let gonMenu = 'latte', gonBase = 0;

    function openGonModal(key) {
        key = key || 'on';
        if (key !== gonKey) { gonKey = key; GON = GONS[key]; gonMenu = 'latte'; gonBase = 0; gonAddon = 0;
            Object.keys(gonCart).forEach(k => delete gonCart[k]); }
        document.querySelector('#gon-modal .ey').textContent = GON.ey;
        document.getElementById('gon-modal-title').textContent = GON.title;
        document.getElementById('gon-meta').innerHTML = GON.meta +
            GON.imgs.map(([l, u]) => `<a data-lb="${esc(u)}" tabindex="0" role="button">${esc(l)}</a>`).join('');
        renderGonList(); openOverlay('gon-modal');
        document.getElementById('gon-body').scrollTop = 0;
    }
    function closeGonModal() { closeOverlay('gon-modal'); }
    const gonM = id => GON.menus.find(m => m.id === id);
    const gonBand = n => { let b = GON.bands[0]; GON.bands.forEach(x => { if (n >= x[1]) b = x; }); return b; };
    const gonImg = n => GON.thumb + 'd' + String(n).padStart(2, '0') + '.jpg' + (GON.ver || '');

    function gonPick(id) { gonMenu = id; gonBase = 0; renderGonList(); }
    function gonPickBase(i) { gonBase = i; renderGonList(); }

    function renderGonList() {
        const M = gonM(gonMenu);
        let h = `<div class="gn-step-t"><i>1</i>메뉴 고르기</div><div class="gn-menus">` +
            GON.menus.map(m => `<button type="button" class="gn-menu" aria-pressed="${m.id === gonMenu}" onclick="gonPick('${m.id}')">
                <img src="${esc(m.thumb)}" alt=""><div class="n">${esc(m.name)}</div><div class="p">${m.price.toLocaleString()}원</div></button>`).join('') + '</div>';
        if (M.bases.length) h += `<div class="gn-step-t"><i>2</i>베이스 고르기</div><div class="gn-bases">` +
            M.bases.map((b, i) => `<button type="button" class="gn-base" aria-pressed="${i === gonBase}" onclick="gonPickBase(${i})">${i + 1}. ${esc(b)}</button>`).join('') + '</div>';
        h += `<div class="gn-step-t"><i>${M.bases.length ? 3 : 2}</i>도안 눌러서 담기</div><div class="gn-tip">누를 때마다 「${esc(M.name)}${M.bases.length ? ' · ' + esc(M.bases[gonBase]) : ''}」 1개씩 추가</div>`;
        GON.bands.forEach(([name, st, col, cnt]) => {
            h += `<div class="gn-band" style="--bc:${col}">${esc(name)}</div><div class="gn-designs">`;
            for (let n = st; n < st + (cnt || 5); n++) h += `<button type="button" class="gn-d" id="gond-${n}" style="--bc:${col}" aria-label="${esc(name)} 도안 ${n}번 담기" onclick="gonAdd(${n})"><img src="${gonImg(n)}" alt="" loading="lazy"><span class="q"></span></button>`;
            h += '</div>';
        });
        document.getElementById('gon-list').innerHTML = h;
        renderGon();
    }
    function gonAdd(n) { const k = `${gonMenu}|${gonM(gonMenu).bases.length ? gonBase : -1}|${n}`; gonCart[k] = (gonCart[k] || 0) + 1; renderGon(); }
    function gonQty(k, d) { const v = (gonCart[k] || 0) + d; if (v > 0) gonCart[k] = v; else delete gonCart[k]; renderGon(); }
    function gonReset() { Object.keys(gonCart).forEach(k => delete gonCart[k]); gonAddon = 0; renderGon(); }
    function gonAddonQty(d) { gonAddon = Math.max(0, gonAddon + d); renderGon(); }

    function renderGon() {
        const ks = Object.keys(gonCart);
        let total = 0, count = 0, latteSum = 0; const perD = {};
        const lines = ks.map(k => {
            const [mid, bi, n] = k.split('|'), M = gonM(mid), q = gonCart[k];
            total += M.price * q; count += q; perD[n] = (perD[n] || 0) + q;
            if (mid === 'latte') latteSum += M.price * q;
            const b = +bi >= 0 ? ' · ' + M.bases[+bi] : '';
            return `<div class="gn-line"><img src="${gonImg(n)}" alt=""><div class="t">${esc(M.name)}<small>${n}번 도안 (${esc(gonBand(+n)[0])})${esc(b)}</small></div>
                <span class="gn-qty"><button type="button" aria-label="빼기" onclick="gonQty('${k}',-1)">−</button><b>${q}</b><button type="button" aria-label="더하기" onclick="gonQty('${k}',1)">＋</button></span>
                <span style="min-width:58px;text-align:right">${(M.price * q).toLocaleString()}</span></div>`;
        }).join('');
        for (let n = 1; n <= 30; n++) { const el = document.getElementById('gond-' + n); if (!el) continue;
            el.classList.toggle('on', !!perD[n]); el.querySelector('.q').textContent = perD[n] || ''; }
        const segs = s => s.split(' · ').map(x => `<span>${esc(x)}</span>`).join(' · ');
        const A = GON.addon;
        if (A) { gonAddon = Math.min(gonAddon, count); total += A.price * gonAddon; }
        const perkN = GON.perk.per === 'menu' ? count : Math.floor(latteSum / GON.perk.per);
        const addonHtml = A ? `<div class="gn-br ${gonAddon ? 'hot' : ''}"><div class="pt"><span>유상 특전 · ${esc(A.name)}</span>
                <span class="gn-qty"><button type="button" aria-label="빼기" onclick="gonAddonQty(-1)">−</button><b>${gonAddon}</b><button type="button" aria-label="더하기" onclick="gonAddonQty(1)">＋</button></span></div>
                <div class="imgs">${A.imgs.map(u => `<img class="round" src="${esc(u)}" data-lb="${esc(u)}" tabindex="0" role="button" alt="">`).join('')}</div>
                <div class="pd">${segs(A.desc + ' · 지금 최대 ' + count + '개 · ' + (A.price * gonAddon).toLocaleString() + '원')}</div></div>` : '';
        document.getElementById('gon-sum').innerHTML = `
            <div class="gn-rc"><h4><span>🧾 주문 내역</span><span>${count}점</span></h4>
                ${lines || '<div class="gn-empty">도안을 눌러 담아보세요</div>'}
                ${A && gonAddon ? `<div class="gn-line"><div class="t">${esc(A.name)}<small>유상 특전</small></div><span>×${gonAddon}</span><span style="min-width:58px;text-align:right">${(A.price * gonAddon).toLocaleString()}</span></div>` : ''}
                <div class="gn-tot"><span>합계</span><b>${total.toLocaleString()}원</b></div></div>
            <div class="gn-br ${perkN ? 'hot' : ''}"><div class="pt"><span>${esc(GON.perk.label)}</span><b>${perkN}장</b></div>
                <div class="imgs">${GON.bromides.map(u => `<img class="${GON.perk.tall ? 'tall' : ''}" src="${esc(u)}" data-lb="${esc(u)}" tabindex="0" role="button" alt="">`).join('')}</div>
                <div class="pd">${segs(GON.perk.desc + (GON.perk.per === 'menu' ? '' : ' · 지금 그라떼 ' + latteSum.toLocaleString() + '원'))}</div></div>
            ${addonHtml}
            ${ks.length ? '<button type="button" class="gn-reset" onclick="gonReset()">비우기</button>' : ''}
            <details><summary>특전 · 안내</summary><ul>${GON.rules.map(r => `<li>${r}</li>`).join('')}</ul>
            <div style="margin-top:6px;color:#999;">출처: ${esc(GON.src)}</div></details>`;
        document.getElementById('gon-bottom').innerHTML =
            `<span><b>${total.toLocaleString()}원</b> · ${GON.perk.per === 'menu' ? '브로마이드' : '카드'} ${perkN}장</span>
             <button type="button" onclick="document.getElementById('gon-sum').scrollIntoView({behavior:'smooth'})">주문 보기</button>`;
    }
    """
    goods_js = goods_js.replace('__AGF_DATA__', agf_json)
    goods_js = goods_js.replace('__GON_DATA__', gon_json)
    goods_js = goods_js.replace('__MGC_DATA__', mgc_json)
    goods_js = goods_js.replace('__CW_DATA__', cw_json)
    goods_js = goods_js.replace('__CG_DATA__', cgf_json)
    goods_js = goods_js.replace('__CAFE_GOODS__', cafe_goods_json)
    goods_js = goods_js.replace('__CAFE_BONUS__', cafe_bonus_json)

    # HTML 생성 (HTML/CSS/JS 부분은 기존과 동일하므로 그대로 유지)
    html = f"""
<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="color-scheme" content="light">
    <title>BanG Dream! 한국 오프라인 이벤트 목록</title>

    <script defer src='https://cdn.jsdelivr.net/npm/fullcalendar@6.1.10/index.global.min.js'></script>
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <script defer src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>

    <style>
        :root {{
            --bg: #f4f6f8;
            --accent: #ff4081;
            --dark: #333;
            --gray: #b0b0b0;
            color-scheme: light;
        }}
        body {{
            margin: 0; padding: 0;
            font-family: 'Pretendard', -apple-system, sans-serif;
            background: var(--bg);
            height: 100vh;
            display: flex;
            overflow: hidden;
            color: var(--dark);
        }}
        body.modal-open {{ overflow: hidden !important; }}
        body.modal-open #site-nav {{ display: none; }}
        .btn-super-main {{ word-break: keep-all; }}
        :focus-visible {{ outline: 3px solid #1a73e8; outline-offset: 2px; }}

        .left-panel {{
            width: 50%;
            padding: 25px;
            background: #fff;
            border-right: 1px solid #e0e0e0;
            box-sizing: border-box;
            display: flex;
            flex-direction: column;
            z-index: 10;
            min-width: 0;
        }}

        h1.page-title {{
            font-size: 1.8rem;
            margin: 0 0 18px 0;
            color: var(--accent);
            font-weight: 800;
            text-align: center;
            flex-shrink: 0;
            word-break: keep-all;
        }}

        .tab-bar {{
            display: flex;
            gap: 8px;
            margin-bottom: 18px;
            flex-shrink: 0;
        }}
        .tab-btn {{
            flex: 1;
            padding: 12px 10px;
            border: 2px solid #eee;
            background: #fafafa;
            color: #666;
            font-size: 1rem;
            font-weight: 700;
            border-radius: 10px;
            cursor: pointer;
            transition: 0.2s;
        }}
        .tab-btn:hover {{ border-color: var(--accent); color: var(--accent); }}
        .tab-btn.active {{
            background: var(--accent);
            border-color: var(--accent);
            color: #fff;
            box-shadow: 0 4px 10px rgba(233, 30, 99, 0.2);
        }}

        .card-list-container {{
            flex: 1;
            overflow-y: auto;
            padding-right: 5px;
        }}

        #card-list {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 15px;
        }}

        .footer-credits {{
            text-align: center;
            font-size: 0.8rem;
            color: #666;
            padding-top: 20px;
            margin-top: auto;
            font-weight: 500;
            line-height: 1.4;
            font-family: 'Courier New', monospace;
        }}

        .event-card {{
            background: #ffffff;
            border: 1px solid #eee;
            border-radius: 12px;
            padding: 15px;
            cursor: pointer;
            transition: all 0.2s ease;
            position: relative;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            min-width: 0;
        }}
        .event-card:hover {{
            transform: translateY(-3px);
            box-shadow: 0 5px 15px rgba(0,0,0,0.08);
            border-color: var(--accent);
        }}
        .event-card:focus-visible {{ outline: 3px solid #1a73e8; outline-offset: 2px; }}
        .event-card.active {{
            border: 2px solid var(--accent);
            background: #fff0f5;
        }}

        .card-badge {{
            align-self: flex-start; display: inline-block; margin-bottom: 7px;
            padding: 2px 9px; border-radius: 999px; font-size: 0.75rem; font-weight: 800;
            background: #eef1f5; color: #4a5568;
        }}
        .card-badge.live {{ background: #e6f9ee; color: #12803f; }}
        .card-badge.soon {{ background: #fff0f5; color: #c2185b; }}
        .card-title {{ font-size: 1.1rem; font-weight: 700; margin-bottom: 8px; word-break: keep-all; overflow-wrap: anywhere; }}
        .card-date {{ font-size: 0.85rem; color: #666; margin-bottom: 5px; }}
        .card-loc {{ font-size: 0.85rem; color: #555; font-weight: 500; overflow-wrap: anywhere; }}

        .right-panel {{
            width: 50%;
            display: flex;
            flex-direction: column;
            min-width: 0;
        }}

        .top-calendar {{
            height: 38%;
            padding: 20px;
            background: #fff;
            border-bottom: 1px solid #ddd;
            overflow: hidden;
            box-sizing: border-box;
            min-height: 300px;
        }}
        .fc .fc-toolbar-title {{ white-space: nowrap; }}
        /* 칸이 낮아도 이벤트 막대가 들어가도록 날짜 숫자를 작게 */
        .fc .fc-daygrid-day-number {{ padding: 1px 4px; font-size: 0.78rem; }}
        .fc .fc-daygrid-day-top {{ line-height: 1.2; }}
        .fc .fc-daygrid-event {{ font-size: 0.72rem; }}
        .fc .fc-daygrid-day-events {{ margin-bottom: 1px; }}

        .bottom-container {{
            height: 62%;
            display: grid;
            grid-template-columns: 1fr 1fr;
            background: #fff;
            min-height: 0;
        }}

        .info-area {{
            min-width: 0;
            padding: 25px;
            box-sizing: border-box;
            border-right: 1px solid #eee;
            overflow-y: auto;
            display: flex;
            flex-direction: column;
            background: #fcfcfc;
        }}

        .map-area {{
            position: relative;
            min-width: 0;
            min-height: 0;
        }}
        #map {{ width: 100%; height: 100%; z-index: 1; }}

        .panel-header {{ font-size: 1.4rem; font-weight: 800; margin-bottom: 8px; color: var(--accent); line-height: 1.2; word-break: keep-all; overflow-wrap: anywhere; flex: 0 0 auto; }}
        .panel-meta {{ font-size: 0.88rem; color: #555; margin-bottom: 14px; line-height: 1.5; flex: 0 0 auto; overflow-wrap: anywhere; }}
        .empty-msg {{ color: #666; text-align: center; margin-top: 50px; line-height: 1.6; }}

        .btn-group {{ display: flex; flex-direction: column; gap: 8px; margin: 6px 0 4px; flex: 0 0 auto; }}
        .btn {{
            padding: 10px 14px; border-radius: 8px; text-decoration: none;
            font-size: 0.9rem; font-weight: 600; color: white; border: none; cursor: pointer;
            display: flex; align-items: center; justify-content: space-between; transition: 0.2s;
        }}
        .btn:hover {{ opacity: 0.9; transform: translateX(3px); }}
        .btn-naver {{ background-color: #03C75A; }}
        .btn-zoom {{ background-color: #fff; color: #c2185b; border: 1.5px solid #ffc1d9; font-family: inherit; text-align: left; }}
        .btn-kakao {{ background-color: #FEE500; color: #191919; }}

        .note-text {{ font-size: 0.9rem; background: #fff3cd; color: #856404; padding: 12px; border-radius: 8px; margin-bottom: 15px; overflow-wrap: anywhere; }}

        /* 비고를 【머리말】 단위로 쪼개 카드로 표시 (양일 행사 토/일 구분용) */
        /* .info-area 가 flex column 이라 flex:none 이 없으면 카드가 찌부러진다 */
        .note-text, .note-sec {{ flex: 0 0 auto; }}
        .note-sec {{ margin-bottom: 10px; border-radius: 10px; overflow: hidden; border: 1px solid #ffe08a; background: #fffdf5; }}
        /* 장소별 안내 버튼(비고 【@장소번호|제목|사진】) : 누르면 사진·상세 위치가 펼쳐짐 */
        .spot {{ flex: 0 0 auto; margin-bottom: 10px; border: 1px solid #ffb3cf; border-radius: 10px; overflow: hidden; background: #fff; }}
        .spot-btn {{ width: 100%; display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 12px 14px; border: 0; background: #fff2f7; color: #c2185b; font: inherit; font-size: 0.92rem; font-weight: 700; text-align: left; cursor: pointer; word-break: keep-all; }}
        .spot-btn:hover {{ background: #ffe4ee; }}
        .spot-btn:focus-visible {{ outline: 3px solid #1a73e8; outline-offset: -3px; }}
        .spot-arrow {{ flex: none; transition: transform .2s; }}
        .spot-btn[aria-expanded="true"] .spot-arrow {{ transform: rotate(180deg); }}
        .spot-body {{ padding: 10px 12px 2px; }}
        .spot-photo {{ display: block; width: 100%; padding: 0; border: 0; background: none; cursor: zoom-in; }}
        .spot-photo img {{ display: block; width: 100%; height: auto; border-radius: 8px; }}
        .spot-body ul {{ margin: 10px 0; padding-left: 18px; }}
        .spot-body li {{ font-size: 0.86rem; line-height: 1.55; color: #444; margin-bottom: 4px; word-break: keep-all; overflow-wrap: anywhere; }}
        .note-sec > h4 {{
            margin: 0; padding: 7px 12px; font-size: 0.86rem; font-weight: 700;
            background: #ffe9a8; color: #7a5b00; letter-spacing: -0.2px;
        }}
        .note-sec > ul {{ margin: 0; padding: 9px 12px 10px 28px; }}
        .note-sec > ul > li {{ font-size: 0.84rem; line-height: 1.5; color: #5c4a1a; margin-bottom: 4px; overflow-wrap: anywhere; }}
        .note-sec > ul > li:last-child {{ margin-bottom: 0; }}
        .note-sec > ul > li.is-caveat {{ list-style: none; margin-left: -16px; color: #7a6a3e; font-size: 0.78rem; }}
        .note-sec .note-time {{ font-weight: 700; color: #d1477a; }}
        .note-sec.is-sat {{ border-color: #b9d8ff; background: #f7fbff; }}
        .note-sec.is-sat > h4 {{ background: #d6e9ff; color: #14508f; }}
        .note-sec.is-sat > ul > li {{ color: #2b4a6b; }}
        .note-sec.is-sun {{ border-color: #ffc2d8; background: #fff8fb; }}
        .note-sec.is-sun > h4 {{ background: #ffd6e6; color: #a12057; }}
        .note-sec.is-sun > ul > li {{ color: #6b2b46; }}
        .note-sec.is-shop {{ border-color: #cfe8d5; background: #f7fcf8; }}
        .note-sec.is-shop > h4 {{ background: #d9f0e0; color: #1d6b3a; }}
        .note-sec.is-shop > ul > li {{ color: #2c5c3d; }}

        .link-block {{ flex: 0 0 auto; margin-bottom: 14px; display: flex; flex-direction: column; gap: 8px; }}
        .goods-block {{ flex: 0 0 auto; margin-bottom: 14px; }}
        .btn-super-main {{
            display: block; width: 100%; box-sizing: border-box; text-align: center;
            background: linear-gradient(135deg, #ff4081, #ff80ab); color: white;
            font-size: 1.1rem; font-weight: bold; padding: 15px;
            border-radius: 12px; margin-top: 0; border: none; cursor: pointer; font-family: inherit;
            text-decoration: none; box-shadow: 0 4px 10px rgba(233, 30, 99, 0.2);
            transition: 0.2s;
            flex: 0 0 auto;
        }}
        .btn-super-main.btn-mini {{
            font-size: 0.85rem; font-weight: 600; padding: 9px 12px; border-radius: 9px;
            text-align: left; box-shadow: none;
            background: #fff; color: #d81b60; border: 1.5px solid #ffc1d9;
        }}
        .btn-super-main.btn-mini:hover {{ background: #fff2f7; }}
        .ref-block {{ flex: 0 0 auto; margin-top: 16px; padding-top: 12px; border-top: 1px solid #eee; font-size: 0.78rem; }}
        .ref-title {{ font-weight: 700; color: #999; margin-bottom: 6px; }}
        .ref-row {{ display: flex; flex-wrap: wrap; gap: 4px 10px; margin-bottom: 6px; line-height: 1.5; }}
        .ref-head {{ color: #aaa; min-width: 58px; }}
        .ref-link {{ color: #777; text-decoration: underline; text-underline-offset: 2px; word-break: keep-all; }}
        .ref-link:hover {{ color: #d81b60; }}
        .img-chip-row {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }}
        .img-chip-head {{ font-size: 0.75rem; font-weight: 700; color: #8a5a6e; margin-right: 2px; }}
        .img-chip {{
            font-size: 0.75rem; font-weight: 600; padding: 4px 9px; border-radius: 999px;
            text-decoration: none; color: #8a5a6e; background: #fff;
            border: 1px solid #f0cfdd; line-height: 1.5;
        }}
        .img-chip:hover {{ background: #fff2f7; color: #d81b60; }}
        .btn-super-main:hover {{ transform: translateY(-2px); box-shadow: 0 6px 15px rgba(233, 30, 99, 0.3); }}
        .btn-ticket {{ background: linear-gradient(135deg, #00cd3c, #21d35d); box-shadow: 0 4px 10px rgba(0, 205, 60, 0.25); }}
        .btn-ticket:hover {{ box-shadow: 0 6px 15px rgba(0, 205, 60, 0.35); }}

        @media (max-width: 900px) {{
            body {{ display: block; height: auto; overflow-x: hidden; overflow-y: auto; }}
            .left-panel, .right-panel {{ width: 100%; height: auto; }}
            /* nav.js 우측 고정 메뉴 버튼(약 30px)과 카드가 겹치지 않게 오른쪽 여백 확보 */
            .left-panel {{ height: auto; padding: 18px 44px 18px 16px; border-right: none; border-bottom: 5px solid #eee; }}
            h1.page-title {{ font-size: 1.4rem; margin-bottom: 14px; }}
            .card-list-container {{ flex: none; max-height: 60vh; overscroll-behavior: contain; }}
            #card-list {{ grid-template-columns: 1fr; gap: 12px; }}
            .footer-credits {{ padding-top: 14px; }}
            .top-calendar {{ height: auto !important; min-height: 0; overflow: visible !important; padding: 14px 12px; }}
            .top-calendar .fc-scroller, .top-calendar .fc-view-harness {{ height: auto !important; overflow: visible !important; }}
            .fc .fc-toolbar-title {{ font-size: 1.1rem; }}
            .fc .fc-button {{ min-height: 40px; min-width: 40px; }}
            .bottom-container {{ display: flex; flex-direction: column; height: auto; }}
            .info-area {{ width: 100%; min-width: 0; height: auto; padding: 18px 16px 18px 16px; border-right: none; border-bottom: 1px solid #ddd; overflow: visible; }}
            .map-area {{ flex: none; height: 400px; margin-bottom: 72px; }}
            .img-chip {{ padding: 8px 12px; }}
        }}
        {extra_css}
    </style>
</head>
<body>

<div class="left-panel">
    <h1 class="page-title" id="page-title">BanG Dream!<br>한국 오프라인 이벤트 목록</h1>
    <div class="tab-bar" role="tablist">
        <button class="tab-btn active" data-tab="korea" role="tab" aria-selected="true" onclick="switchTab('korea')">🇰🇷 국내</button>
        <button class="tab-btn" data-tab="overseas" role="tab" aria-selected="false" onclick="switchTab('overseas')">🌏 해외</button>
    </div>
    <div class="card-list-container" id="card-list-container">
        <div id="card-list"></div>
    </div>
    <div class="footer-credits">
        데이터 업데이트: {current_time_str}<br>
        (접속일 기준 지난 행사는 숨김 처리됨)<br>
        made by Bangbung Kim
    </div>
</div>

<div class="right-panel">
    <div class="top-calendar">
        <div id='calendar'></div>
    </div>
    <div class="bottom-container">
        <div class="info-area" id="info-panel" aria-live="polite">
            <div class="empty-msg">
                왼쪽 목록이나 달력에서 이벤트를 고르면<br>여기에 상세 정보가 나옵니다.
            </div>
        </div>
        <div class="map-area">
            <div id="map"></div>
        </div>
    </div>
</div>

<script>
    const DATASETS = {{ korea: {json_korea}, overseas: {json_overseas} }};
    const TAB_META = {{
        korea:    {{ title: 'BanG Dream!<br>한국 오프라인 이벤트 목록',   center: [37.5665, 126.9780], zoom: 11 }},
        overseas: {{ title: 'BanG Dream!<br>해외 오프라인 이벤트 목록',   center: [35.6812, 139.7671], zoom: 4 }}
    }};
    const EMPTY_INFO = '<div class="empty-msg">왼쪽 목록이나 달력에서 이벤트를 고르면<br>여기에 상세 정보가 나옵니다.</div>';
    const CAL_BG = '#e4e4e4', CAL_TEXT = '#444', CAL_SEL = '#ff4081';

    let currentTab = 'korea';
    let rawEvents = DATASETS[currentTab];
    let events = [];
    let map = null;
    let calendar = null;
    let markers = [];
    let currentEvt = null;

    const mq = window.matchMedia('(max-width: 900px)');
    const isMobile = () => mq.matches;

    // innerHTML 에 넣는 모든 데이터는 이걸 거친다
    function esc(v) {{
        return String(v == null ? '' : v)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }}
    // href 는 http(s) 만 허용
    function safeUrl(u) {{
        const s = String(u || '').trim();
        return /^https?:\/\//i.test(s) ? esc(s) : '#';
    }}
    const EXT = 'target="_blank" rel="noopener noreferrer"';

    function calToolbar() {{
        return isMobile()
            ? {{ left: 'prev', center: 'title', right: 'next' }}
            : {{ left: 'prev,next today', center: 'title', right: '' }};
    }}

    document.addEventListener('DOMContentLoaded', function() {{
        filterEventsByCurrentDate();
        // 카드 목록을 먼저 그린다 (지도/캘린더 CDN 이 실패해도 목록은 보이게)
        renderCards();

        const meta = TAB_META[currentTab];
        try {{
            map = L.map('map').setView(meta.center, meta.zoom);
            L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
                attribution: '© OpenStreetMap'
            }}).addTo(map);
        }} catch (e) {{ console.warn('지도 초기화 실패', e); map = null; }}

        try {{
            const calendarEl = document.getElementById('calendar');
            calendar = new FullCalendar.Calendar(calendarEl, {{
                initialView: 'dayGridMonth',
                height: isMobile() ? 'auto' : '100%',
                headerToolbar: calToolbar(),
                buttonText: {{ today: '오늘' }},
                fixedWeekCount: false,
                stickyHeaderDates: false,
                dayMaxEvents: true,
                eventBackgroundColor: CAL_BG,
                eventBorderColor: CAL_BG,
                eventTextColor: CAL_TEXT,
                events: getAllCalendarEvents(),
                eventClick: function(info) {{
                    selectEvent(parseInt(info.event.id), 'calendar');
                }}
            }});
            calendar.render();
        }} catch (e) {{ console.warn('캘린더 초기화 실패', e); calendar = null; }}

        const onMq = () => {{
            if (calendar) {{
                calendar.setOption('height', isMobile() ? 'auto' : '100%');
                calendar.setOption('headerToolbar', calToolbar());
            }}
            if (map) setTimeout(() => map.invalidateSize(), 100);
        }};
        if (mq.addEventListener) mq.addEventListener('change', onMq); else mq.addListener(onMq);
        const fixMap = () => {{ if (map) setTimeout(() => map.invalidateSize(), 200); }};
        window.addEventListener('resize', fixMap);
        window.addEventListener('orientationchange', fixMap);
        window.addEventListener('load', fixMap);
        fixMap();

        // 상세 패널의 지도 버튼: 인덱스로 좌표를 찾는다 (onclick 문자열 삽입 금지)
        document.getElementById('info-panel').addEventListener('click', function(e) {{
            const a = e.target.closest('[data-tidx]');
            if (!a || !currentEvt) return;
            const t = currentEvt.map_targets[+a.dataset.tidx];
            if (t && t.lat && t.lng) zoomToLocation(t.lat, t.lng);
        }});
    }});

    function switchTab(tab) {{
        if (tab === currentTab) return;
        currentTab = tab;
        rawEvents = DATASETS[tab];
        currentEvt = null;

        // 탭 버튼 / 제목 갱신
        document.querySelectorAll('.tab-btn').forEach(b => {{
            const on = b.dataset.tab === tab;
            b.classList.toggle('active', on);
            b.setAttribute('aria-selected', on ? 'true' : 'false');
        }});
        document.getElementById('page-title').innerHTML = TAB_META[tab].title;

        // 데이터 다시 필터링
        filterEventsByCurrentDate();
        renderCards();

        document.getElementById('info-panel').innerHTML = EMPTY_INFO;

        // 마커 초기화 + 지도 기본 위치로
        if (map) {{
            markers.forEach(m => map.removeLayer(m));
            markers = [];
            resetMapView();
            setTimeout(() => map.invalidateSize(), 200);
        }}

        // 캘린더 이벤트 교체
        if (calendar) {{
            calendar.getEvents().forEach(e => e.remove());
            getAllCalendarEvents().forEach(e => calendar.addEvent(e));
        }}
    }}

    function resetMapView() {{
        if (!map) return;
        const meta = TAB_META[currentTab];
        map.setView(meta.center, meta.zoom);
    }}

    function parseDay(s) {{
        const d = new Date(String(s || '') + 'T00:00:00');
        return isNaN(d) ? null : d;
    }}

    function filterEventsByCurrentDate() {{
        const now = new Date();
        now.setHours(0, 0, 0, 0);

        events = rawEvents.filter(evt => {{
            const endDate = parseDay(evt.end) || new Date(evt.end);
            return endDate >= now;
        }});

        console.log(`총 ${{rawEvents.length}}개 중 ${{events.length}}개의 유효 이벤트 로드됨.`);
    }}

    function getAllCalendarEvents() {{
        return events.map(e => ({{
            id: e.id,
            title: e.title,
            start: e.start,
            end: e.cal_end
        }}));
    }}

    // D-n / 진행중 배지
    function dayBadge(evt) {{
        const today = new Date(); today.setHours(0, 0, 0, 0);
        const s = parseDay(evt.start), e = parseDay(evt.end) || s;
        if (!s) return '';
        if (s <= today && today <= e) return '<span class="card-badge live">진행중</span>';
        const n = Math.round((s - today) / 86400000);
        if (n > 0) return `<span class="card-badge${{n <= 7 ? ' soon' : ''}}">D-${{n}}</span>`;
        return '';
    }}

    function renderCards() {{
        const container = document.getElementById('card-list');
        container.innerHTML = '';

        if (events.length === 0) {{
            container.innerHTML = '<div style="grid-column:1/-1; text-align:center; padding:24px 12px; color:#666; line-height:1.6;">현재 예정된 이벤트가 없습니다.<br>새 행사가 등록되면 이곳에 표시됩니다.</div>';
            return;
        }}

        events.forEach(evt => {{
            const card = document.createElement('div');
            card.className = 'event-card';
            card.dataset.id = evt.id;
            card.tabIndex = 0;
            card.setAttribute('role', 'button');
            card.setAttribute('aria-label', `${{evt.title}} 상세 보기`);
            card.onclick = () => selectEvent(evt.id, 'card');
            card.onkeydown = (e) => {{
                if (e.key === 'Enter' || e.key === ' ') {{ e.preventDefault(); selectEvent(evt.id, 'card'); }}
            }};
            card.innerHTML = `
                ${{dayBadge(evt)}}
                <div class="card-title">${{esc(evt.title)}}</div>
                <div class="card-date">🗓️ ${{esc(evt.start)}} ~ ${{esc(evt.end)}}</div>
                <div class="card-loc">📍 ${{esc(evt.location_text)}}</div>
            `;
            container.appendChild(card);
        }});
    }}

    // 비고가 "【머리말】 …" 형태면 머리말 단위 카드 + 항목 리스트로 쪼갠다.
    // (양일 개최 행사의 토/일 구분용. 해당 포맷이 아니면 기존 한 덩어리 표시 유지)
    function formatNote(note) {{
        const chunks = note.split('◆◆').map(s => s.trim()).filter(s => s && !s.startsWith('【@'));
        if (!chunks.length) return '';
        const secs = [];
        chunks.forEach(chunk => {{
            const m = chunk.match(/^【(.+?)】\s*([\s\S]*)$/);
            if (!m) return;
            secs.push({{ head: m[1].trim(), body: m[2].trim() }});
        }});
        if (!secs.length) return `<div class="note-text">📢 ${{esc(note)}}</div>`;

        return secs.map(sec => {{
            let cls = '';
            if (/\(토\)|토요일/.test(sec.head)) cls = ' is-sat';
            else if (/\(일\)|일요일/.test(sec.head)) cls = ' is-sun';
            else if (sec.head.includes('판매')) cls = ' is-shop';

            const items = sec.body
                .split(/\s\/\s/)
                .map(s => s.trim().replace(/^[·\s]+|[·\s]+$/g, ''))
                .filter(Boolean)
                .map(s => {{
                    const caveat = s.startsWith('※') ? 'is-caveat' : '';
                    // 맨 앞의 시각 표기(12:30~, 10:00, ★15:00~ 등)를 강조
                    const html = esc(s).replace(
                        /^(★?\s*\d{{1,2}}:\d{{2}}\s*~?)/,
                        '<span class="note-time">$1</span>'
                    );
                    return `<li class="${{caveat}}">${{html}}</li>`;
                }})
                .join('');
            // 【머리말|https://...】 이면 머리말을 링크로 (코믹월드 부스별 방갤 글 등)
            const hm = sec.head.match(/^(.+?)\|(https?:\/\/\S+)$/);
            const head = hm
                ? `<a href="${{esc(hm[2])}}" target="_blank" rel="noopener" style="color:inherit;">${{esc(hm[1].trim())}} ↗</a>`
                : esc(sec.head);
            return `<div class="note-sec${{cls}}"><h4>${{head}}</h4><ul>${{items}}</ul></div>`;
        }}).join('');
    }}

    // 장소 안내 버튼: 펼치면 다른 장소는 접고 지도를 그 장소로 이동
    document.addEventListener('click', e => {{
        const b = e.target.closest('.spot-btn');
        if (!b) return;
        const open = b.getAttribute('aria-expanded') !== 'true';
        document.querySelectorAll('.spot-btn').forEach(x => {{
            const on = x === b && open;
            x.setAttribute('aria-expanded', on);
            document.getElementById(x.getAttribute('aria-controls')).hidden = !on;
        }});
        const t = currentEvt && currentEvt.map_targets[+b.dataset.spot];
        if (open) b.parentElement.scrollIntoView({{ block: 'start' }});  // 위 장소가 접히며 밀리는 것 방지
        if (open && t && t.lat && t.lng) zoomToLocation(t.lat, t.lng);
    }});

    // 카드 목록 안에서 해당 카드가 보이도록
    function revealCard(card) {{
        if (!card) return;
        if (!isMobile()) {{ card.scrollIntoView({{ block: 'nearest' }}); return; }}
        // 모바일: 페이지 전체가 튀지 않도록 목록 컨테이너만 스크롤
        const box = document.getElementById('card-list-container');
        const top = card.offsetTop - box.offsetTop;
        if (top < box.scrollTop) box.scrollTop = top;
        else if (top + card.offsetHeight > box.scrollTop + box.clientHeight)
            box.scrollTop = top + card.offsetHeight - box.clientHeight;
    }}

    function selectEvent(id, from) {{
        const evt = events.find(e => e.id === id);
        if (!evt) return;
        currentEvt = evt;

        document.querySelectorAll('.event-card').forEach(c => c.classList.remove('active'));
        const card = document.querySelector(`.event-card[data-id="${{id}}"]`);
        if (card) {{
            card.classList.add('active');
            if (from !== 'card') revealCard(card);
        }}

        if (calendar) {{
            calendar.getEvents().forEach(calEvt => {{
                const sel = parseInt(calEvt.id) === id;
                calEvt.setProp('backgroundColor', sel ? CAL_SEL : CAL_BG);
                calEvt.setProp('borderColor', sel ? CAL_SEL : CAL_BG);
                calEvt.setProp('textColor', sel ? '#fff' : CAL_TEXT);
            }});
            if (from !== 'calendar') calendar.gotoDate(evt.start);
        }}

        if (map) {{
            markers.forEach(m => map.removeLayer(m));
            markers = [];
            let bounds = L.latLngBounds();
            let hasCoords = false;

            evt.map_targets.forEach(target => {{
                if (target.lat && target.lng) {{
                    const marker = L.marker([target.lat, target.lng]).addTo(map);
                    marker.bindPopup(`<b>${{esc(target.name)}}</b>`);
                    marker.on('click', () => revealCard(document.querySelector(`.event-card[data-id="${{id}}"]`)));
                    markers.push(marker);
                    bounds.extend([target.lat, target.lng]);
                    hasCoords = true;
                }}
            }});

            setTimeout(() => {{
                map.invalidateSize();
                if (hasCoords) {{
                    map.fitBounds(bounds, {{ padding: [50, 50], maxZoom: 14 }});
                }} else {{
                    resetMapView();
                }}
            }}, 200);
        }}

        const panel = document.getElementById('info-panel');

        // 지도 버튼 (맨 아래)
        let btnsHtml = '', spotHtml = '';
        const spots = {{}};
        (evt.note || '').split('◆◆').forEach(c => {{
            const m = c.trim().match(/^【@(\d+)\|([^|】]+)\|([^】]+)】\s*([\s\S]*)$/);
            if (m) spots[m[1]] = {{ title: m[2], img: m[3], items: m[4].split(/\s\/\s/).map(x => x.trim()).filter(Boolean) }};
        }});
        evt.map_targets.forEach((target, ti) => {{
            const outer = btnsHtml;
            btnsHtml = '';
            if (target.lat && target.lng) {{
                btnsHtml += `<button type="button" class="btn btn-zoom" data-tidx="${{ti}}"><span>📍 ${{esc(target.name)}} 지도에서 보기</span></button>`;
            }}
            if (target.n_link) {{
                btnsHtml += `<a href="${{safeUrl(target.n_link)}}" ${{EXT}} class="btn btn-naver"><span>N 네이버지도 (${{esc(target.name)}})</span> <span aria-hidden="true">➚</span></a>`;
            }}
            if (target.k_link) {{
                btnsHtml += `<a href="${{safeUrl(target.k_link)}}" ${{EXT}} class="btn btn-kakao"><span>K 카카오맵 (${{esc(target.name)}})</span> <span aria-hidden="true">➚</span></a>`;
            }}
            const sp = spots[ti];
            if (sp) {{
                spotHtml += `<div class="spot"><button type="button" class="spot-btn" data-spot="${{ti}}" aria-expanded="false" aria-controls="spot-${{ti}}"><span>📍 ${{esc(sp.title)}}</span><span class="spot-arrow" aria-hidden="true">▼</span></button>`
                    + `<div class="spot-body" id="spot-${{ti}}" hidden><button type="button" class="spot-photo" data-lb="${{esc(sp.img)}}" aria-label="${{esc(sp.title)}} 사진 크게 보기"><img src="${{esc(sp.img)}}" alt="${{esc(sp.title)}}" loading="lazy"></button>`
                    + `<ul>${{sp.items.map(x => `<li>${{esc(x)}}</li>`).join('')}}</ul><div class="btn-group">${{btnsHtml}}</div></div></div>`;
                btnsHtml = outer;
            }} else {{
                btnsHtml = outer + btnsHtml;
            }}
        }});
        if (btnsHtml) btnsHtml = `<div class="btn-group">${{btnsHtml}}</div>`;

        let noteHtml = evt.note ? formatNote(evt.note) : '';
        let goodsBtnHtml = evt.has_goods
            ? `<button type="button" onclick="openGoodsModal()" class="btn-super-main" style="background:linear-gradient(135deg,#7b4fff,#a17bff);">🛒 굿즈 · 메뉴 계산기 열기</button>`
            : '';
        if (evt.has_cgf) {{
            goodsBtnHtml = `<button type="button" onclick="openCgModal()" class="btn-super-main" style="background:linear-gradient(135deg,#38b6ff,#b39bff 55%,#ff7fc4);">🛸 무겐다이 뮤타입 물판 · 사인회 추첨 계산기</button>`;
        }}
        if (evt.has_agf) {{
            goodsBtnHtml = `<button type="button" onclick="openAgfModal()" class="btn-super-main" style="background:#6d4aff;">🧾 물판 · 사인회 추첨 계산기</button>`;
        }}
        if (evt.has_mgc) {{
            goodsBtnHtml = `<button type="button" onclick="openMgcModal()" class="btn-super-main" style="background:linear-gradient(135deg,#2f7fc1,#5aa9e0);">☕ 메뉴판 · 굿즈 · 특전 계산기</button>`;
        }}
        if (evt.has_gon) {{
            goodsBtnHtml = evt.has_gon === 'am'
                ? `<button type="button" onclick="openGonModal('am')" class="btn-super-main" style="background:linear-gradient(110deg,#4a0f22,#8c1d3a 50%,#c08a4a);">🍪 그라떼 메뉴판 · 도안 고르기</button>`
                : `<button type="button" onclick="openGonModal('on')" class="btn-super-main" style="background:linear-gradient(110deg,#5b63c9,#8f86d4 50%,#d6a6cf);">🍪 그라떼 메뉴판 · 도안 고르기</button>`;
        }}
        if (evt.has_cw) {{
            goodsBtnHtml = `<button type="button" onclick="openCwModal()" class="btn-super-main" style="background:linear-gradient(135deg,#6a5cff,#c07bff 55%,#ff8ad1);">🎪 부스 굿즈 · 현장 이벤트 가이드 (ZA02)</button>`;
        }}
        if (evt.has_cwmap) {{
            goodsBtnHtml = `<button type="button" onclick="openCwmapModal()" class="btn-super-main" style="background:linear-gradient(135deg,#1d6fa4,#4aa3df);">🗺️ 뱅드림 부스 위치 배치도</button>`;
        }}
        if (goodsBtnHtml) goodsBtnHtml = `<div class="goods-block">${{goodsBtnHtml}}</div>`;

        // 링크 분류: 공식 페이지(위) / 출처·참고(맨 아래 — X 트윗·방갤 글·공지 이미지)
        const linkKind = m => {{
            const u = m.url || '', l = m.label || '';
            if (/이미지/.test(l) || /pbs\.twimg\.com|\.(jpe?g|png|webp)(\?|$)/i.test(u)) return 'img';
            if (/gall\.dcinside\.com/.test(u) || /방갤|갤러리/.test(l)) return 'gall';
            if (/(^|\/\/)(x|twitter)\.com|fxtwitter|nitter/.test(u)) return 'x';
            return 'main';
        }};
        const links = evt.main_links || [];
        const mainLinks = links.filter(m => linkKind(m) === 'main');
        const refLinks = links.filter(m => linkKind(m) !== 'main');
        let ticketHtml = (evt.ticket_links || []).map(m => {{
            const label = m.label ? `🎟️ ${{esc(m.label)}} 예매` : '🎟️ 예매하러 가기';
            return `<a href="${{safeUrl(m.url)}}" ${{EXT}} class="btn btn-super-main btn-ticket">${{label}}</a>`;
        }}).join('');
        // 공식 페이지가 1개뿐이면 큰 버튼, 여러 개면 작은 줄 버튼
        let mainLinkHtml = mainLinks.length === 1 && !ticketHtml
            ? `<a href="${{safeUrl(mainLinks[0].url)}}" ${{EXT}} class="btn btn-super-main">👉 ${{esc(mainLinks[0].label || '공식 안내 보기')}}</a>`
            : mainLinks.map(m => `<a href="${{safeUrl(m.url)}}" ${{EXT}} class="btn btn-super-main btn-mini">${{esc(m.label || '공식 안내 보기')}} <span aria-hidden="true">➚</span></a>`).join('');
        const linkBlock = (ticketHtml || mainLinkHtml) ? `<div class="link-block">${{ticketHtml}}${{mainLinkHtml}}</div>` : '';
        const refGroup = (k, head) => {{
            const arr = refLinks.filter(m => linkKind(m) === k);
            if (!arr.length) return '';
            return `<div class="ref-row"><span class="ref-head">${{head}}</span>` + arr.map((m, i) =>
                `<a href="${{safeUrl(m.url)}}" ${{EXT}} class="ref-link">${{esc(m.label || (head + ' ' + (i + 1)))}}</a>`).join('') + `</div>`;
        }};
        const refBlock = refLinks.length
            ? `<div class="ref-block"><div class="ref-title">출처 · 참고</div>${{refGroup('x', '공식 X')}}${{refGroup('img', '공지 이미지')}}${{refGroup('gall', '방갤')}}</div>`
            : '';

        const dateTxt = evt.start === evt.end ? evt.start : `${{evt.start}} ~ ${{evt.end}}`;
        panel.innerHTML = `
            <div class="panel-header">${{esc(evt.title)}}</div>
            <div class="panel-meta">🗓️ ${{esc(dateTxt)}}<br>📍 ${{esc(evt.location_text)}}</div>
            ${{goodsBtnHtml}}
            ${{linkBlock}}
            ${{spotHtml}}
            ${{noteHtml}}
            ${{btnsHtml}}
            ${{refBlock}}
        `;
        panel.scrollTop = 0;

        if (from === 'card' && isMobile()) {{
            panel.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
        }}
    }}

    function zoomToLocation(lat, lng) {{
        if (!map) return;
        map.flyTo([lat, lng], 17, {{ animate: true, duration: 1.5 }});
    }}
    {goods_js}
</script>
{modal_html}
<script src="nav.js"></script>
</body>
</html>
"""

    with open(output_filename, 'w', encoding='utf-8') as f:
        f.write(html)
    print(f"'{output_filename}' build complete. (data updated: {current_time_str})")

if __name__ == "__main__":
    # 해외(베타)는 별도 폴더의 스크래퍼가 생성한 CSV를 읽는다. 없으면 자동으로 빈 탭.
    generate_final_page('events.csv', '해외오프이벤/events_overseas.csv', 'index.html')