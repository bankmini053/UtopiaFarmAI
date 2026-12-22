#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rock_learn.py — บอทขุดแร่รุ่น "จำเอง" (ทดลอง)

ใช้ระบบขุดแร่ทั้งหมดของ rock_loop.py (หาแร่ / เดินเข้าหา / ตี / เก็บ / วาปกลับบ้านตอนกระเป๋าเต็ม)
แล้วเพิ่ม "ความจำ" ที่เก็บข้ามรอบรันไว้ใน debug/ore_memory.json:

1. จำจุดแร่: ทุกครั้งที่เก็บแร่สำเร็จ บันทึกพิกัดที่ยืนตีไว้ (จุดใกล้กันรวมเป็นจุดเดียว)
2. เรียนรู้เวลาเกิดใหม่: ตีจุดเดิมซ้ำได้ = แร่เกิดใหม่ภายในเวลานั้น -> ไม่กลับไปจุดที่เพิ่งตีจนกว่าจะครบเวลา
3. หมุนรอบตัวแล้วไม่เจอแร่: แทนที่จะ "เดินสุ่ม" ให้เดินไปจุดแร่ที่จำไว้ (ใกล้ + เคยเจอบ่อย + ครบเวลาเกิดใหม่)
   ไปแล้วไม่เจอ = หักคะแนนจุดนั้น (จุดที่ไม่เจอบ่อยจะถูกเลิกไปเอง)
4. จดสถิติ: กี่วินาทีต่อแร่ 1 ก้อน, กระเป๋าเต็มใช้กี่นาที -> debug/learn_stats.json + debug/learn_compare.csv
   ไว้เทียบกับบอทเดิม (rock_loop.py)

