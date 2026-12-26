#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""crystal_ore.py — บอทแร่คริสตัล (Crystal Mine) กลางทะเลทราย

ใช้ระบบเดิน/ตี/เก็บของกลางใน rock_loop.py และระบบจำจุดของ iron_ore.py ต่างกันที่:
1. หาแร่ด้วย "สีเทียบกับพื้นทรายรอบๆ" (คริสตัลฟ้ากว่าพื้นเสมอ ไม่ว่าเช้า เที่ยง เย็น กลางคืน) ไม่ต้องสลับสีตามเวลา
2. มองหามอนตัวใหญ่ (หินดำอมม่วง) แล้วไม่ไปแร่ที่อยู่ใกล้มอน หรือที่ต้องเดินผ่านมอน
3. โดนมอนตี: เดินหนีออกจากมอนก่อน หนีไม่พ้นค่อยสู้ เลือดต่ำกว่า 30% กดออกจากเกม

รัน:   python crystal_ore.py run --no-countdown --pos 11441,9323
หยุด:  python crystal_ore.py stop
"""
import math
import os
import sys
import time

import cv2
import numpy as np

import rock_loop as R
import iron_ore as I

ORE = "crystal"
HALF = 0.5                 # หาในภาพย่อครึ่ง (เร็วพอ และตัดจุดรบกวน)
C_DB, C_DB_MEAN = -20, -30 # แร่: ฟ้ากว่าพื้น (แกน b ของ Lab ต่ำกว่าพื้นรอบๆ) ต่อพิกเซล / เฉลี่ยทั้งก้อน
C_B, C_L = 117, 92         # แร่: สีฟ้า-ม่วงจริง และสว่าง (วัดครบวัน: แร่ L 105-190, มอน L 15-80)
M_DL, M_DB, M_B, M_L = -16, -9, 124, 100    # มอน: มืดกว่าพื้น + ออกม่วงน้ำเงิน (เงาเนินทรายยังเป็นสีน้ำตาล)
M_AREA = 120
SAFE_MS = 3400.0           # แร่ต้องห่างมอนอย่างน้อยเท่านี้ (หน่วย = ms ที่เดิน, 1000 = ~2.8 ช่องพิกัด) ยืนห่าง ~1450 ทั้งวันมอนไม่ตี
PATH_MS = 2800.0           # ทางเดินไปหาแร่ต้องห่างมอนอย่างน้อยเท่านี้
MON_K, MON_CAM = 1444.0, 4.0       # ขนาดมอนในภาพ -> ระยะ: ช่องพิกัด = 1444 / กว้าง(px) - 4 (มอนบนเนิน วัดจากพื้นได้ไกลเกินจริง 22 ช่อง ทั้งที่ห่างแค่ 4: 26 ธ.ค. 18:11)
MS_UNIT = 357.0            # 1 ช่องพิกัด = เดินกี่ ms
NEAR_BACK = 5.0            # กำลังขุดอยู่แล้วมอนใกล้กว่านี้ (ช่อง) = ถอยออกก่อนโดนตี
RUN_MS = 3800              # หนีครั้งละกี่ ms (ยาวและทางเดียว: 26 ธ.ค. 17:24 หนีสั้นๆ เปลี่ยนทิศทุกครั้ง วนอยู่ที่เดิม เลือด 87%->21%)
RUN_CLEAR = 4500.0         # หนีจนห่างมอนเท่านี้
RUN_TRIES = 6
RUN_MIN = 3                # หนีอย่างน้อยกี่ช่วง (~21 ช่องพิกัด)
NIGHT = (23 * 60 + 10, 6 * 60 + 5)       # มอนกลางคืนเกิด 00:00-06:00 (ผู้ใช้บอก) เผื่อเวลาตีแร่ที่ค้างและร่ายวาร์ป (1 นาทีจริง = 80 นาทีเกม)
HOT_SEC, HOT_R = 600.0, 12.0       # จุดที่โดนตี: ไม่กลับไปกี่วินาที / รัศมีกี่ช่อง

# โซนปุ่ม/ข้อมูลบนจอ (อ้างอิง 1210x720) วัดจากภาพจริงที่จุดนี้: โซนของแร่เหล็กกว้างเกิน บังมอนกับแร่มุมซ้ายบน
HUD = [(0, 0, 345, 85), (0, 85, 150, 150), (0, 205, 62, 382), (345, 0, 405, 52), (955, 0, 1210, 158), (930, 80, 965, 140),
       (940, 158, 1210, 222), (1040, 250, 1210, 292), (75, 465, 270, 625), (1000, 460, 1125, 620), (1135, 395, 1210, 465),
       (835, 400, 905, 470), (905, 310, 975, 375), (300, 535, 460, 580), (300, 582, 912, 720), (0, 690, 300, 720), (1100, 690, 1210, 720)]
HOME_PT, FIELD_PT = (11449, 9332), (11430, 9317)      # จุดที่หินวาร์ปพามา (บ้านทะเลทราย) / จุดเริ่มที่ผู้ใช้เลือกในทุ่ง ใช้เมื่อเริ่มรันจากที่บ้าน
HOME_FAR = 140             # บ้านที่หินวาร์ปพาไปต้องห่างจุดขุดไม่เกินนี้ (ช่องพิกัด) ไกลกว่านี้ = คนละที่ ไม่เดินกลับเอง
WALK_STEPS = 30            # เดินจากบ้านไปจุดขุดได้สูงสุดกี่ก้าว
_CACHE = {"key": None}


def split_scene(fr):
    """-> dict: d = สีต่างจากพื้นรอบๆ (Lab), lab, ok = พื้นที่ที่ไม่ใช่ปุ่ม/ตัวละคร (ภาพย่อครึ่ง)"""
    if _CACHE["key"] is fr.img:
        return _CACHE["v"]
    g = cv2.resize(fr.img, None, fx=HALF, fy=HALF, interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(g, cv2.COLOR_BGR2LAB)
    q = cv2.resize(lab, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    bg = cv2.merge([cv2.medianBlur(c, 41) for c in cv2.split(q)])
    bg = cv2.resize(bg, (g.shape[1], g.shape[0]), interpolation=cv2.INTER_LINEAR).astype(np.int16)
    lab = lab.astype(np.int16)
    ok = np.ones(g.shape[:2], bool)
    for b in HUD + [R.CHAR_EXCLUDE]:
        x1, y1, x2, y2 = [int(v * HALF) for v in fr.box(b)]
        ok[max(0, y1):max(0, y2), max(0, x1):max(0, x2)] = False
    b75 = float(np.percentile(lab[..., 2][ok], 75))              # สีทรายของทั้งภาพ (ใกล้ขอบฟ้าพื้นรอบๆ ปนท้องฟ้า เทียบเฉพาะที่ไม่ได้)
    v = {"b75": b75, "d": lab - bg, "lab": lab, "ok": ok, "bgb": bg[..., 2]}
    _CACHE.update(key=fr.img, v=v)
    return v


def _split_touching(m):
    """แร่ที่ติดกันในภาพ -> แยกเป็นก้อนด้วยยอดระยะจากขอบ"""
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, a = [int(v) for v in st[i]]
        if a < 40:
            continue
        one = (lab[y:y + h, x:x + w] == i).astype(np.uint8)
        if w > 1.5 * h and w > 24 or h > 2.0 * w and h > 36:
            dist = cv2.distanceTransform(cv2.copyMakeBorder(one, 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2, 3)[1:-1, 1:-1]
            core = (dist > 0.55 * dist.max()).astype(np.uint8)
            k, kl, ks, kc = cv2.connectedComponentsWithStats(core, connectivity=8)
            if k > 2:
                yy, xx = np.nonzero(one)
                near = np.argmin([(xx - kc[j][0]) ** 2 + (yy - kc[j][1]) ** 2 for j in range(1, k)], axis=0)
                for j in range(k - 1):
                    px, py = xx[near == j], yy[near == j]
                    if len(px) >= 40:
                        out.append((x + int(px.min()), y + int(py.min()), int(np.ptp(px)) + 1, int(np.ptp(py)) + 1, len(px), i))
                continue
        out.append((x, y, w, h, a, i))
    return out, lab


def _blue(s):
    b = s["lab"][..., 2]
    near = s["d"][..., 2] < C_DB
    far = (b < s["b75"] + C_DB) & (s["d"][..., 0] < -8)          # ใกล้ขอบฟ้า: ฟ้ากว่าทราย และมืดกว่าท้องฟ้า
    return (near | far) & (b < C_B) & (s["lab"][..., 0] >= C_L)


def crystal_mask(img, names=None, profiles=None, adapt=True):
    fr = img if isinstance(img, R.Frame) else R.Frame(img, None, False)
    s = split_scene(fr)
    m = _blue(s).astype(np.uint8) * 255
    return cv2.resize(m, (fr.w, fr.h), interpolation=cv2.INTER_NEAREST)


def _ground(fr, x, y):
    f = fr.A("char_feet")
    return R.to_ground((x - f[0]) / fr.sy, (y - f[1]) / fr.sy)


def _night_sky(lab):
    """ฟ้า/ทะเลตอนมืด: สีกรมท่าเดียวกับแถบบนกลางจอ และเรียบ (26 ธ.ค. 17:52 เห็นเป็นมอน แล้ววิ่งหนีไปหาโกเลมตัวจริง)"""
    f = lab.astype(np.float32)
    H, W = f.shape[:2]
    top = np.median(f[2:int(0.10 * H), int(0.36 * W):int(0.76 * W)].reshape(-1, 3), axis=0)
    if top[0] > 110 or top[2] > 122:                             # กลางวัน หรือแถบบนไม่ใช่ฟ้า
        return np.zeros((H, W), bool)
    flat = np.abs(f[..., 0] - cv2.GaussianBlur(f[..., 0], (0, 0), 3)) < 5
    sky = flat & (np.abs(f[..., 1] - top[1]) < 7) & (np.abs(f[..., 2] - top[2]) < 14) & (np.abs(f[..., 0] - top[0]) < 45)
    sky = cv2.morphologyEx(sky.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    return cv2.dilate(sky, np.ones((5, 5), np.uint8)) > 0


def find_monsters(fr):
    """-> [{'bbox','base','g'}] มอนตัวใหญ่ในภาพ (g = ตำแหน่งบนพื้น หน่วย ms เดิน)"""
    s = split_scene(fr)
    d, lab = s["d"], s["lab"]
    m = ((d[..., 0] < M_DL) & (lab[..., 2] < min(s["b75"] + M_DB, M_B + 0.3 * max(0.0, s["b75"] - 135))) & (lab[..., 0] < M_L) & ~_blue(s) & s["ok"]).astype(np.uint8)
    x1, y1, x2, y2 = [int(v * HALF) for v in fr.box((0, 325, 402, 412))]        # แถบชื่อเป้าฝั่งซ้าย
    m[y1:y2, max(0, x1):x2] = 0
    m[_night_sky(lab)] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
    out = []
    for x, y, w, h, a in cv2.connectedComponentsWithStats(m, connectivity=8)[2][1:]:
        if a < M_AREA or w > 3.0 * h or h > 2.6 * w or a < 0.35 * w * h or a > 0.88 * w * h or y + h > 0.80 * m.shape[0]:      # เต็มกรอบพอดี = หน้าต่างเก็บของ/ปุ่ม ไม่ใช่มอน
           
            continue
        if y <= 3 and (y + h) / HALF < 0.17 * fr.h and s["b75"] < 142:
            continue                                             # ท้องฟ้ากลางคืนสีเข้มริมบน (26 ธ.ค. 18:17 ถอยหนีท้องฟ้า)
        if x / HALF > 360 * fr.sx and (x + w) / HALF < 860 * fr.sx and y / HALF > 270 * fr.sy and w / HALF > 330 * fr.sx:
            continue                                             # หน้าต่างเก็บของ (Pick All) กลางจอ
        base = (int((x + w / 2.0) / HALF), int((y + h) / HALF))
        g, W = _ground(fr, *base), max(w, 0.95 * h) / HALF / fr.h * 720.0
        n, by_size = math.hypot(*g), max(0.5, MON_K / W - MON_CAM) * MS_UNIT
        if base[1] < 0.35 * fr.h:                                # ฐานอยู่แถวเส้นขอบฟ้า = ไม่มีทางชิดตัว
            by_size = max(by_size, 6.0 * MS_UNIT)
        if n > by_size:                                          # ตัวใหญ่ในภาพ = ใกล้จริง
            g = (g[0] * by_size / n, g[1] * by_size / n)
        out.append({"bbox": tuple(int(v / HALF) for v in (x, y, w, h)), "base": base, "g": g, "w": W, "units": min(n, by_size) / MS_UNIT})
    return out


def big_monster(fr):
    """มอนที่ยืนชิดกล้องจนเต็มจอ (ตัวใหญ่กว่าฉากหลัง หาแบบปกติไม่เจอ) -> ตำแหน่งพื้น | None ใช้เฉพาะตอนโดนตี (ผนังบ้านสีคล้ายกัน)"""
    s = split_scene(fr)
    lab, ok = s["lab"], s["ok"]
    b75 = float(np.percentile(lab[..., 2][ok], 75))
    m = ((lab[..., 2] < b75 - max(12.0, 0.5 * (b75 - 128.0))) & (lab[..., 0] < 150) & ~_blue(s)).astype(np.uint8)
    m[:int(0.10 * m.shape[0])] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, _, st, cen = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n < 2:
        return None
    i = 1 + int(np.argmax(st[1:, 4]))
    if st[i, 4] < 3500:
        return None
    x, y = cen[i][0] / HALF, min(0.74 * fr.h, (st[i, 1] + st[i, 3]) / HALF)
    g = _ground(fr, x, y)
    k = 900.0 / max(300.0, math.hypot(*g))
    return {"bbox": tuple(int(v / HALF) for v in st[i, :4]), "base": (int(x), int(y)), "g": (g[0] * k, g[1] * k)}


def huge_monster(fr):
    """มอนชิดตัวจนใหญ่คับจอ กลางวัน (26 ธ.ค. 18:57 โกเลมถูกหั่นเป็นชิ้นเล็กๆ เลยไม่รู้ตัว เลือดเหลือ 41%)"""
    c = R.POS_TRUST[0]
    if c and (math.hypot(c[0] - HOME_PT[0], c[1] - HOME_PT[1]) < 18 or (c[0] > 11436 and c[1] > 9311)):      # ผนัง/บันไดบ้านสีเดียวกัน
        return None
    s = split_scene(fr)
    lab = s["lab"]
    if s["b75"] < 142:
        return None
    m = ((lab[..., 2] < 137) & (lab[..., 0] < 125) & ~_blue(s) & s["ok"]).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    n, _, st, cen = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n < 2:
        return None
    i = 1 + int(np.argmax(st[1:, 4]))
    if st[i, 4] < 0.04 * m.size or st[i, 1] + st[i, 3] < 0.55 * m.shape[0]:
        return None
    x, y = cen[i][0] / HALF, min(0.74 * fr.h, (st[i, 1] + st[i, 3]) / HALF)
    g = _ground(fr, x, y)
    k = 1.5 * MS_UNIT / max(300.0, math.hypot(*g))
    return {"bbox": tuple(int(v / HALF) for v in st[i, :4]), "base": (int(x), int(y)), "g": (g[0] * k, g[1] * k), "w": st[i, 2] / HALF, "units": 1.5}


def _seg_dist(p, q):
    """ระยะจากมอน p ถึงเส้นทางเดินจากตัวเรา (0,0) ไป q"""
    n = q[0] ** 2 + q[1] ** 2
    t = 0.0 if n < 1 else max(0.0, min(1.0, (p[0] * q[0] + p[1] * q[1]) / n))
    return math.hypot(p[0] - t * q[0], p[1] - t * q[1])


def danger(g, mons, base=None):
    """แร่ที่ตำแหน่งพื้น g (ในภาพ base) อันตรายไหม -> เหตุผล | None"""
    for m in mons:
        if base is not None:                                     # เทียบในภาพด้วยขนาดตัวมอน (กว้าง ~3.8 ช่อง): ใช้ได้แม้อยู่บนเนิน
            x, _, w, _ = m["bbox"]
            if x - 1.3 * w < base[0] < x + 2.3 * w and -1.1 * w < base[1] - m["base"][1] < 1.3 * w:
                return "ใกล้มอน"
        if math.hypot(g[0] - m["g"][0], g[1] - m["g"][1]) < SAFE_MS:
            return "ใกล้มอน"
        if _seg_dist(m["g"], g) < min(PATH_MS, 0.85 * math.hypot(*m["g"])):      # ต้องเดินเข้าใกล้มอนกว่าตอนนี้ (เดินออกห่างได้)
            return "ทางผ่านมอน"
    return None


def _on_sand(s, x, y, w, h, thr):
    """ใต้/ข้างฐานต้องเป็นทราย (ตัดอ่างน้ำสีฟ้า กระจกตู้ พื้นบ้านหินม่วง)"""
    b = s["lab"][..., 2]
    H, W = b.shape
    for x1, y1, x2, y2 in ((x, y + h + 1, x + w, y + h + 9), (x - 14, y + h - 8, x - 3, y + h + 5), (x + w + 3, y + h - 8, x + w + 14, y + h + 5)):
        q = b[max(0, y1):min(H, y2), max(0, x1):min(W, x2)]
        if q.size >= 40 and float(np.median(q)) >= thr:
            return True
    return False


def find_crystals(fr, names=None, profiles=None, safe=True):
    """แทน rock_loop.find_rocks: -> (แร่เรียงใกล้->ไกล, มาสก์)"""
    s = split_scene(fr)
    m = (_blue(s) & s["ok"]).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    blobs, lab = _split_touching(m)
    mons = find_monsters(fr) if safe else []
    feet = fr.A("char_feet")
    b75 = float(np.percentile(s["lab"][..., 2][s["ok"]], 75))
    sand = b75 - max(10.0, 0.4 * (b75 - 128.0))
    R.GATE_LAST.clear()
    rocks = []
    for x, y, w, h, a, i in blobs:
        sub = lab[y:y + h, x:x + w] == i
        db = float(s["d"][y:y + h, x:x + w, 2][sub].mean()) if sub.any() else 0.0
        if db > C_DB_MEAN or w > 150 or h > 150 or w > 2.6 * h or h > 2.6 * w or a < 0.25 * w * h:
            R.GATE_LAST["ไม่ใช่คริสตัล"] = R.GATE_LAST.get("ไม่ใช่คริสตัล", 0) + 1
            continue
        X, Y, W, H = [int(v / HALF) for v in (x, y, w, h)]
        base = (X + W // 2, Y + H)
        if base[1] < 0.10 * fr.h or base[1] > 0.87 * fr.h:
            continue
        if W < 75 * fr.sx and H < 75 * fr.sy and 480 * fr.sx < base[0] < 705 * fr.sx and 385 * fr.sy < base[1] < 590 * fr.sy:
            R.GATE_LAST["ติดตัวละคร"] = R.GATE_LAST.get("ติดตัวละคร", 0) + 1      # ผม/ขวานเรืองแสง
            continue
        if not _on_sand(s, x, y, w, h, sand):
            R.GATE_LAST["ไม่ได้อยู่บนทราย"] = R.GATE_LAST.get("ไม่ได้อยู่บนทราย", 0) + 1
            continue
        why = danger(_ground(fr, *base), mons, base)
        if why:
            R.GATE_LAST[why] = R.GATE_LAST.get(why, 0) + 1
            continue
        dx, dy = base[0] - feet[0], base[1] - feet[1]
        gd = float(math.hypot(dx, dy * R.ROCK_DY_WEIGHT))
        rocks.append({"base": base, "bbox": (X, Y, W, H), "area": int(a / HALF ** 2),
                      "dist": float(math.hypot(dx, dy)), "gdist": gd, "gref": gd / max(0.01, fr.sy)})
    rocks.sort(key=R.rock_rank)
    return rocks, cv2.resize(m * 255, (fr.w, fr.h), interpolation=cv2.INTER_NEAREST)


def crystal_verdict(text, period=None, strict=None):
    """ชื่อบนแถบเป้า: Crystal Mine = 'ore' | อ่านออกแต่ไม่ใช่ = 'bad' | อ่านไม่ออก = 'unknown'"""
    best = "unknown"
    for seg in (text or "").lower().replace("_", " ").split("|"):
        ws = [w for w in "".join(ch if ch.isalpha() else " " for ch in seg).split() if len(w) >= 3]
        cry = any(R._like("crystal", w, 0.7) for w in ws)
        if cry and not any(R._like("locker", w, 0.75) for w in ws):
            return "ore"
        if sum(len(w) for w in ws) >= 5:
            best = "bad"
    return best


# ---------------------------------------------------------------- เสียบแทนของกลาง (มีผลเฉพาะตอนรันไฟล์นี้)
def pickaxe_state(fr):
    """ทรายไม่มีสีเขียว: เห็นแถบเขียวยาวพอ = ขวานยังดี (เช้า/เย็นพื้นแดงทำให้อ่านเป็นขวานพัง 26 ธ.ค. 18:08)"""
    st = R._pick_state0(fr)
    return "ok" if st == "broken" and R._PICK_DBG[0][0] >= 40 else st


def install():
    I.ORE = ORE
    for k, f in (("MEM_FILE", "spots.json"), ("STATS_FILE", "stats.json"), ("COMPARE_FILE", "runs.csv")):
        setattr(I, k, os.path.join(R.DEBUG_DIR, f"{ORE}_{f}"))
    I.OLD_FILES = {}
    I.EDGE_X = I.NEAR_TOWN_X = -1                   # ค่าพวกนี้เป็นเขตเมืองของทุ่งแร่เหล็ก ที่นี่ไม่มี
    R.AREA_FORBID, R.AREA_EXTRA = [], []
    R.LONG_TOWN = (-10 ** 6, 2.8)
    R.AREA_RADIUS, R.PULL_BACK = 90, 75        # หนีมอนได้ไกล ~40 ช่อง ไม่ต้องรีบเดินย้อนผ่านมอนกลับมา
    R.TRASH_STONE = True                            # แร่นี้ให้หินด้วย: เต็มแล้วลบหิน ขุดต่อ (ผู้ใช้สั่ง 26 ธ.ค. 17:13)
    R.HOME_DEPOSIT = True                           # เต็มด้วยแร่จริง: วาร์ปกลับบ้าน ฝากกล่อง แล้วเดินกลับไปขุด
    R.DEPOSIT_ORES = tuple(R.DEPOSIT_ORES) + ("ore_bluecrystal",)
    R.PET_ALWAYS = True                             # ผู้ใช้เรียกออกมาเองก่อนสั่งรัน 18:06 -> เรียกไว้ข้างตัวตลอดเหมือนบอทเหล็ก
    R.CHAR_EXCLUDE = (508, 262, 654, 575)           # ผม/มงกุฎสีฟ้าอยู่เหนือกรอบเดิม ถูกอ่านเป็นแร่แล้วเดินตรงไปชนมอน (26 ธ.ค. 17:18)
    if not hasattr(R, "_pick_state0"):
        R._pick_state0 = R.pickaxe_state
    R.pickaxe_state = pickaxe_state
    R.NEAR_TURN = 2800                             # สีคริสตัลรอบตัวเท่านี้ = ยืนชิดแร่ ลองตีก่อนหมุน (26 ธ.ค. 18:41 หมุนไปมา 2 นาที)
    R.ALIGN_MAX_TURNS = 5
    R.TRUST_FAST = True
    R.HP_FROM_LEFT = True                          # ลูกศรแดงซ้ายของแร่ทับปลายแถบเลือด อ่านเป็นเหลือ 80-95% ทั้งที่แร่แตกแล้ว
    R.RED_LO = ((0, 110, 130), (3, 255, 255))       # หลอดเลือดแร่จริง hue 172-176 / ทรายหลังแถบโปร่ง 13-17 บางจุดหลุดมาถึง 9 (แร่แตกแล้วยังอ่านได้ 80% ตีลมนาทีเต็ม แล้วไม่เก็บของ)
    R.find_rocks = find_crystals
    R.rock_mask = crystal_mask
    R.name_verdict = crystal_verdict
    R.name_by_template = lambda fr, bar, thr=0.5: ("", 0.0)      # ต้นแบบชื่อที่มีเป็นของแร่เหล็ก
    R.ore_color_ok = lambda names, st: True
    R.RockLoop = CrystalOre


SPOTS = [(11403, 9274), (11397, 9274), (11407, 9292), (11424, 9304), (11414, 9299)]      # จุดที่เห็นคริสตัลหลายก้อนตอนไม่มีมอนใกล้ (26 ธ.ค.)
SPOT_REST = 300.0
EAST_X = 11452                                   # เลยนี้ไปทางตะวันออก = ผาหิน/กองหินดำ ไม่มีคริสตัล
HOT_BACK = 180.0                                 # ถอยก่อนโดนตี: โกเลมเดินไปมา พักแค่ 3 นาที (26 ธ.ค. 21:38 พักทุกจุด 10 นาที จนไม่มีที่ไป)


class CrystalOre(I.IronOre):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.mem = I.Memory(I.MEM_FILE)
        self._hot = []
        self.home_pt = None
        p = self.search_pt
        if p and math.hypot(p[0] - HOME_PT[0], p[1] - HOME_PT[1]) < 10:      # เริ่มรันจากที่บ้าน: ออกไปทุ่งก่อน (กลางคืนรอที่บ้าน)
            self.search_pt, self._start_home = FIELD_PT, True
            self.home_pt, self._safe_place = HOME_PT, True
        elif p and math.hypot(p[0] - FIELD_PT[0], p[1] - FIELD_PT[1]) < 500:      # เริ่มกลางทุ่ง: จุดกลางต้องไม่ใช่ที่ยืนตอนเริ่ม (26 ธ.ค. 19:10 เริ่มในดงโกเลม เช้ามาเดินฝ่ากลับไปที่เดิม 3 นาที)
            self.search_pt = FIELD_PT
        R.ui(f"💎 บอทแร่คริสตัล: จำจุดแร่ไว้ {len(self.mem.spots)} จุด | เลี่ยงแร่ใกล้มอน โดนตีเดินหนีก่อน")

    def same_ore_color(self, fr, rock):
        return True

    def chop_until_empty(self):
        end = super().chop_until_empty()
        if end in ("lost", "timeout"):                           # แถบหายไปเฉยๆ: แร่น่าจะแตกแล้ว -> กดมือเก็บของดูก่อนทิ้ง
            R.ui("🖐 แถบแร่หาย → ลองเก็บของก่อน")
            return "gone"
        return end

    def _pet_try(self):
        return

    def _ok_area(self, c):
        t = _t()
        self._hot = [h for h in self._hot if h[2] > t]
        if any(math.hypot(c[0] - h[0], c[1] - h[1]) < HOT_R for h in self._hot):
            return False
        return super()._ok_area(c)

    # ------------------------------------------------------------ โดนมอนตี: เดินหนีก่อน
    def _watch_fight(self, fr):
        if getattr(self, "_fighting", False) or not R.sword_present(fr)[0]:
            return
        hp = R.player_hp(fr)
        prev, self._php = getattr(self, "_php", None), hp
        c = R.POS_TRUST[0]
        at_home = bool(c) and (math.hypot(c[0] - HOME_PT[0], c[1] - HOME_PT[1]) < 16 or c[1] > HOME_PT[1] + 2 or (c[0] > 11436 and c[1] > 9311))      # หลังบ้านไม่มีโกเลม มีแต่ผนังสีเข้ม / ผนัง/ของในบ้านสีเหมือนมอน: แถวบ้านถอยเฉพาะตอนโดนตีจริง
        if not at_home and not getattr(self, "_safe_place", False) and time.time() - getattr(self, "_near_t", 0.0) > 0.8:
            self._near_t = time.time()
            m = huge_monster(fr)
            if m:                                                # ใหญ่คับจอ = ชิดตัวแล้ว ไม่ต้องรอดูซ้ำ
                self._near_n = 1
            else:
                m = min(find_monsters(fr), key=lambda q: q["units"], default=None)
            self._near_n = getattr(self, "_near_n", 0) + 1 if m and m["units"] < NEAR_BACK and m["w"] > 150 else 0
            if self._near_n >= 2:                                # เห็นใกล้ 2 ครั้งติด
                self._near_n = 0
                self._run_away(fr, prev or hp or 1.0, hp or 1.0, f"มอนอยู่ใกล้ {m['units']:.0f} ช่อง → ถอยออกก่อน")
                return
        if hp is None or prev is None:
            return
        if hp >= R.PANIC_HP and prev - hp < R.FIGHT_DROP:
            return
        f2 = self.dev.grab()                                     # อ่านซ้ำยืนยัน
        h2 = R.player_hp(f2) if f2 is not None and R.sword_present(f2)[0] else None
        if h2 is None:
            return
        if h2 >= R.PANIC_HP and prev - h2 < R.FIGHT_DROP:
            self._php = h2
            return
        fo, wa = R.bar_fill(f2, "food_bar"), R.bar_fill(f2, "water_bar")
        if min(fo if fo is not None else 1.0, wa if wa is not None else 1.0) <= R.EAT_EMPTY_FILL:
            self._eat_at = 0
            self._eat_guarded(f2)
            return
        if h2 < R.PANIC_HP:
            self._panic(h2, f2)
            return
        self._run_away(f2, prev, h2)

    def _run_away(self, fr, prev, hp, why=None):
        """เดินหนีออกจากมอนที่ใกล้สุดจนพ้น -> พักจุดนี้ แล้วเริ่มรอบใหม่ / หนีไม่พ้นค่อยสู้"""
        R.ui("🏃 " + (why or f"โดนมอนตี เลือด {prev:.0%}→{hp:.0%} → เดินหนีก่อน"))
        R.save_event("back" if why else "hit", fr)
        self._fighting = True
        pos = R.POS_TRUST[0]
        quiet, last, head = 0, hp, None
        try:
            for k in range(2 if why else RUN_TRIES):                 # ถอยก่อนโดนตี: ไม่เกิน ~20 ช่อง ไม่งั้นหลุดไปหลังบ้าน
                near = self._threats(fr)
                if why and k >= 1:                               # ถอยก่อนโดนตี: พ้น 8 ช่องก็พอ ไม่ต้องวิ่งไกล
                    near = [m for m in near if math.hypot(*m["g"]) < 8 * MS_UNIT]
                if quiet >= 1 and k >= (1 if why else RUN_MIN) and not near:
                    break
                if head is None or self._ahead(head, near):      # เลือกทิศครั้งเดียว เปลี่ยนเฉพาะเมื่อมีมอนขวางทางหนี
                    head = self._escape_dir(near, head)
                before = fr.img
                self.dev.joystick(head[0], -head[1], RUN_MS)
                R.nap(0.05)
                fr = self.dev.grab()
                if fr is None:
                    break
                cur = R.player_hp(fr) if R.sword_present(fr)[0] else None
                stuck = R.frame_diff(before, fr.img) < R.STUCK_FRAME_DIFF
                R.log(f"[หนี] ครั้งที่ {k + 1} ทิศ {math.degrees(math.atan2(head[0], head[1])):+.0f}° มอนใกล้ {len(near)} เลือด {cur}{' ติดของ' if stuck else ''}")
                if cur is not None:
                    if cur < R.PANIC_HP:
                        self._panic(cur, fr)
                    quiet = quiet + 1 if cur >= last - 0.01 else 0
                    last = cur
                if stuck:                                        # ชนเนิน/ก้อนหิน: เลี้ยว 70° แล้ววิ่งต่อ
                    c, q = math.cos(1.22), math.sin(1.22)
                    head = (head[0] * c - head[1] * q, head[0] * q + head[1] * c)
            if quiet == 0:
                R.ui("👹 หนีไม่พ้น → เรียกสัตว์เลี้ยงแล้วสู้")
                self._fight_back()
            else:
                R.ui(f"🏃 พ้นแล้ว (เลือด {last:.0%}) → พักจุดนั้นไว้ก่อน")
        finally:
            self._fighting = False
        self._php = None
        if pos:
            self._hot.append((pos[0], pos[1], _t() + (HOT_BACK if why else HOT_SEC)))
        self.black = []
        if getattr(self, "_area_armed", False):
            raise R.AreaOut("หนีมอน")

    @staticmethod
    def _threats(fr):
        near = [m for m in find_monsters(fr) if math.hypot(*m["g"]) < RUN_CLEAR]
        big = huge_monster(fr) or big_monster(fr)
        return near + [big] if big else near

    @staticmethod
    def _escape_dir(near, old=None):
        """ทิศหนี (ขวา, หน้า) = ตรงข้ามมอนใกล้ตัวรวมกัน (ตัวใกล้มีน้ำหนักมาก) ไม่เห็นมอน = มันอยู่หลังกล้อง -> วิ่งไปข้างหน้า"""
        if not near:
            return old or (0.0, 1.0)
        vx = -sum(m["g"][0] / max(400.0, math.hypot(*m["g"])) ** 2 for m in near)
        vz = -sum(m["g"][1] / max(400.0, math.hypot(*m["g"])) ** 2 for m in near)
        n = math.hypot(vx, vz)
        return (float(vx / n), float(vz / n)) if n > 1e-9 else (old or (0.0, 1.0))

    @staticmethod
    def _ahead(head, near):
        for m in near:
            d = math.hypot(*m["g"])
            if d > 1.0 and (m["g"][0] * head[0] + m["g"][1] * head[1]) / d > 0.64:      # มอนอยู่ในกรวย ±50° ของทางหนี
                return True
        return False

    # ------------------------------------------------------------ กลางคืนมอนเกิด: วาร์ปกลับบ้าน เช้าค่อยเดินไปขุด
    def _is_night(self):
        m = self.clock.now_minutes()
        return m is not None and (m >= NIGHT[0] or m < NIGHT[1])

    def mine_one(self):
        if self._is_night():
            self._wait_night()
        elif getattr(self, "_start_home", False):
            self._walk_to_field()
        self._start_home = False
        return super().mine_one()

    def _read_pos_free(self):
        """อ่านพิกัดหลังวาร์ป (ไม่อิงตำแหน่งเดิม) ลองทั้งแบบ x 4 หลักและ 5 หลัก -> (x, y) | None"""
        keep = list(R.COORD_REFS)
        try:
            for ref in ((11442, 9325), (6339, 13453)):
                got = {}
                for _ in range(4):
                    R.COORD_REFS[:] = [ref, ref]
                    c = R.read_coords_fast(self.dev.grab())
                    if c:
                        got[c] = got.get(c, 0) + 1
                        if got[c] >= 2:
                            return c
                    R.nap(0.3)
        finally:
            R.COORD_REFS[:] = keep
        return None

    def _warp_home(self, why):
        """กดหินวาร์ปช่อง 7 กลับบ้าน (โดนตีตอนร่าย = วาร์ปไม่ติด หนีก่อนแล้วกดใหม่) -> True ถึงบ้าน | False ไม่สำเร็จ"""
        p0 = self._read_pos_free() or R.POS_TRUST[0]
        for k in range(3):
            n = len(self._hot)
            fr = self.frame(guard=False, fast=True)
            R.ui(f"🌀 {why} → กดหินวาร์ปกลับบ้าน" + (f" (ครั้งที่ {k + 1})" if k else ""))
            self.dev.tap(*fr.A("warp_slot"))
            t0 = time.time()
            while time.time() - t0 < 15.0 and len(self._hot) == n:      # frame() เช็กเลือดระหว่างร่าย
                self.frame(guard=False, fast=True)
                R.nap(0.5)
            if len(self._hot) != n:
                continue
            for _ in range(8):                                   # รอฉากโหลด
                if R.sword_present(self.dev.grab())[0]:
                    break
                R.nap(1.0)
            c = self._read_pos_free()
            R.log(f"[วาร์ป] {p0} -> {c}")
            known = getattr(self, "home_pt", None)
            if c and ((p0 and math.hypot(c[0] - p0[0], c[1] - p0[1]) > 8) or (known and math.hypot(c[0] - known[0], c[1] - known[1]) < 12)
                      or (k >= 1 and not known)):                # กดแล้วอยู่ที่เดิม 2 ครั้ง ไม่โดนตี = ยืนอยู่บ้านอยู่แล้ว
                self._set_home(c)
                self._safe_place = True                          # อยู่บ้าน: ผนัง/ตู้สีเข้มไม่ใช่มอน
                return True
        R.save_event("warp_fail", self.dev.grab())
        return False

    def _set_home(self, c):
        self.home_pt = c
        R.HOME_WARP_PT = R.HOME_EXIT_PT = c
        if self.search_pt:
            R.MINE_PT = self.search_pt
        R.set_coord_ref(c)
        self.nav.last = c
        self._pitch_t = 0.0

    def _walk_to_field(self):
        """จากบ้านเดินไปจุดขุด -> ไปไม่ได้ = หยุดแบบยืนเฝ้าที่บ้าน"""
        self._safe_place = False
        d = math.hypot(self.home_pt[0] - self.search_pt[0], self.home_pt[1] - self.search_pt[1]) if self.search_pt else 0
        if d > HOME_FAR:
            raise R.Stop(f"กลับบ้านแล้ว แต่บ้าน {self.home_pt} ห่างจุดขุด {d:.0f} ช่อง เดินกลับเองไม่ได้")
        if d > 8:
            R.ui(f"🚶 เดินจากบ้านไปจุดขุด ({d:.0f} ช่อง)")
            for k in range(4):
                if self.fast_walk(self.search_pt, 8, 14, first_ms=1200):
                    return
                R.ui(f"🏠 ออกจากบ้านไม่สำเร็จ (ครั้งที่ {k + 1}) → วาร์ปมาตั้งต้นใหม่")
                R.save_event("home_lost", self.frame(guard=False, fast=True))
                if k < 3 and self._warp_home("หลงในบ้าน"):
                    self._safe_place = False
            raise R.Stop("กลับบ้านแล้ว แต่เดินไปจุดขุดไม่ถึง")

    def _no_turn(self, pos):
        return math.hypot(pos[0] - HOME_PT[0], pos[1] - HOME_PT[1]) < 24

    def explore(self):
        """มองรอบตัวแล้วไม่เจอแร่: ไปจุดที่เคยเห็นคริสตัลเยอะและไม่มีมอนก่อน ไม่งั้นเดินสุ่มแบบเดิม"""
        pos, t = R.POS_TRUST[0], _t()
        if pos and pos[0] > EAST_X and pos[1] <= HOME_PT[1] and not getattr(self, "_start_home", False):
            return self._via_home("อยู่ฝั่งผาหิน")                # ผาขวางทางกลับ ปีนไปปีนมา 5 นาที (26 ธ.ค. 21:39)
        if pos and not getattr(self, "_start_home", False):
            seen = self._spot_t = getattr(self, "_spot_t", {})
            for q in SPOTS:                                       # ยืนอยู่ตรงนี้แล้วไม่เจอ = พักจุดนี้ รอแร่เกิดใหม่
                if math.hypot(q[0] - pos[0], q[1] - pos[1]) <= 7:
                    seen[q] = t
            free = [q for q in SPOTS if t - seen.get(q, 0) > SPOT_REST and not self._hot_near(q)]
            if free:
                q = min(free, key=lambda q: math.hypot(q[0] - pos[0], q[1] - pos[1]))
                seen[q] = t
                R.ui(f"💎 ไปจุดที่คริสตัลเยอะ {q[0]},{q[1]}")
                if self.fast_walk(q, 6, WALK_STEPS):
                    return
        super().explore()

    def _hot_near(self, q):
        return any(h[2] > _t() and math.hypot(q[0] - h[0], q[1] - h[1]) < HOT_R for h in self._hot)

    def _walk_abort(self):
        """มืดระหว่างเดินไกล: วาร์ปกลับบ้านทันที (26 ธ.ค. 21:47 เดินวนกลางทุ่งจนตี 2 โดนรุมล้ม)"""
        c = R.POS_TRUST[0]
        if not self._is_night() or getattr(self, "_safe_place", False) or (c and self._no_turn(c)):
            return False
        self._wait_night()
        return True

    def _wait_night(self):
        R.ui(f"🌙 {R.fmt_min(self.clock.now_minutes())} ใกล้เวลามอนกลางคืน → กลับบ้าน รอถึง {R.fmt_min(NIGHT[1])}")
        armed, self._area_armed = getattr(self, "_area_armed", False), False
        t0 = time.time()
        try:
            home = getattr(self, "_start_home", False) or self._warp_home("หลบมอนกลางคืน")
            if not home:
                R.ui("⚠️ วาร์ปกลับบ้านไม่สำเร็จ → ยืนรอตรงนี้ โดนตีจะหนี")
            while self._is_night() and time.time() - t0 < 600:
                self._last_prog_t = time.time()
                self.frame(guard=False)
                R.nap(1.5)
            R.ui(f"☀️ {R.fmt_min(self.clock.now_minutes())} เช้าแล้ว → ไปขุดต่อ (รอไป {(time.time() - t0) / 60:.1f} นาที)")
            if home:
                self._walk_to_field()
        finally:
            self._area_armed = armed
            self._last_prog_t = time.time()
        self.black = []

    def _fight_back(self):
        self._pet(True)
        t0 = quiet = time.time()
        last = None
        while time.time() - t0 < R.FIGHT_MAX_SEC and time.time() - quiet < R.FIGHT_QUIET_SEC:
            f = self.dev.grab()
            if f is None or not R.sword_present(f)[0]:
                break
            h = R.player_hp(f)
            if h is not None:
                if h < R.PANIC_HP:
                    self._panic(h, f)
                if last is not None and h < last - 0.01:
                    quiet = time.time()
                last = h
            self.dev.burst(*f.A("sword"), 4)
            R.nap(0.25)
        self._pet_until = time.time() + R.PET_KEEP_SEC
        R.ui(f"👹 จบการสู้ (เลือด {last if last is None else format(last, '.0%')})")

    def go_bag_box(self, *a, **kw):
        """กระเป๋าเต็ม -> ลบหินแล้วขุดต่อ / เต็มด้วยแร่จริง -> วาร์ปกลับบ้าน ฝากกล่อง แล้วเดินกลับไปขุด"""
        if R.TRASH_STONE and self.trash_when_full():
            return
        self._save_stats(end="bag_full")
        R.save_event("bagfull", self.frame(guard=False, fast=True))
        if not self._warp_home("กระเป๋าเต็มด้วยแร่"):
            raise R.Stop("กระเป๋าเต็ม วาร์ปกลับบ้านไม่สำเร็จ")
        field = self.search_pt
        far = bool(field) and math.hypot(self.home_pt[0] - field[0], self.home_pt[1] - field[1]) > HOME_FAR
        if far:                                                  # บ้านคนละที่กับทุ่งแร่: ฝากอย่างเดียว ไม่เดินออก
            self.search_pt = R.MINE_PT = self.home_pt
        self.dev.cam_start = R.HOME_CAM_START
        try:
            ok = self.deposit_home()
        finally:
            self.dev.cam_start = None
            self._safe_place = False
        if far:
            self.search_pt = field
            raise R.Stop(f"กลับบ้านแล้ว {'ฝากแร่แล้ว ' if ok else ''}แต่บ้าน {self.home_pt} ไกลจุดขุดเกินไป เดินกลับเองไม่ได้")
        if not ok:
            raise R.Stop("กลับบ้านแล้ว แต่ฝากกล่องไม่สำเร็จ")

    def next_ore_pt(self, default):
        return self.search_pt or default

    def _return_home(self, why, count=True):
        """หลุดพื้นที่: มืดแล้ว = กลับบ้านรอเช้า / อยู่หลังบ้าน = วาร์ปมาหน้าบ้านแทนเดินอ้อมกำแพง (26 ธ.ค. 21:07 เดินวนหลังบ้าน 6 นาทีจนตี 2)"""
        if self._is_night():
            return self._wait_night()
        c = R.POS_TRUST[0]
        if c and (c[1] > HOME_PT[1] + 2 or c[0] > EAST_X):
            return self._via_home("อยู่หลังบ้าน" if c[1] > HOME_PT[1] + 2 else "อยู่ฝั่งผาหิน")
        return self._return_walk(why, count)

    def _via_home(self, why):
        if not self._warp_home(why):
            return None
        armed, self._area_armed = getattr(self, "_area_armed", False), False
        try:
            return self._walk_to_field()
        finally:
            self._area_armed = armed
            self._last_prog_t = time.time()

    def _return_walk(self, why, count=True):
        if why.startswith("หนีมอน"):                              # เพิ่งหนีมา อย่าเดินกลับเข้าไปหามอน
            return
        return super()._return_home(why, count)


def _t():
    return time.time()


install()

if __name__ == "__main__":
    sys.exit(R.main())
