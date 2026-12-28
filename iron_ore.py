#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""iron_ore.py — บอทแร่เหล็ก (Iron Mine)

ระบบหา/เดิน/ตี/เก็บ/กลับบ้านฝากแร่ ใช้ของกลางใน rock_loop.py  ไฟล์นี้เก็บเฉพาะเรื่องของแร่เหล็ก:
ไฟล์ข้อมูลทุกไฟล์ขึ้นต้นด้วยชื่อแร่ (ORE) บอทแร่ชนิดอื่นจึงไม่ปนกัน

1. จำจุดแร่: เก็บแร่สำเร็จ -> บันทึกพิกัดที่ยืนตี และจำด้วยว่า "ตรงนั้นยังเห็นแร่เหลืออีกกี่ก้อน"
2. จุดที่ยังมีแร่เหลือ: หาแร่ไม่เจอ หรือกลับจากฝากแร่ที่บ้าน -> เดินกลับไปจุดนั้นก่อน
3. เรียนรู้เวลาเกิดใหม่: จุดที่ตีหมดแล้ว จะกลับไปเมื่อครบเวลา / ไปแล้วไม่เจอ = หักคะแนน
4. จดสถิติ: วินาทีต่อก้อน, กระเป๋าเต็มใช้กี่นาที

ข้อมูล: debug/iron_spots.json, debug/iron_stats.json, debug/iron_runs.csv
รัน:   python iron_ore.py run --no-countdown --pos 6381,13446
หยุด:  python iron_ore.py stop
"""
import json
import math
import os
import sys
import time

import rock_loop as R

ORE = "iron"              # ชื่อแร่: ใช้นำหน้าไฟล์ข้อมูล
MEM_FILE = os.path.join(R.DEBUG_DIR, f"{ORE}_spots.json")
STATS_FILE = os.path.join(R.DEBUG_DIR, f"{ORE}_stats.json")
COMPARE_FILE = os.path.join(R.DEBUG_DIR, f"{ORE}_runs.csv")
OLD_FILES = {"ore_memory.json": MEM_FILE, "learn_stats.json": STATS_FILE, "learn_compare.csv": COMPARE_FILE}   # ชื่อเดิม: ย้ายมาใช้ต่อ

LEFT_KEEP = 1800.0        # จำว่า "ยังมีแร่เหลือ" ไว้นานเท่านี้ (วินาที) เก่ากว่านี้ถือว่าไม่แน่ใจ
EDGE_X = 6356             # จุดแร่ที่ x ต่ำกว่านี้ชิดเขตเมือง (6346) ไม่เดินไปหาเอง (ถ้าผ่านไปเจอยังตีได้)
R.HOME_WARP_PT = R.HOME_EXIT_PT = (6415, 13521)      # 27 ธ.ค.: ผู้ใช้ย้ายบ้านมาใหม่ (เดิม 6339,13453)
R.HOUSE_BACK = (-1, -1, -1, -1)                     # หลังบ้านเดิมไม่มีแล้ว
R.FOOD_HOME = True        # foodhome1: อาหารหมด -> กลับบ้านหยิบจากกล่องเอง
R.TRASH_STONE = True      # trash1: กระเป๋าเต็ม -> ลบหินทิ้งแล้วขุดต่อ เต็มด้วยแร่จริงค่อยกลับบ้าน
R.HP_LEFT_RUN = True      # bar1: ไก่แดงหลังแถบว่างไม่นับเป็นเลือด
R.AREA_EXTRA = [(6428, 13488, 35), (6425, 13452, 38)]   # area2/area3: ทุ่งฝั่งตะวันออก (ภาพจริง 25 ธ.ค. 17:29, 18:11-18:16 แร่เยอะ แต่โดนเรียกกลับ 3 ครั้ง ครั้งละ ~1 นาที)
NEAR_TOWN_X = 6361        # edge2: x ต่ำกว่านี้ = ชิดเมือง
DRY_SEC = 50                    # away1: ไม่ได้แร่นานเท่านี้ (วินาที) ตอนอยู่ชิดเมือง = ย้ายที่
DRY_EDGE_X, DRY_EDGE_SEC = 6360, 25      # edge4: ชิดเมืองมาก + หมุนหารอบที่ 2 แล้ว = ย้ายเร็วขึ้น (วัด 27 ธ.ค.: ตีที่ x 6350-59 ก้อนถัดไปใช้ 83 วิ ที่อื่น ~48)
LEFT_BONUS = 3.0          # คะแนนพิเศษของจุดที่ยังมีแร่เหลือ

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


def _move_old_files():
    """ข้อมูลที่บอทรุ่นก่อน (rock_learn.py) จำไว้ -> ย้ายมาเป็นชื่อใหม่ ไม่ต้องเริ่มจำใหม่"""
    for old, new in OLD_FILES.items():
        p = os.path.join(R.DEBUG_DIR, old)
        try:
            if os.path.exists(p) and not os.path.exists(new):
                os.replace(p, new)
        except Exception as e:
            R.log(f"[จำจุด] ย้ายไฟล์ {old} ไม่ได้ {e}")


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
            R.log(f"[จำจุด] อ่านความจำไม่ได้ ({e}) เริ่มใหม่")

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"spots": self.spots, "respawn": self.respawn[-50:]}, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except Exception as e:
            R.log(f"[จำจุด] บันทึกความจำไม่ได้ {e}")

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

    def has_left(self, s):
        """จุดนี้ยังมีแร่เหลือ (เห็นตอนออกมา และยังไม่นานเกินไป)"""
        return s.get("left", 0) > 0 and _now() - s.get("left_t", 0.0) < LEFT_KEEP

    def empty_here(self, pos):
        """หมุนหารอบตัวที่ pos แล้วไม่เห็นแร่ -> จุดแถวนี้ไม่เหลือแร่แล้ว"""
        ch = False
        for s in self.spots:
            if s.get("left", 0) > 0 and math.hypot(s["x"] - pos[0], s["y"] - pos[1]) < GO_MIN_DIST:
                s["left"], ch = 0, True
        if ch:
            self.save()

    def pick_left(self, pos, ok_area, min_dist=0.0, max_dist=1e9):
        """จุดที่ยังมีแร่เหลือ ใกล้ pos ที่สุด หรือ None"""
        c = [(math.hypot(s["x"] - pos[0], s["y"] - pos[1]), i) for i, s in enumerate(self.spots)
             if self.has_left(s) and ok_area((s["x"], s["y"]))]
        c = [q for q in c if min_dist <= q[0] <= max_dist]
        return self.spots[min(c)[1]] if c else None

    def mined(self, pos, left=0):
        """เก็บแร่สำเร็จที่ pos และยังเห็นแร่เหลือ left ก้อน -> (spot, ช่วงเวลาเกิดใหม่ที่วัดได้ หรือ None)"""
        t = _now()
        s = self.nearest(pos)
        gap = None
        if s is None:
            s = {"x": int(pos[0]), "y": int(pos[1]), "hits": 0, "miss": 0, "last": 0.0, "first": t}
            self.spots.append(s)
        else:
            if s.get("last"):
                gap = t - s["last"]
                if 150.0 <= gap <= 3600.0 and not s.get("left", 0):                # สั้นกว่านี้ = น่าจะเป็นแร่ก้อนข้างกันในจุดเดียวกัน ไม่ใช่เกิดใหม่ (รอบก่อนยังมีแร่เหลือก็ไม่นับ)
                    self.respawn.append(round(gap, 1))
                else:
                    gap = None
            n = s["hits"]                                # ขยับจุดเข้าหาค่าเฉลี่ย (พิกัดยืนตีแต่ละครั้งต่างกันนิดหน่อย)
            s["x"] = int(round((s["x"] * n + pos[0]) / (n + 1)))
            s["y"] = int(round((s["y"] * n + pos[1]) / (n + 1)))
        s["hits"] += 1
        s["miss"] = max(0, s.get("miss", 0) - 1)          # เจออีกครั้ง ลดโทษ
        s["last"] = t
        s["left"], s["left_t"] = int(left), t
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
            left = self.has_left(s)
            if not left and (t - s.get("last", 0.0) < wait or t < s.get("rest", 0.0)):
                continue
            d = math.hypot(s["x"] - pos[0], s["y"] - pos[1])
            if d < GO_MIN_DIST or d > GO_MAX_DIST:
                continue
            if home and not ok_area((s["x"], s["y"])):
                continue
            v = (self.score(s) + 0.5 + (LEFT_BONUS if left else 0.0)) / (1.0 + d / 20.0)
            if v > 0 and (bv is None or v > bv):
                best, bv = s, v
        return best


class IronOre(R.RockLoop):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        _move_old_files()
        self.mem = Memory()
        self._visit = None              # จุดที่กำลังเดินไปหา (ไว้ให้คะแนน)
        self._t0 = _now()
        self._collect_ts = []
        self._last_c_t = self._t0
        R.ui(f"🧠 บอทแร่เหล็ก: จำจุดแร่ไว้ {len(self.mem.spots)} จุด (ยังมีแร่เหลือ {sum(map(self.mem.has_left, self.mem.spots))}) | เวลาเกิดใหม่ ~{self.mem.respawn_wait() / 60:.1f} นาที")

    def _no_turn(self, pos):
        """แถวบ้านเดินด้วยจอยอย่างเดียว ไม่หมุนกล้อง (กันหลงในบ้าน)"""
        return R.math.hypot(pos[0] - R.HOME_WARP_PT[0], pos[1] - R.HOME_WARP_PT[1]) < 24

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

    def return_pt(self, default):
        """หลุดไปทางเมือง: กลับไปจุดที่แร่น่าจะเกิดแล้ว ฝั่งตะวันออกของดงแร่ (ไม่กลับไปขอบเขตเดิมแล้วหลุดซ้ำ)"""
        t = _now()
        c = [s for s in self.mem.spots if s["x"] >= default[0] + 4 and math.hypot(s["x"] - default[0], s["y"] - default[1]) <= 35
             and (self.mem.has_left(s) or (t - s.get("last", 0.0) >= self.mem.respawn_wait() and t >= s.get("rest", 0.0)))]
        if not c:
            return default
        s = max(c, key=lambda z: self.mem.score(z) + (LEFT_BONUS if self.mem.has_left(z) else 0.0))
        self._visit = s
        return s["x"], s["y"]

    def _ok_area(self, c):
        if self.search_pt and self.search_pt[0] >= EDGE_X and c[0] < EDGE_X:      # ติดขอบเขตเมือง: ไปแล้วมักหลุดเข้าเขตต้องห้าม
            return False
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
            except (R.Stop, R.AreaOut):
                raise
            except Exception as e:
                R.log(f"[จำจุด] จำจุดพลาด {e!r}")
        return got

    def _ore_left(self):
        """เก็บก้อนนี้แล้วยังเห็นแร่ก้อนอื่นในจออีกกี่ก้อน (ต้องเห็นตรงกัน 2 ภาพ กันเห็นผิด)"""
        try:
            a = self._rocks_now()
            if not a:
                return 0
            b = self._rocks_now()
            return sum(any(math.hypot(r["base"][0] - q["base"][0], r["base"][1] - q["base"][1]) < 60 for q in b) for r in a)
        except (R.Stop, R.AreaOut):
            raise
        except Exception as e:
            R.log(f"[จำจุด] นับแร่ที่เหลือพลาด {e!r}")
            return 0

    def next_ore_pt(self, default):
        """กลับจากบ้าน: ไปจุดที่ยังมีแร่เหลือก่อน ไม่มีก็ไปจุดปกติ"""
        s = self.mem.pick_left(R.HOME_WARP_PT, lambda p: p[0] >= NEAR_TOWN_X + 15 and self._ok_area(p))      # back1: ข้ามจุดชิดบ้าน (22:59 ไปหมุนหาข้างบ้าน 35 วิ ไม่มีแร่)
        if s is None:
            return default
        R.ui(f"🧠 ไปจุดที่ยังมีแร่เหลือ {s['x']},{s['y']} (เห็นอีก {s['left']} ก้อน)")
        self._visit = s
        return s["x"], s["y"]

    def _remember(self):
        t = _now()
        self._collect_ts.append(t)
        dt = t - self._last_c_t
        self._last_c_t = t
        pos = self._pos_now()
        msg = ""
        if pos:
            left = self._ore_left()
            s, gap = self.mem.mined(pos, left)
            msg = f" | จุด {s['x']},{s['y']} ตีได้ {s['hits']} ครั้ง" + (f" ยังเห็นแร่อีก {left} ก้อน" if left else "")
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
        d = {"mode": ORE, "start": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self._t0)),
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

    def scan360(self):
        """away1: วนอยู่ชิดเมืองเกิน DRY_SEC ไม่ได้แร่สักก้อน (ต้นไม้บังแร่/แร่ฝั่งเมืองเดินไม่ถึง) -> ไปทุ่งตะวันออกก่อน แล้วค่อยหา
        (26 ธ.ค. 05:27-05:34 วนที่เดิม 7 นาทีได้ 2 ก้อน) ทำได้ครั้งเดียวต่อแร่หนึ่งก้อน"""
        k = len(self._collect_ts)
        dry = _now() - (self._collect_ts[-1] if k else self._t0)
        if getattr(self, "_trash_k", None) == k:                 # edge5: เวลาลบหิน ~30 วิ ไม่นับว่าหาแร่ไม่เจอ
            dry -= self._trash_s
        self._scan_n = getattr(self, "_scan_n", 0) + 1 if getattr(self, "_scan_k", None) == k else 1
        self._scan_k = k
        again = self._scan_n >= 2 and dry > DRY_EDGE_SEC
        if MEMORY_WALK and self.search_pt and (dry > DRY_SEC or again) and getattr(self, "_away_k", None) != k:
            p0 = self._pos_now()
            if p0 and p0[0] < (NEAR_TOWN_X + 4 if dry > DRY_SEC else DRY_EDGE_X) and NEAR_TOWN_X + 4 <= self.search_pt[0]:
                self._away_k = k
                t0 = self.return_pt(self.search_pt)
                R.ui(f"🧠 {dry:.0f} วิแล้วยังไม่ได้แร่แถวขอบเมือง ({p0[0]},{p0[1]}) → ย้ายไปทุ่งตะวันออก {t0[0]},{t0[1]}")
                self.mem.empty_here(p0)
                try:
                    self.fast_walk(t0, GO_TOL, GO_MAX_STEPS)
                except (R.Stop, R.AreaOut):
                    raise
                except Exception as e:
                    R.log(f"[จำจุด] ย้ายจุดพลาด {e!r}")
        return super().scan360()

    # ----------------------------------------------------------------- ไม่เจอแร่ -> ไปจุดที่จำไว้
    def explore(self):
        if self._visit is not None:                         # ไปจุดที่จำแล้วหมุนหาไม่เจอ = จุดนี้ยังไม่เกิด/ไม่มีแร่
            self._visit["miss"] = self._visit.get("miss", 0) + 1
            self._visit["left"] = 0
            self._visit["rest"] = _now() + self.mem.respawn_wait() * 0.5      # พักจุดนี้ครึ่งรอบเวลาเกิดใหม่ (ไม่แตะเวลาตีจริง)
            self.mem.save()
            R.log(f"[จำจุด] ไปจุด {self._visit['x']},{self._visit['y']} แล้วไม่เจอ (พลาด {self._visit['miss']})")
            self._visit = None
        if MEMORY_WALK and _now() >= getattr(self, "_walk_off_until", 0.0):      # edge2: หาไม่เจอตอนอยู่ชิดเมือง -> ไปทุ่งตะวันออกเลย ไม่เดินสุ่ม (เดิมเดินสุ่มเข้าเมือง เสียครั้งละ 2-4 นาที)
            p0 = self._pos_now()
            if p0 and self.search_pt and p0[0] < NEAR_TOWN_X <= self.search_pt[0]:
                t0 = self.return_pt(self.search_pt)
                R.ui(f"🧠 อยู่ชิดเมือง ({p0[0]},{p0[1]}) ไม่เห็นแร่ → ไปทุ่งตะวันออก {t0[0]},{t0[1]}")
                self.mem.empty_here(p0)
                try:
                    if self.fast_walk(t0, GO_TOL, GO_MAX_STEPS):
                        return None
                except (R.Stop, R.AreaOut):
                    raise
                except Exception as e:
                    R.log(f"[จำจุด] เดินออกจากขอบเมืองพลาด {e!r}")
        k = len(self._collect_ts)
        self._miss_n = getattr(self, "_miss_n", 0) + 1 if getattr(self, "_miss_k", None) == k else 1
        self._miss_k = k
        if self._miss_n <= WALK_AFTER_MISS and not any(map(self.mem.has_left, self.mem.spots)):      # มีจุดที่แร่ยังเหลือ: ไม่ต้องเดินสุ่มก่อน
            return super().explore()
        if not MEMORY_WALK or _now() < getattr(self, "_walk_off_until", 0.0):      # เดินตามพิกัดเพิ่งล้มเหลว: พัก 5 นาที ใช้เดินสุ่มไปก่อน
            return super().explore()
        pos = self._pos_now()
        if pos:
            self.mem.empty_here(pos)
        s = None
        if pos:
            s = self.mem.pick_left(pos, self._ok_area, GO_MIN_DIST, GO_MAX_DIST) or self.mem.pick(pos, self.search_pt, self._ok_area)
        if s is None:
            return super().explore()
        d = math.hypot(s["x"] - pos[0], s["y"] - pos[1])
        R.ui(f"🧠 ไม่เจอแร่ → เดินไปจุดที่{'ยังมีแร่เหลือ' if self.mem.has_left(s) else 'เคยเจอ'} {s['x']},{s['y']} (ห่าง {d:.0f}, เคยตีได้ {s['hits']})")
        self._visit = s
        try:
            ok = self.fast_walk((s["x"], s["y"]), GO_TOL, GO_MAX_STEPS)
        except R.Stop:
            raise
        except R.AreaOut:
            raise
        except Exception as e:
            R.log(f"[จำจุด] เดินไปจุดพลาด {e!r}")
            ok = False
        if not ok:
            R.log("[จำจุด] เดินไปจุดไม่ถึง -> เดินสุ่มแทน (พักการเดินตามความจำ 1 นาที)")
            self._walk_off_until = _now() + 60.0
            self._visit = None
            super().explore()

    # ----------------------------------------------------------------- จบรอบรัน -> จดผลเทียบ
    def go_bag_box(self, *a, **kw):
        t0 = _now()
        if R.TRASH_STONE and self.trash_when_full():                # trash1: ลบหินแล้วขุดต่อ ไม่ต้องกลับบ้าน
            self._trash_k, self._trash_s = len(self._collect_ts), _now() - t0
            return
        d = self._save_stats(end="bag_full")
        try:
            new = not os.path.exists(COMPARE_FILE)
            with open(COMPARE_FILE, "a", encoding="utf-8") as f:
                if new:
                    f.write("mode,start,collected,minutes,sec_per_ore,spots\n")
                f.write(f"{ORE},{d['start']},{d['collected']},{d['minutes']},{d['sec_per_ore']},{d['spots']}\n")
        except Exception:
            pass
        R.ui(f"🧠 กระเป๋าเต็ม: เก็บ {d['collected']} ก้อน ใช้ {d['minutes']} นาที (เฉลี่ย {d['sec_per_ore']} วิ/ก้อน)")
        return super().go_bag_box(*a, **kw)


R.RockLoop = IronOre          # main() ของ rock_loop สร้างบอทจากชื่อนี้ -> ได้บอทแร่เหล็กแทน

if __name__ == "__main__":
    sys.exit(R.main())