รัน:   python rock_learn.py run --no-countdown --pos 6381,13446
หยุด:  python rock_learn.py stop     (หรือ python rock_loop.py stop ก็ได้ ใช้ไฟล์ STOP เดียวกัน)
"""
import json
import math
import os
import sys
import time

import rock_loop as R

MEM_FILE = os.path.join(R.DEBUG_DIR, "ore_memory.json")
STATS_FILE = os.path.join(R.DEBUG_DIR, "learn_stats.json")
COMPARE_FILE = os.path.join(R.DEBUG_DIR, "learn_compare.csv")

SPOT_MERGE = 6.0          # จุดที่ห่างกันไม่เกินนี้ (หน่วยพิกัด) = จุดแร่เดียวกัน
RESPAWN_DEFAULT = 300.0   # ยังไม่รู้เวลาเกิดใหม่: เดาไว้ 5 นาที
RESPAWN_MIN, RESPAWN_MAX = 60.0, 1200.0
MEMORY_WALK = True        # ใช้ fast_walk (อ่านพิกัด 1 ครั้ง/ก้าว) แทน nav.goto ที่ช้า ~1 นาที/ก้าว
WALK_AFTER_MISS = 1       # หมุนหา+เดินสุ่มไม่เจอกี่ครั้งก่อน ค่อยเดินไปจุดที่จำไว้
GO_MIN_DIST = 12.0         # จุดที่ใกล้กว่านี้ = ยืนอยู่แถวนั้นแล้ว (หมุนหาไปแล้ว) ไม่ต้องเดินไป
GO_MAX_DIST = 60.0        # ไกลกว่านี้ไม่เดินไป (เดินตามพิกัดช้า: อ่านพิกัดทุกก้าว)
GO_TOL = 7                # ถึงจุดเมื่อห่างไม่เกินนี้
GO_MAX_STEPS = 7
MISS_PENALTY = 0.6        # ไปแล้วไม่เจอ หักคะแนนเท่านี้ต่อครั้ง
FORGET_SCORE = -2.0       # คะแนนต่ำกว่านี้ = เลิกไปจุดนี้


def _now():
    return time.time()


class Memory:
    def __init__(self, path=MEM_FILE):
        self.path = path
        self.spots = []                 # {"x","y","hits","miss","last","first"}
        self.respawn = []               # ช่วงเวลา (วินาที) ที่ตีจุดเดิมซ้ำได้
        self.load()

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            self.spots = list(d.get("spots", []))
            self.respawn = [float(x) for x in d.get("respawn", [])][-50:]
        except FileNotFoundError:
            pass
        except Exception as e:
            R.log(f"[เรียนรู้] อ่านความจำไม่ได้ ({e}) เริ่มใหม่")

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"spots": self.spots, "respawn": self.respawn[-50:]}, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except Exception as e:
            R.log(f"[เรียนรู้] บันทึกความจำไม่ได้ {e}")

    def respawn_wait(self):
        """เวลาที่ต้องรอก่อนกลับไปจุดที่เพิ่งตี: ค่าต่ำสุดที่เคยเห็นแร่เกิดใหม่ (เผื่อ 10%)"""
        if len(self.respawn) < 3:
            return RESPAWN_DEFAULT
        v = sorted(self.respawn)[len(self.respawn) // 4]           # ค่าค่อนต่ำ (25%) กันค่าหลอกจากแร่สองก้อนติดกัน
        return max(RESPAWN_MIN, min(RESPAWN_MAX, v * 0.9))

    def nearest(self, pos, within=SPOT_MERGE):
        best, bd = None, None
        for s in self.spots:
            d = math.hypot(s["x"] - pos[0], s["y"] - pos[1])
            if d <= within and (bd is None or d < bd):
                best, bd = s, d
        return best

    def mined(self, pos):
        """เก็บแร่สำเร็จที่ pos -> (spot, ช่วงเวลาเกิดใหม่ที่วัดได้ หรือ None)"""
        t = _now()
        s = self.nearest(pos)
        gap = None
        if s is None:
            s = {"x": int(pos[0]), "y": int(pos[1]), "hits": 0, "miss": 0, "last": 0.0, "first": t}
            self.spots.append(s)
        else:
            if s.get("last"):
                gap = t - s["last"]
                if 150.0 <= gap <= 3600.0:                # สั้นกว่านี้ = น่าจะเป็นแร่ก้อนข้างกันในจุดเดียวกัน ไม่ใช่เกิดใหม่                 # ตีจุดเดิมซ้ำ = แร่เกิดใหม่ภายใน gap วินาที
                    self.respawn.append(round(gap, 1))
                else:
                    gap = None
            n = s["hits"]                                # ขยับจุดเข้าหาค่าเฉลี่ย (พิกัดยืนตีแต่ละครั้งต่างกันนิดหน่อย)
            s["x"] = int(round((s["x"] * n + pos[0]) / (n + 1)))
            s["y"] = int(round((s["y"] * n + pos[1]) / (n + 1)))
        s["hits"] += 1
        s["miss"] = max(0, s.get("miss", 0) - 1)          # เจออีกครั้ง ลดโทษ
        s["last"] = t
        self.save()
        return s, gap

    def score(self, s):
        return s["hits"] - MISS_PENALTY * s.get("miss", 0)

    def pick(self, pos, home, ok_area):
        """เลือกจุดแร่ที่ควรเดินไป: ครบเวลาเกิดใหม่ + อยู่ในพื้นที่ขุด + ไม่ไกลเกิน + คะแนนดี"""
        t, wait = _now(), self.respawn_wait()
        best, bv = None, None
        for s in self.spots:
            if self.score(s) <= FORGET_SCORE:
                continue
            if t - s.get("last", 0.0) < wait or t < s.get("rest", 0.0):
                continue
            d = math.hypot(s["x"] - pos[0], s["y"] - pos[1])
            if d < GO_MIN_DIST or d > GO_MAX_DIST:
                continue
            if home and not ok_area((s["x"], s["y"])):
                continue
            v = (self.score(s) + 0.5) / (1.0 + d / 20.0)
            if v > 0 and (bv is None or v > bv):
                best, bv = s, v
        return best


class LearnLoop(R.RockLoop):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.mem = Memory()
        self._visit = None              # จุดที่กำลังเดินไปหา (ไว้ให้คะแนน)
        self._t0 = _now()
        self._collect_ts = []
        self._last_c_t = self._t0
        R.ui(f"🧠 โหมดจำเอง: จำจุดแร่ไว้ {len(self.mem.spots)} จุด | เวลาเกิดใหม่ ~{self.mem.respawn_wait() / 60:.1f} นาที")

    # ----------------------------------------------------------------- ตำแหน่งปัจจุบัน
    def _pos_now(self):
        """พิกัดตอนนี้: ใช้ค่าล่าสุดถ้ายังไม่ได้เดินหลังอ่าน ไม่งั้นอ่านใหม่ 1 ครั้ง"""
        pt = R.POS_TRUST
        if pt[0] is not None and getattr(self.dev, "moved_t", 0.0) <= pt[1]:
            return pt[0]
        try:
            c = R.read_coords_once(self.dev.grab())
        except R.Stop:
            raise
        except Exception:
            c = None
        return c or pt[0]

    def _ok_area(self, c):
        try:
            return R.area_state(c, self.search_pt)[0] == 0
        except Exception:
            return True

    # ----------------------------------------------------------------- เก็บแร่สำเร็จ -> จำจุด
    def collect(self):
        got = super().collect()
        if got:
            try:
                self._remember()
            except R.Stop:
                raise
            except Exception as e:
                R.log(f"[เรียนรู้] จำจุดพลาด {e!r}")
        return got

    def _remember(self):
        t = _now()
        self._collect_ts.append(t)
        dt = t - self._last_c_t
        self._last_c_t = t
        pos = self._pos_now()
        msg = ""
        if pos:
            s, gap = self.mem.mined(pos)
            msg = f" | จุด {s['x']},{s['y']} ตีได้ {s['hits']} ครั้ง"
            if gap:
                msg += f" (เกิดใหม่ภายใน {gap / 60:.1f} นาที)"
            if self._visit is not None and math.hypot(self._visit["x"] - pos[0], self._visit["y"] - pos[1]) <= 15:
                R.ui("🧠 เดินไปจุดที่จำไว้แล้วเจอแร่จริง")
        self._visit = None
        n = len(self._collect_ts)
        mins = (t - self._t0) / 60.0
        avg = (t - self._t0) / n
        R.ui(f"🧠 ก้อนที่ {n} ใช้ {dt:.0f} วิ | เฉลี่ย {avg:.0f} วิ/ก้อน ({mins:.1f} นาที){msg}")
        self._save_stats()

    def _save_stats(self, end=None):
        n = len(self._collect_ts)
        el = _now() - self._t0
        d = {"mode": "learn", "start": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self._t0)),
             "collected": n, "minutes": round(el / 60.0, 1),
             "sec_per_ore": round(el / n, 1) if n else None,
             "spots": len(self.mem.spots), "respawn_wait_s": round(self.mem.respawn_wait()),
             "end": end}
        try:
            with open(STATS_FILE, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
        except Exception:
            pass
        return d

    # ----------------------------------------------------------------- ไม่เจอแร่ -> ไปจุดที่จำไว้
    def explore(self):
        if self._visit is not None:                         # ไปจุดที่จำแล้วหมุนหาไม่เจอ = จุดนี้ยังไม่เกิด/ไม่มีแร่
            self._visit["miss"] = self._visit.get("miss", 0) + 1
            self._visit["rest"] = _now() + self.mem.respawn_wait() * 0.5      # พักจุดนี้ครึ่งรอบเวลาเกิดใหม่ (ไม่แตะเวลาตีจริง)
            self.mem.save()
            R.log(f"[เรียนรู้] ไปจุด {self._visit['x']},{self._visit['y']} แล้วไม่เจอ (พลาด {self._visit['miss']})")
            self._visit = None
        k = len(self._collect_ts)
        self._miss_n = getattr(self, "_miss_n", 0) + 1 if getattr(self, "_miss_k", None) == k else 1
        self._miss_k = k
        if self._miss_n <= WALK_AFTER_MISS:
            return super().explore()
        if not MEMORY_WALK or _now() < getattr(self, "_walk_off_until", 0.0):      # เดินตามพิกัดเพิ่งล้มเหลว: พัก 5 นาที ใช้เดินสุ่มไปก่อน
            return super().explore()
        pos = self._pos_now()
        s = self.mem.pick(pos, self.search_pt, self._ok_area) if pos else None
        if s is None:
            return super().explore()
        d = math.hypot(s["x"] - pos[0], s["y"] - pos[1])
        R.ui(f"🧠 ไม่เจอแร่ → เดินไปจุดที่เคยเจอ {s['x']},{s['y']} (ห่าง {d:.0f}, เคยตีได้ {s['hits']})")
        self._visit = s
        try:
            ok = self.fast_walk((s["x"], s["y"]), GO_TOL, GO_MAX_STEPS)
        except R.Stop:
            raise
        except R.AreaOut:
            raise
        except Exception as e:
            R.log(f"[เรียนรู้] เดินไปจุดพลาด {e!r}")
            ok = False
        if not ok:
            R.log("[เรียนรู้] เดินไปจุดไม่ถึง -> เดินสุ่มแทน (พักการเดินตามความจำ 1 นาที)")
            self._walk_off_until = _now() + 60.0
            self._visit = None
            super().explore()

    # ----------------------------------------------------------------- จบรอบรัน -> จดผลเทียบ
    def go_bag_box(self, *a, **kw):
        d = self._save_stats(end="bag_full")
        try:
            new = not os.path.exists(COMPARE_FILE)
            with open(COMPARE_FILE, "a", encoding="utf-8") as f:
                if new:
                    f.write("mode,start,collected,minutes,sec_per_ore,spots\n")
                f.write(f"learn,{d['start']},{d['collected']},{d['minutes']},{d['sec_per_ore']},{d['spots']}\n")
        except Exception:
            pass
        R.ui(f"🧠 กระเป๋าเต็ม: เก็บ {d['collected']} ก้อน ใช้ {d['minutes']} นาที (เฉลี่ย {d['sec_per_ore']} วิ/ก้อน)")
        return super().go_bag_box(*a, **kw)


R.RockLoop = LearnLoop          # main() ของ rock_loop สร้างบอทจากชื่อนี้ -> ได้รุ่นจำเองแทน

if __name__ == "__main__":
    sys.exit(R.main())
