#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""watch.py — ยืนดูอย่างเดียว เก็บภาพให้ครบวันในเกม (เช้า/เที่ยง/เย็น/กลางคืน) ไว้ทำสีแร่ชนิดใหม่

ไม่เดิน ไม่ตี ไม่เรียกสัตว์เลี้ยง (มีมอนอยู่ใกล้) ทำแค่: จับภาพ, กินเมื่อหิว/กระหาย, หมุนกล้องดูรอบตัวเป็นช่วงๆ
เลือดต่ำกว่า 30% (ดูซ้ำแล้วจริง) = กดโฮมออกจากเกม
ภาพ: debug/events/<วัน>_<เวลา>_watch_<เวลาเกม>_<มุม>.jpg ขนาดเต็ม
รัน:   python watch.py run --min 19
หยุด:  python watch.py stop
"""
import argparse
import glob
import os
import time

import cv2

import rock_loop as R

EVERY = 15.0              # จับภาพมุมหลักทุกกี่วินาที (= 20 นาทีในเกม)
ROUND_EVERY = 270.0       # หมุนกล้องดูรอบตัวทุกกี่วินาที (= 6 ชั่วโมงในเกม)
EAT_AT = 0.20             # หลอดอาหาร/น้ำเหลือเท่านี้ = กิน 1 ชิ้น
EXIT_HP = 0.30


def save(fr, tag):
    d = os.path.join(R.DEBUG_DIR, "events")
    os.makedirs(d, exist_ok=True)
    cv2.imwrite(os.path.join(d, time.strftime("%d_%H%M%S") + "_watch_" + tag + ".jpg"), fr.img, [cv2.IMWRITE_JPEG_QUALITY, 82])


class Watch:
    def __init__(self, dev):
        self.dev, self.clock = dev, R.ClockReader()
        self.hp = None
        self.eat_t = self.look_t = 0.0
        self.eat_bad = 0
        self.homed = False

    def look(self):
        """จับภาพ 1 ภาพ + เช็กเลือด/อาหาร -> ภาพ"""
        R.check_stop()
        fr = self.dev.grab()
        if fr is None or not R.sword_present(fr)[0]:
            return fr
        hp = R.player_hp(fr)
        if hp is not None:
            if hp < EXIT_HP:
                f2 = self.dev.grab()
                h2 = R.player_hp(f2) if f2 is not None and R.sword_present(f2)[0] else None
                if h2 is not None and h2 < EXIT_HP:
                    R.RockLoop.press_home(self, f"เลือดเหลือ {h2:.0%} ใกล้ตาย")
                    save(f2, "panic")
                    raise R.Stop(f"ใกล้ตาย (เลือด {h2:.0%}) กดปุ่มโฮมแล้ว")
            if self.hp is not None and self.hp - hp >= 0.05:
                R.ui(f"⚠️ เลือดลด {self.hp:.0%}→{hp:.0%} (ยืนเฉยๆ ไม่ตีสวน)")
                save(fr, "hit")
            self.hp = hp
        now = time.time()
        if now - self.eat_t >= 25.0:
            f, w = R.bar_fill(fr, "food_bar"), R.bar_fill(fr, "water_bar")
            if f is not None and w is not None and min(f, w) <= EAT_AT:
                self.eat_t = now
                if self.eat_bad >= 3:
                    return fr
                self.dev.tap(*fr.A("food_slot"))
                R.nap(1.3)
                g = self.dev.grab()
                f2, w2 = R.bar_fill(g, "food_bar"), R.bar_fill(g, "water_bar")
                self.eat_bad = 0 if (f2 or 0) > f + 0.05 or (w2 or 0) > w + 0.05 else self.eat_bad + 1
                R.ui(f"🍲 กิน (อาหาร {f:.0%}→{f2:.0%} น้ำ {w:.0%}→{w2:.0%})" + (" ⚠️ หลอดไม่ขึ้น" if self.eat_bad else ""))
        return fr

    def wait(self, sec):
        end = time.time() + sec
        while time.time() < end:
            self.look()
            R.nap(min(2.0, max(0.05, end - time.time())))

    def shot(self, tag):
        fr = self.look()
        if fr is None:
            return
        _, per, t, src = self.clock.current(fr)
        save(fr, f"{t.replace(':', '')}_{tag}")
        R.log(f"[ดู] {t} ({per}, {src}) มุม {tag} เลือด {self.hp if self.hp is None else round(self.hp, 2)}")

    def turn_round(self):
        """หมุนกล้องรอบตัว 6 ช่วง (ตัวละครไม่ขยับ)"""
        R.ui("🎥 หมุนกล้องดูรอบตัว")
        for k in range(1, 5):                                    # ดูภาพจริง 26 ธ.ค.: ช่วงละ 90° ครบรอบ = 4 ช่วง
            self.turn90()
            self.shot(f"r{k}")

    def turn90(self):
        for _ in range(2):
            self.dev.camera_drag(R.CAM_DRAG_PX * 1.5, 0, R.CAM_DRAG_MS)
            R.nap(0.2)
        R.nap(1.0)

    def run(self, minutes, turn=0, rounds=False):
        self.look()
        for _ in range(turn):
            self.turn90()
        t0 = time.time()
        next_round = t0 + 20.0 if rounds else t0 + 1e9
        n = 0
        R.ui(f"👀 ยืนดูและจับภาพ {minutes} นาที (ครบวันในเกม) ไม่เดิน ไม่ตี")
        while time.time() - t0 < minutes * 60:
            t = time.time()
            if t >= next_round:
                self.turn_round()
                next_round = t + ROUND_EVERY
            self.shot("m")
            n += 1
            if n % 8 == 0:
                R.ui(f"👀 จับไป {n} ภาพ ({(time.time() - t0) / 60:.0f}/{minutes} นาที) เลือด {self.hp or 0:.0%}")
            self.wait(max(0.5, EVERY - (time.time() - t)))
        R.ui("✅ จับภาพครบวันแล้ว → ยืนเฝ้าต่อ กินเมื่อหิว รอคำสั่ง")
        while True:
            self.wait(10.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "stop"])
    ap.add_argument("--min", type=int, default=19)
    ap.add_argument("--turn", type=int, default=0, help="ก่อนเริ่ม หมุนกล้องกี่ช่วง (ช่วงละ 90°)")
    ap.add_argument("--rounds", action="store_true", help="หมุนกล้องดูรอบตัวเป็นช่วงๆ ด้วย")
    a = ap.parse_args()
    if a.cmd == "stop":
        open(R.STOP_FILE, "w").close()
        return
    for f in glob.glob(os.path.join(R.DEBUG_DIR, "events", "*.jpg")):
        if "_watch_" not in f:
            os.remove(f)
    R.QUIET = True
    dev = R.Device()
    R.log(f"รูท: {dev.root_ok()}")
    R._to_file("", "=" * 20 + " เริ่มรัน " + "=" * 20)
    R.install_stop_handlers()
    try:
        Watch(dev).run(a.min, min(a.turn, 3), a.rounds)
    except R.Stop as e:
        R.ui(f"⏹ หยุด: {e}")
    except KeyboardInterrupt:
        R.ui("⏹ หยุด (Ctrl+C)")
    R.QUIET = False
    R.ui("📄 รายละเอียด: debug/bot.log")


if __name__ == "__main__":
    main()
