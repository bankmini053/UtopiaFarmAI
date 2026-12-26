#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""enter.py — เปิดเกมและกดเข้าจนเห็นตัวละคร แล้วจบ (ไม่เดิน ไม่ตี)

ขั้นตอน (ผู้ใช้สอนด้วยภาพ 27 ธ.ค. 2026):
  1. หน้าโฮม            -> กดไอคอน Utopia
  2. หลุดการเชื่อมต่อ    -> กด Okay (กดเฉพาะเมื่ออ่านเจอข้อความเรื่องเชื่อมต่อ/ล็อกอินใหม่)
  3. หน้าเลือกตัวละคร    -> กด Start Adventure
  4. หน้าข่าว/กิจกรรม    -> กด X ขวาบน
  5. เห็นปุ่มดาบ 3 ครั้งติด = เข้าเกมแล้ว
หน้าที่ไม่รู้จัก: ไม่กดอะไร รอ แล้วหยุดพร้อมเก็บภาพ
รัน:   python enter.py run
หยุด:  python enter.py stop
"""
import argparse
import os
import time

import cv2
import numpy as np

import rock_loop as R

ICONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "enter")
MAX_SEC = 300.0                 # รวมทั้งหมด
UNKNOWN_SEC = 120.0             # ไม่รู้จักหน้าจอนานเท่านี้ = หยุด (โหลดเกมนานได้)
NET_WORDS = ("reconnection", "relogin", "reconnect", "disconnected", "network", "connection")
_T = {}


def tpl(name):
    if name not in _T:
        _T[name] = cv2.imread(os.path.join(ICONS, name + ".png"))
    return _T[name]


def match(img, name, roi=None, thr=0.7, scales=(0.94, 1.0, 1.06)):
    """-> (คะแนน, x, y) ของต้นแบบใน img | None   roi = สัดส่วน x0,y0,x1,y1"""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = [int(v * s) for v, s in zip(roi or (0, 0, 1, 1), (w, h, w, h))]
    sub, t, best = img[y0:y1, x0:x1], tpl(name), None
    for s in scales:
        q = cv2.resize(t, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        if q.shape[0] > sub.shape[0] or q.shape[1] > sub.shape[1]:
            continue
        _, v, _, loc = cv2.minMaxLoc(cv2.matchTemplate(sub, q, cv2.TM_CCOEFF_NORMED))
        if best is None or v > best[0]:
            best = (float(v), x0 + loc[0] + q.shape[1] // 2, y0 + loc[1] + q.shape[0] // 2)
    return best if best and best[0] >= thr else None


def words(img, box):
    h, w = img.shape[:2]
    x0, y0, x1, y1 = int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)
    return [q[0].lower() for q in R.ocr_words(img[y0:y1, x0:x1], psm=6)]


def look(img):
    """img = ภาพดิบตามที่จอแสดง -> (ชื่อหน้า, จุดแตะ | None)"""
    h, w = img.shape[:2]
    if h > w:                                                    # จอตั้ง = หน้าโฮมของเครื่อง
        m = match(img, "game_icon", thr=0.75)
        return ("home", m[1:]) if m else ("portrait", None)
    fr = R.Frame(img, img.shape[:2], False)
    if R.sword_present(fr)[0]:
        return "game", None
    m = match(img, "okay", (0.30, 0.52, 0.70, 0.80))
    if m:
        got = words(img, (0.28, 0.22, 0.72, 0.60))
        if any(R._like(k, g, 0.75) for g in got for k in NET_WORDS):
            return "warning", m[1:]
        return "dialog", None                                    # กล่องข้อความอื่น: ไม่กดแทนผู้ใช้
    m = match(img, "start", (0.70, 0.70, 1.0, 0.95), 0.6)
    if m or any(R._like("adventure", g, 0.75) for g in words(img, (0.76, 0.76, 0.96, 0.88))):
        return "start", (m[1:] if m else (int(0.861 * w), int(0.82 * h)))
    c = R.find_tpl(fr, "close_x", (1080, 0, 1210, 75), 0.6)
    if c:
        return "news", c[1:]
    return "unknown", None


TH = {"home": "📱 หน้าโฮม → กดไอคอนเกม", "warning": "🔌 หลุดการเชื่อมต่อ → กด Okay",
      "start": "▶️ หน้าเลือกตัวละคร → กด Start Adventure", "news": "📰 หน้าข่าว → กด X"}
WAIT = {"home": 8.0, "warning": 5.0, "start": 8.0, "news": 2.0}


def grab(dev):
    raw = dev.sh("screencap -p", binary=True)
    arr = np.frombuffer(raw, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR) if arr.size else None


def save(img, name):
    R.save_event("enter_" + name, type("F", (), {"img": img})())


def enter(dev):
    t0 = known = time.time()
    seen, last, taps = 0, None, {}
    while time.time() - t0 < MAX_SEC:
        R.check_stop()
        img = grab(dev)
        if img is None:
            R.nap(2.0)
            continue
        page, pt = look(img)
        if page != last:
            R.log(f"[เข้าเกม] เห็นหน้า {page}")
            save(img, page)
            last = page
        if page == "game":
            seen, known = seen + 1, time.time()
            if seen >= 3:
                R.ui(f"✅ เข้าเกมแล้ว ({time.time() - t0:.0f} วิ)")
                return
            R.nap(2.5)
            continue
        seen = 0
        if pt:
            known = time.time()
            taps[page] = taps.get(page, 0) + 1
            if taps[page] > 6:
                raise R.Stop(f"กดหน้า {page} 6 ครั้งแล้วไม่ไปต่อ")
            R.ui(TH[page])
            dev.sh(f"input tap {int(pt[0])} {int(pt[1])}")
            R.nap(WAIT[page])
            continue
        if time.time() - known > UNKNOWN_SEC:
            save(img, "stuck")
            raise R.Stop(f"เจอหน้าที่ไม่รู้จัก ({page}) เกิน {UNKNOWN_SEC:.0f} วิ")
        R.nap(3.0)
    raise R.Stop("เข้าเกมไม่สำเร็จในเวลาที่กำหนด")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "stop"])
    if ap.parse_args().cmd == "stop":
        open(R.STOP_FILE, "w").close()
        return
    R.QUIET = True
    dev = R.Device()
    R._to_file("", "=" * 20 + " เริ่มรัน " + "=" * 20)
    R.install_stop_handlers()
    try:
        enter(dev)
    except R.Stop as e:
        R.ui(f"⏹ หยุด: {e}")
    except KeyboardInterrupt:
        R.ui("⏹ หยุด (Ctrl+C)")


if __name__ == "__main__":
    main()
