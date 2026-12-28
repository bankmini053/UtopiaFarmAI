#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
rock_loop.py - บอทวนทดสอบ: จุดมองหา -> หาหิน -> ตี -> จุดมองหา -> กล่อง(บ้าน) -> จุดมองหา -> วนซ้ำ

ขั้นตอน (ตามที่กำหนด):
  1) เดินไปใกล้ "พิกัดจุดมองหา" แล้วมองหาหิน (เลือกโทนสีหินตามช่วงเวลาในเกม จากรูปในโฟลเดอร์ icons)
  2) เจอหิน -> เดินเข้าไปชิดตัวละคร -> ตี
  3) ตีแล้วชื่อบนแถบตรงกับแร่ -> พิมพ์ "ตีสำเร็จ" -> กลับไปจุดมองหา
  4) เดินไปใกล้ "พิกัดกล่อง" -> ถ้าเห็นรูปมือขึ้น -> พิมพ์ "กลับบ้านสำเร็จ"
  5) กลับไปจุดมองหา -> วนอยู่อย่างนั้น

เป้าหมายของไฟล์นี้คือทดสอบ: อ่านเวลา/เลือกรูปหินตามช่วงเวลาถูกไหม (เช้า/เย็น)
ทุกครั้งที่หาหินจะพิมพ์ผลต่อโปรไฟล์ + เซฟ debug/time_log.csv ไว้ดูย้อนหลัง

ใส่พิกัดที่หัวไฟล์: SEARCH_COORD และ BOX_COORD (ถ้ายังเป็น None: ใช้ตำแหน่งปัจจุบันเป็นจุดมองหา / ข้ามขั้นไปกล่อง)

คำสั่ง:
  python rock_loop.py run                       # เริ่มวน
  python rock_loop.py run --max-rounds 3        # วนแค่ 3 รอบแล้วหยุด
  python rock_loop.py calibrate                 # จับภาพ 1 เฟรม -> debug/calibrate.png + พิมพ์สิ่งที่บอทอ่านได้
  python rock_loop.py calibrate --image ภาพ.png --landscape
  python rock_loop.py test-input joystick|hold|camera [--backend input|sendevent]
  python rock_loop.py camera-cal                # วัดว่ากล้องหมุนไหม/ทิศไหน แล้วเซฟค่าไว้ใช้
  python rock_loop.py doctor                    # ตรวจ root/tesseract/จับภาพ/อ่านเวลา-พิกัด-ชื่อ
  python rock_loop.py stop                      # สั่งหยุดบอทที่รันอยู่ (หรือกด q + Enter / Ctrl+C ที่หน้าต่างบอท)
"""
import argparse
import cmath
import difflib
import glob
import json
import math
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import Counter

import cv2
import numpy as np

try:
    import pytesseract
    HAS_TESS = shutil.which("tesseract") is not None      # ต้องมีโปรแกรม tesseract จริง ไม่ใช่แค่ pytesseract
except Exception:          # ยังไม่ได้ลง pytesseract/tesseract: บอททำงานได้ แต่อ่านชื่อ/นาฬิกาไม่ได้
    pytesseract = None
    HAS_TESS = False

# =============================================================================
# CONFIG  (แก้ที่นี่)
# =============================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, "templates")
DEBUG_DIR = os.path.join(BASE_DIR, "debug")

# พิกัด UI ทั้งหมดเขียนเป็น "พิกเซลอ้างอิง" ของภาพแนวนอน 1210x720 (เกมบนเครื่อง cloud 720x1280 หลังหมุนกลับ)
REF_W, REF_H = 1210, 720

# screencap ของเครื่อง cloud เป็นจอตั้ง แต่เกมถูกหมุนตามเข็ม 90° อยู่ในจอ
SCREEN_ROTATED = "auto"      # "auto" | True | False
VIEW_HEIGHT = 1210           # ความสูงส่วนเกมในภาพจอตั้ง (ตัดแถบปุ่ม back/home) None = ประมาณเอง

ANCHORS = {
    "joy_center":    (227, 540),    # กลางจอยสติ๊ก
    "joy_radius":    65,
    "sword":         (1041, 539),   # ปุ่มดาบ (กดค้างเพื่อตี)
    "hand_guess":    (867, 440),    # ปุ่มมือเก็บของ (วงกลมเหนือปุ่มวิ่ง ขึ้นเมื่อมีของให้เก็บ)
    "char_feet":     (605, 548),    # เท้าตัวละคร
    "char_head":     (605, 330),    # หัวตัวละคร (ตัวละครนอนยาวตามแนวตั้งในภาพแนวนอน เท้าล่าง หัวบน)
    "camera_start":  (760, 250),   # home4: เดิม (929,360) ใกล้บ้านมีปุ่มรายการของใกล้ตัวทับ กล้องไม่หมุน
    #    # จุดเริ่มลากกล้อง (เท่ากับที่ลากจริง)
    "pickaxe_slot":  (370, 676),    # ช่องของที่ 1 = ที่ขุด (กดตอนขวานแดง = เปิดหน้าซ่อม)
    "repair_btn":    (605, 513),    # ปุ่ม Fix (ซ่อมเสร็จจะเปลี่ยนเป็น Equip Now ตำแหน่งเดิม)
    "warp_slot":     (799, 676),    # ช่องของที่ 7 = หินวาร์ปกลับบ้าน (กดตอนกระเป๋าเต็ม)
    "food_slot":     (441, 676),    # ช่องของที่ 2 บนแถบไอเทม = อาหาร (กด 1 ครั้งตอนหลอดอาหาร/น้ำเหลือ 0)
    "repair_close":  (808, 172),    # ปุ่ม X ปิดหน้าซ่อม
}
ROI = {                              # (x1, y1, x2, y2)
    "clock":      (0, 4, 64, 32),
    "player_hp":  (111, 36, 290, 46),     # หลอดเลือดตัวละคร (สีฟ้าเขียว) มุมซ้ายบน
    "food_bar":   (111, 66, 290, 72),     # หลอดอาหาร (ไอคอนส้ม) มุมซ้ายบน: ขาว = มี
    "water_bar":  (111, 93, 290, 99),     # หลอดน้ำ (ไอคอนฟ้า)
    "durability": (335, 698, 405, 712),   # แถบความทนทานใต้ไอคอนที่ขุด (แดง = ขวานพัง)
    "bag_ring2":  (832, 639, 910, 717),   # วงแหวนกระเป๋าตำแหน่งใหม่ (ผู้ใช้ย้าย HUD มาไว้ซ้ายล่าง)
    "bag_ring":   (968, 636, 1046, 712),  # วงแหวนรอบไอคอนกระเป๋า
    "target_bar2": (30, 290, 450, 430),   # ตำแหน่งใหม่: ป้ายชื่อ+เลือดอยู่ข้างซ้ายกลางจอ (ผู้ใช้ย้าย HUD)
    "target_bar": (240, 0, 970, 110),     # แถบชื่อ+เลือดเป้าหมายกลางบน
    "dialog":     (330, 290, 880, 560),   # หน้าต่าง Pick All
    "repair":     (385, 150, 832, 552),    # หน้าต่างซ่อมที่ขุด
}
UI_EXCLUDE = [                        # โซน UI ที่ไม่มองหาหิน
    (0, 0, 195, 205), (30, 205, 260, 280), (195, 0, 480, 50), (200, 55, 425, 230),
    (0, 0, 1210, 60), (880, 0, 1210, 170), (0, 420, 380, 720), (900, 380, 1210, 720),
    (230, 575, 1050, 720), (930, 180, 1010, 280), (1040, 160, 1210, 290),
]
CHAR_EXCLUDE = (515, 300, 650, 572)   # ตัวละครเรา (ผม/เสื้อผ้าไม่ให้นับเป็นหิน)
CHAR_NEAR_ZONE = (500, 255, 800, 590)  # fix79: รอบตัวละคร รวมอาวุธเรืองแสงสีฟ้าที่ถืออยู่ข้างตัว/ผม (เคยถูกอ่านเป็น "หิน" 3 ครั้งใน 9 นาที แล้วเดินตามไม่ถึงสักที เพราะมันขยับตามตัวละคร)
CHAR_NEAR_SMALL = 90                   # ก้อน "เล็กกว่านี้" (px อ้างอิง) ที่อยู่ในโซนนั้นและฐานต่ำกว่า y=340 = ของที่ติดตัวละคร (แร่จริงที่ใกล้ขนาดนั้นต้องใหญ่กว่า ~100px)
ROCK_MAX_SAT, ROCK_MAX_VAL = 50, 125   # หินจริง: สีอิ่มตัว ~30 สว่างเฉลี่ย 70-125 / ลำต้นปาล์ม: อิ่มตัว 54-75 สว่าง 130-156
ROCK_MIN_Y = 150
# hud1: โซนปุ่มขวาบนใน UI_EXCLUDE สูงเกินปุ่มจริง (ปุ่มจบที่ y 218) ก้อนใกล้ที่อยู่หลังปุ่มเลยมองไม่เห็น แล้วไปเล็งก้อนไกล (27 ธ.ค. 15:03)
# -> มองรอบสองเฉพาะมุมนี้ด้วยกรอบที่พอดีปุ่ม แล้วเติมก้อนที่รอบแรกไม่เห็น
HUD_TIGHT = [(0, 0, 1210, 218), (1050, 255, 1210, 293), (0, 0, 900, 720), (0, 380, 1210, 720)]
HUD_ROW_Y = 218                        # hud1: ขอบล่างของแถวปุ่มขวาบน (ถ้วย กล่อง กระเป๋า)
# --- fix79: ตัวตรวจ "แร่จริง" ก่อนล็อกเป้า (ขนาด/รูปทรง/สี) ตัดลำต้นขาว/กระจกบ้าน/เนินเขาสีน้ำเงิน/หินทรายที่เคยถูกอ่านเป็นแร่แล้วเดินไล่จนหลุดพื้นที่ ---
ORE_GATE = True
ORE_SIZE_GATE = False                                          # (ปิด: กลุ่มแร่หลายก้อนติดกันเป็นก้อนใหญ่ได้ และมุมกล้องแต่ละเครื่อง/ท่าต่างกัน เกณฑ์ขนาดตามตำแหน่งจึงตัดแร่จริงทิ้งด้วย)
ORE_SIZE_A, ORE_SIZE_B, ORE_SIZE_MIN = 0.85, 95.0, 45.0      # (ถ้าเปิด) แร่กว้าง/สูงไม่เกิน 0.85*y_ฐาน-95 (px อ้างอิง)
ORE_GRASS_MIN = 0.10                                           # ใต้ฐานก้อนต้องมีหญ้า >= เท่านี้ (ตัดท้องฟ้า/ไอคอน/กระจกบ้านที่ไม่มีหญ้าใต้ฐาน) ไม่ตรวจถ้าฐานต่ำกว่า y=540 (ใต้นั้นเป็นแถบ UI)
ORE_SOLID_MIN, ORE_FILL_MIN = 0.55, 0.34                       # ความทึบของรูปทรง (พื้นที่/ขอบนูน) และสัดส่วนเต็มกรอบ (ต้นไม้/พุ่มโปร่งกว่า)
ORE_COLOR = {                                                  # สีแกนของแร่จริงแต่ละช่วงเวลา (วัดจากไอคอนแร่จริงทุกรูป)
    "night": dict(blue=0.80, mS=105, mV=100),                  # กลางคืน: น้ำเงินสดและเข้ม (แร่จริง mV~70-90 mS~120-170 / ฐานหินบ้าน-แสงอาวุธสว่างกว่า mV>105)
    "dawn":  dict(purp=0.70, tan=0.30, mS=25, mV=120),         # เช้า/เย็น: ม่วง ไม่ใช่ทราย
    "day":   dict(mV=125, green=0.30, tan=0.60, mix=0.40),     # กลางวัน: เข้ม ไม่เขียว ไม่ใช่ทราย
}
_ORE_TILT = [False]                                            # กล้องก้ม/เงยค้างอยู่ -> ไม่ใช้เกณฑ์ขนาดตามตำแหน่ง (มุมมองเปลี่ยน)
GATE_LAST = {}                                                 # เหตุผลที่ตัดก้อนในการหาล่าสุด (ดูในล็อก)
ROCK_DY_WEIGHT = 1.45         # "ใกล้สุด" = ใกล้ตัวละครจริงบนพื้น: ระยะแนวตั้งในภาพ 1px = พื้นไกลกว่าแนวนอน 1px (กล้องก้มมอง) จึงถ่วงน้ำหนักแนวตั้ง
GO_SEARCH = False             # False = ตีเสร็จแล้วหมุนกล้องหาหินตรงที่ยืนเลย ไม่เดินกลับ "จุดมองหา" ตามพิกัด (เดินตามพิกัดช้ามากบนเครื่องคลาวด์) / True = เดินกลับจุดมองหาก่อน
SCAN_FULL_NEAREST = True      # หมุนมองหาหิน: ถ้าก้อนแรกที่เจอยังไกล ให้หมุนครบรอบก่อน แล้วย้อนกลับไปหาก้อนที่ใกล้ที่สุดจริงๆ
SCAN_HALF_SLICES = 3          # หมุนหาแค่ครึ่งรอบ (3 ช่วง ~180°) เจอหินแล้วเลือกก้อนใกล้สุดในนั้นเลย ไม่เจอค่อยหมุนต่อจนครบรอบ (0 = ครบรอบเสมอ)
SCAN_STOP_NEAR = 400          # fast1: เจอแร่ที่ใกล้กว่านี้ (px อ้างอิง) = เดินไปเลย ไม่หมุนหาก้อนที่ใกล้กว่าอีก (เดิม 0 = หมุนครึ่งรอบแล้วหมุนกลับ เสีย ~8 วิ/ก้อน)
ROCK_V_FLOOR = 40

# ช่วงเวลาในเกม (นาทีของวัน): เช้ามืด 05:20-06:20 / กลางวัน 06:20-19:50 / กลางคืน 19:50-05:20
PERIODS = {"dawn": (5 * 60 + 20, 6 * 60 + 20), "day": (6 * 60 + 20, 19 * 60 + 50), "night": (19 * 60 + 50, 5 * 60 + 20)}
TWILIGHT_BLEND_MIN = 40       # ใกล้รอยต่อ ±นาที ใช้โทนม่วง 'dawn' ร่วมด้วย (แสงเปลี่ยนไม่ตรงเวลาเป๊ะ)
CLOCK_READ_INTERVAL = 40.0    # อ่านนาฬิกาทุกกี่วินาที (fix85: เดิม 15 -> OCR กินเวลาบอท นาฬิกาเดินเองระหว่างอ่านอยู่แล้ว)
CLOCK_FALLBACK_VISUAL = True  # อ่านไม่ได้เลย -> เดาจากแสงของฉาก

# ชื่อบนแถบเป้าหมาย: ต้องมีคำเหล่านี้ (ตัวพิมพ์เล็ก) จึงถือว่าเป็นแร่ / ชื่อที่ห้ามตี
ORE_NAME_KEYWORDS = {"dawn": ["mine", "iron", "ore"], "day": ["mine", "iron", "ore"], "night": ["mine", "iron", "ore"]}
NAME_STRICT = True            # อ่านชื่อได้แต่ไม่ใช่แร่ (เช่น ต้นไม้/มอน) = ไม่ใช่หิน ให้ออกจากเป้า (อ่านไม่ออกเลย = ถือว่าตีได้)
NAME_BLOCKLIST = ["poplar", "cow", "chicken", "pig", "sheep", "goblin", "tree", "coconut", "palm", "apple"]   # ต้นไม้/สัตว์ ไม่ใช่แร่

# การสั่งเครื่อง
SHELL_PREFIX = ["su", "-c"]            # ไม่ได้รูท: ["sh", "-c"]
TOUCH_BACKEND = {
    "hold": "input",                   # กดค้างดาบ: "input" | "sendevent"
    "joystick": "input",
    "camera": "input",                 # "input" | "sendevent" | "none" = ไม่หมุนกล้อง ใช้จอยเดินหาแทน
}
TOUCH_EVENT_DEVICE = "/dev/input/event0"   # อุปกรณ์สัมผัสของเครื่องนี้ (จาก getevent)

# จังหวะ/เกณฑ์
HOLD_MS = 1200                # กดค้างดาบครั้งละ
HIT_TIMEOUT = 150             # ตีหินก้อนเดียวไม่เกินกี่วินาที
HP_NO_DROP_RETRY = 2          # เลือดไม่ลดกี่รอบติดกัน -> ขยับเข้าไปอีกนิดแล้วกดใหม่
TIRED_REST_SEC = 0            # พักตอนขึ้น 'เหนื่อย' กี่วินาที (0 = ไม่พัก ตีต่อเลย)
STEP_MS_MIN, STEP_MS_MAX = 300, 750
DIAG_NEAR_TRY = 190            # แร่หายหลังเดินเฉียงจากระยะไม่เกินนี้ = ชิดแล้ว ลองตี
NEAR_TRUST_DIST = 170          # ใช้ 'สีหินรอบตัวเยอะ = ชิดแล้ว' ได้ก็ต่อเมื่อหินที่เห็นอยู่ไม่เกินระยะนี้ (กันนับพื้น/ตัวละครผิด)
WALK_MS_PER_PX = 18            # เดินเข้าหาหินตอนตีไม่โดน: ms ต่อ px ที่ยังขาด (ตัวละครเดินช้า ~55px/วิ)
NEAR_DIST = 105               # ระยะ (px อ้างอิง) เท้า->ฐานหิน ที่ลองตีได้
APPROACH_MAX_STEPS = 40
ENGAGE_TRIES = 8              # ตีไม่โดนเป้ากี่ครั้ง (แต่ละครั้งขยับเข้าใกล้หินมากขึ้น) ก่อนยอมออก
SEARCH_MAX_ROUNDS = 25
AFTER_PICK_WAIT = 0.8         # รอหลังกด Pick All ก่อนทำอย่างอื่น
COLLECT_DELAY = 1.2           # รอกี่วินาทีหลังเลือดหมดก่อนกดปุ่มมือครั้งแรก (ปรับด้วย run --collect-delay)
COLLECT_TAP_GAP = 0.45         # กดมือครั้งแรกกับครั้งที่สองห่างกันกี่วินาที
PICK_WAIT = 1.5               # กดปุ่มมือแล้วรอกี่วินาทีก่อนเช็กว่าหน้าต่าง Pick All ขึ้นหรือยัง (run --pick-wait)
PICK_WAIT_MAX = 4.0           # กดมือแล้วรอสูงสุดกี่วินาทีให้มือหาย/Pick All ขึ้น ก่อนกดซ้ำ
PICK_TRIES = 4                # กดปุ่มมือ/หา Pick All ซ้ำกี่รอบ
CAM_SCAN_SLICES = 6           # มองหาหิน: หมุนรอบตัวแบ่งกี่ช่วง (6 = ช่วงละ 60°) ซ้าย -> เช็กภาพ -> ซ้าย -> เช็กภาพ
CAM_SCAN_SHIFT = 850          # ฉากต้องเลื่อนกี่ px ต่อ 1 ช่วง (ประมาณ 60°) ปรับด้วย run --scan-shift
SWEEP_STEPS = 5               # เดินติด: หมุนกล้องไปขวาทีละนิดกี่ก้าวเพื่อดูว่าชิดหินแล้วหรือยัง (แล้วหมุนกลับที่เดิม)
SWEEP_STEP_PX = 90            # ก้าวละกี่ px ของฉาก
HAND_ZONE = (330, 230, 880, 560)   # รูปมือลอยขึ้นใกล้ตัวละคร (เหนือของที่ดรอป)
HAND_TPL_B64 = "iVBORw0KGgoAAAANSUhEUgAAAB4AAAAhCAAAAADrd0QGAAAAoElEQVQoFXXBiYGbAAAEMU3/RW+Mf3NEymGEya8sjDCxvDXCCBPLS0OY3CwsTxnC5GYxeYghjLCY3IUhjDCHHHIYYcQccsjdCPORmzyMmI/c5Gk030Je5iTkbU4ib3MS+ZhfkY/5FfmYk+TL/Eq+zK+Eyd38Sgw5zElhCHNWDvMfuZtreZhLeZoreZkLeZu/8jFn5cI8lSvzUC7NIbk2wj9KWTsc628B7QAAAABJRU5ErkJggg=="
HAND_TPL2_B64 = "iVBORw0KGgoAAAANSUhEUgAAACAAAAAdCAAAAADu9TFbAAAAkklEQVQoFXXBgWGDMAADMPn/oz0CJM0KlWJo/JISKt5FCRWvQgkVp4pNUEKFOsQmDiVU1BAfMVSoJZY4ldQSS1xqF0vcahdTTLWJKabaxBRTbWKKpT5iiqU2cQslDrWJW1BC/ROXONSbGGKoV0Gc6ofEpX6IW70IMdVTiC+1CfGtliAe6hSneKghLvFUxC1eNJY/cZwpHVTDrZQAAAAASUVORK5CYII="   # มือตอนกลางคืน (จางกว่า)
HAND_LOOT_POS = (531, 365)     # รูปมือลอยตำแหน่งนี้เสมอ (เทียบตัวละคร) ใช้กดสำรองเมื่อตรวจไม่เจอ
ATTACK_TRY_DIST = 0           # (เดิม) ระยะจากเส้นตัวละคร ปิดไว้ ใช้ ARRIVE_T แทน
EAT_ENABLED = True            # หลอดอาหารหรือน้ำเหลือ 0 -> กดช่องอาหาร (food_slot) 1 ครั้ง
EAT_EMPTY_FILL = 0.15         # สัดส่วนแถบขาวที่ถือว่า "หมด"
EAT_COOLDOWN = 25.0           # กินแล้วรออย่างน้อยกี่วินาทีก่อนเช็กใหม่
FOOD_HOME = False             # foodhome1: อาหารในช่อง 2 หมด -> กลับบ้านหยิบจากกล่องก่อน (ฝากแร่ด้วย) ไม่มีจริงค่อยหยุด (บอทแร่เหล็กเปิดใช้)
FOOD_HOME_AGAIN = 1200.0      # ไปหยิบแล้วยังไม่ได้กินภายในเวลานี้ = ไม่ไปซ้ำ หยุดเลย
EAT_CHECK_EVERY = 4.0         # เช็กหลอดทุกกี่วินาที
SLOT1_AT_HP = 0.0            # เลือดเป้าเหลือไม่เกินนี้: กดช่อง 1 (ขวาน) 1 ครั้งแบบช้าๆ แล้วตีปกติต่อ (0 = ปิด)
REACH_LEVELS = (0.15,)          # ตีได้เฉพาะระดับ 'ชิดเท้า' (ฐานหินอยู่ ~15% จากเท้าตามแนวเท้า->หัว) ระดับหัว/กลางตีไม่โดน เดินเข้าอย่างเดียว
LOST_BLIND_T = 1.15           # fix79: เป้าหายตอนห่างเกินนี้ (หน่วยความสูงตัวละคร) = ไม่ใช่ถูกตัวละครบัง -> ไม่เดินบอด ให้หมุนหาใหม่
LOST_BLIND_MS = 1000          # fix79: เดินบอดสูงสุดกี่ ms (เดิม 1500)
ARRIVE_T = 0.30               # ถึงระดับนี้ (ฐานหินห่างเท้าไม่เกิน 30% ของตัวละคร) ถึงหยุดเดินแล้วกดตี
SLOW_HOLD_MS = 450            # เลือดต่ำ: กดปุ่มดาบค้างทีละครั้งช้าๆ
SLOW_GAP = 0.45
SLOT1_PRESS_MS = 450          # กดช่อง 1 ค้างกี่ ms (ช้าๆ แต่ไม่ช้ามาก)
PEEK_EVERY = 4                # เดินตรงทุกกี่ก้าวหันกล้องส่องหินข้างๆ ว่าใกล้กว่าเป้าไหม
PEEK_MAX = 0                  # ส่องไม่เกินกี่รอบต่อหินหนึ่งก้อน
PEEK_NEARER = 0.85            # หินข้างๆ ต้องใกล้กว่าเป้าอย่างน้อยเท่านี้ (ระยะ/ระยะเป้า) ถึงเปลี่ยนเป้า
ALIGN_STEP_CAP = 110          # หมุนกล้องทีละไม่เกินกี่ px ของฉาก (หมุนทีละนิดไปเรื่อยๆ)
STALL_NEED = 2                # เดินแล้วภาพไม่ขยับติดกันกี่ครั้งถึงนับว่าติด (ของนิ่งไม่ขวางทางตรง)
JUMP_UP = 0.30                # เลือดเป้าพุ่งขึ้นเกินนี้ = ก้อนเดิมแตกแล้ว ระบบล็อกก้อนใหม่เอง
SINGLE_TAP_HP = 0.30          # เลือดเหลือน้อยกว่านี้ตีทีละครั้ง กันตีเลยไปโดนก้อนข้างๆ
REPAIR_WAIT = 1.2             # รอหน้าต่างซ่อมขึ้นหลังกดแต่ละครั้ง
LOCK_RADIUS = 200             # ล็อกเป้า: หินก้อนเดิมต้องอยู่ห่างจากตำแหน่งที่ติดตามไว้ไม่เกินนี้ (px อ้างอิง) ไม่งั้นนับว่าเสียเป้า ไม่สลับไปก้อนอื่น
ALIGN_IN = 0.6                # หมุนกล้องจนหินห่างกลางจอไม่เกิน (CAM_CENTER_BAND x ค่านี้)
ALIGN_OUT = 1.3               # หินเยื้องเกิน (CAM_CENTER_BAND x ค่านี้) ถึงจะหมุนกล้องใหม่ (กันหมุนส่ายซ้ายขวา)
DIAG_T = 99                    # เดินเฉียงเข้าหาหินได้ทุกระยะ (ไม่ต้องหมุนกล้องให้ตรงก่อน) หมุน 360° เฉพาะตอนมองไม่เห็นหิน
DIAG_OFF = 99999                # เดินเฉียงเข้าหาหินเสมอ (เร็วกว่าหมุนจอมาก: เดินเฉียง ~1 วิ/ก้าว, หมุนจอ ~10 วิ/ครั้ง) ตั้ง 170 = หมุนจอก่อนเมื่อเยื้องมาก
DIAG_MAX = 40                  # เดินเฉียงได้กี่ก้าวต่อหนึ่งเป้า
SIDE_TRY_MAX = 3               # ระหว่างเดินเข้าหาหิน ลองกดตีหินข้างตัวได้กี่ครั้งต่อหนึ่งเป้า
SIDE_TRY_DIST = 45             # หินข้างตัวต้องชิดตัวละครจริงๆ (ฐานห่างจากเท้าไม่เกินนี้) ถึงจะลองกดตี
SIDE_TRY_MIN_T = 1.0           # เป้าที่ล็อกยังไกลกว่านี้ (หน่วยช่วงตัวละคร) ถึงจะลองตีหินข้าง ใกล้แล้วให้โฟกัสตีเป้าก่อน
LANE_HALF = 66                # 'เส้นแดง' ทางตรงหน้าตัวละคร: หินต้องอยู่ในช่วงกลางจอ ±นี้ (px อ้างอิง) ถึงจะเดินตรง/ตีได้
LANE_IN = 45                  # หมุนกล้องจนหินเข้ามาอยู่ห่างกลางจอไม่เกินนี้ (ในเส้นสบายๆ)
STRIP_W = 129                 # แบ่งจอเป็น 7 ช่องแนวตั้ง กว้างช่องละ ~129px (ตัวละครอยู่ช่องกลาง ช่อง 4) ใช้บอกว่าหินอยู่ห่างกี่ช่อง
ALIGN_MAX_TURNS = 14          # หมุนกล้องปรับเข้าเส้นไม่เกินกี่ครั้ง
ALIGN_MIN_CMD = 26            # fix84: สั่งหมุนเข้าเส้นอย่างน้อยกี่ px ของฉาก (ลากสั้นกว่า ~16px ต่ำกว่าระยะเริ่มลากของจอสัมผัส กล้องไม่ขยับ: เคยวนสั่ง -10 ซ้ำ 10 ครั้งเสีย 3 นาที)
ALIGN_STALL_PX = 10           # fix84: หมุนแล้วหินเข้าหาเส้นน้อยกว่านี้ (px) นับว่า "ไม่คืบ" ไม่คืบ 2 ครั้งติด -> เร่งแรงหมุนทีละเท่าตัว
ALIGN_BOOST_MAX = 1.0
ALIGN_GAIN = 1.0             # หมุนทีละ 85% ของที่เยื้อง กันหมุนเลยเป้า
VIZ = True                    # เซฟภาพ debug/live.jpg ขีดเส้นแดง/เขียวแสดงเป้าที่ล็อก (ปิดด้วย run --no-viz)
NAME_TILT = False             # อ่านชื่อไม่ได้ -> ก้มกล้องลง 1 ระยะแล้วอ่านใหม่ แล้วเงยกลับที่เดิม
DAY_TILT = False              # กลางวัน/เช้ามืด: ก้มกล้องลง 1 ระยะก่อนตี (แถบชื่อ/เลือดไม่จางไปกับท้องฟ้า) เงยกลับหลังตีเสร็จ
NAME_TILT_PX = 140            # ระยะลากก้มกล้อง (px) ต่อ 1 ระยะ
SKY_HI = 0.16                 # fix84: ท้องฟ้าในครึ่งบนของภาพเกินนี้ = กล้องเงยสูงเกิน (เห็นแร่/เดินยาก) -> ก้มลง (วัดได้เฉพาะตอนฟ้าสว่าง)
LEVEL_STEP_PX = 35           # fix84: ก้มทีละกี่ px ตอนปรับมุมกล้อง
LEVEL_MAX_STEPS = 3
PITCH_RESET = True            # fix87: เริ่มรอบหาแร่ทุกครั้ง ตั้งมุมก้มใหม่ให้เท่าเดิม (กล้องก้มลงสุดแล้วเห็นแค่พื้นรอบเท้า = "หาแร่ไม่เจอ")
PITCH_FLOOR_PX = 1100          # ลากก้มให้สุดก่อน (เกินขีดจำกัดได้ เกมหยุดที่ก้มสุดเอง) = จุดอ้างอิงที่รู้แน่นอน
PITCH_STD_UP = 695            # pitch7: 730-790 เงยไป (เห็นแต่ไกล เดินผ่านแร่ข้างตัวไปหาก้อนไกล) 695 = ขอบฟ้าริมบนแบบที่ผู้ใช้เลือก
#   680: วัดจากภาพจริง 22 ธ.ค.: จากก้มสุดจริง 420=มองพื้น 700=ขอบฟ้าอยู่ริมบน (แบบที่ผู้ใช้เลือก) 770=ฟ้าเยอะ
PITCH_CAL = ()                # ใส่ระดับเพื่อถ่ายภาพวัดมุม เช่น (420, 560, 700)
PITCH_KEEP_SEC = 240          # fast1: ตั้งมุมกล้องไปแล้วไม่เกินนี้ และขุดได้ตามปกติ = ไม่ต้องตั้งใหม่ (ภาพก่อน/หลังตั้งเหมือนกันทุกครั้ง แต่เสียครั้งละ 6-7 วิ)
PITCH_UP_STEP = 30            # หาแร่ไม่เจอ: รอบถัดไปเงยเพิ่มทีละเท่านี้ (เห็นแร่ไกลขึ้น)
SCAN_TILTS = (("up", 60),)     # pitch6: หาไม่เจอ -> เงยมองไกลอย่างเดียว (เดิมก้มลง 140 ก่อน เห็นแค่พื้นรอบเท้า ไม่เจอแร่เพิ่ม)
PITCH_UP_EXTRA = 30           # เงยเพิ่มรวมไม่เกินนี้ ตีแร่สำเร็จแล้วกลับมุมมาตรฐาน
BAR_LOST_RETRY = 3            # แถบเป้าหายตอนเลือดยังเหลือเยอะ: ตีต่ออีกกี่ครั้งก่อนสรุปว่าหลุดเป้า
LOST_NEAR_PIX = 3500          # หินหายตอนเข้าใกล้: ต้องมีสีหินรอบตัวอย่างน้อยเท่านี้ถึงนับว่า 'หินบังกล้อง' (ไม่งั้น = เห็นผิด)
HIT_BAR_WAIT = 2.5            # ตีแล้วรอแถบเลือดขึ้นได้นานสุดกี่วินาที (เกม RPG/เน็ตช้า มีดีเลย์)
FAST_GRAB = True               # จับภาพแบบดิบ (เร็วกว่า PNG) ถ้าใช้ไม่ได้จะกลับไป PNG เอง
BURST_TAPS = 3                # ตีรัว: แตะดาบกี่ครั้งต่อรอบก่อนอ่านเลือด (ขวานไม้ -6 ต่อครั้ง)
BURST_GAP = 0.30              # เว้นระหว่างแตะ (วินาที)
BURST_PRESS_MS = 140          # แตะแต่ละครั้งกดค้างกี่ ms
STALE_CYCLES = 3              # เลือดไม่ลดติดกันกี่รอบ(รอบละ BURST_TAPS ครั้ง) ถึงนับว่าตีไม่เข้า
GUARD = True                  # ยามเฝ้า: ไม่เห็นปุ่มตี / อ่านพิกัดไม่ได้ ติดกันหลายครั้ง = หยุดทันที (ปิดด้วย run --no-guard)
GUARD_SWORD_FAILS = 4         # ไม่เห็นปุ่มตีติดกันกี่เฟรมถึงหยุด
GUARD_COORD_FAILS = 6         # อ่านพิกัดไม่ได้ติดกันกี่ครั้งถึงหยุด
GUARD_COORD_EVERY = 20.0      # ตรวจพิกัดทุกกี่วินาที (ตอนตัวละครเดินอยู่)
GUARD_COORD_IDLE_EVERY = 75.0  # fix85: ยืนนิ่ง (หมุนกล้อง/ตี ไม่ได้เดิน) ตรวจพิกัดห่างขึ้น: อ่านพิกัดแต่ละครั้งกิน ~13 วิบนมือถือคลาวด์
KILL_AFTER_STOP = 4.0         # สั่งหยุดแล้วโปรแกรมยังไม่ปิดภายในกี่วินาที = บังคับปิดเอง
STUCK_FRAME_DIFF = 2.0
NEAR_BOX = (430, 330, 790, 640)     # รอบตัวละคร: ถ้ามีสีหินเยอะ = หินอยู่ติดตัวแล้ว (หินใหญ่จนบังตัว/ถูกตัดทิ้ง)
NEAR_PIX = 9000                     # พื้นที่สีหิน (px อ้างอิง) ในกรอบด้านบนที่ถือว่า 'ถึงหินแล้ว'
NEAR_TURN = 0                       # crystal17: ก่อนหมุนเข้าเส้น ถ้าสีแร่รอบตัวถึงค่านี้ ลองตีก่อน (0 = ปิด)
RELOCK_NEAR = 240             # เดินเข้าใกล้ก้อนที่ล็อกจนห่างไม่เกินนี้ (px อ้างอิง) แล้วก้อนนั้นหาย/ไปล็อกก้อนที่ไกลกว่ามาก = ก้อนเดิมเข้าเขตตัวละคร (ถึงแล้ว) ไม่ใช่เปลี่ยนเป้า
RELOCK_JUMP = 70              # ระยะที่เห็นเพิ่มขึ้นเกินนี้หลังเดินเข้าหา ถือว่าเป็นหินคนละก้อน
LOST_NEAR_DIST = 330                # หินหายตอนห่างไม่เกินนี้ = เดินชนติดแล้ว (ไม่ใช่หลุดจอ) -> ตีเลย
PROGRESS_MIN = 10                   # เดินแล้วระยะต้องลดอย่างน้อยกี่ px ไม่งั้นนับว่า 'ไม่คืบหน้า'
UNSTICK_MAX = 4                     # ติดสิ่งกีดขวางกี่ครั้งติดกันแล้วยอมข้ามหินก้อนนี้
PERIOD_TH = {"dawn": "เช้ามืด", "day": "กลางวัน", "night": "กลางคืน"}
BLACKLIST_SEC = 90
BAG_FULL_RATIO = 0.6         # สัดส่วนสีเหลือง/ส้ม/แดงในวงแหวนกระเป๋าที่ถือว่า 'เต็ม'
REPAIR_MAX_FAILS = 3
COUNTDOWN_SEC = 10

# กล้อง: ลากนิ้วที่ camera_start ไปซ้าย/ขวา (จอแนวนอน) ระบบวัดเองว่าลาก 1px แล้วฉากขยับกี่px (มีเครื่องหมาย)
CAM_DRAG_PX = 260             # ระยะลากต่อครั้งตอนกวาด
CAM_DEFAULT_RATIO = -1.11         # อัตรากล้องเริ่มต้น (ฉากขยับ/นิ้วลาก) ใช้ตอนผู้ใช้ยืนยันว่ากล้องหมุนแต่วัดไม่ได้
CAM_DRAG_MS = 380
PROBE_SPAN = 390              # ตีไม่โดน: หันกล้องยาวๆ ไปทางข้างกี่ px ของฉาก เพื่อวัดว่าหินจริงอยู่ตรงไหน แล้วหมุนกลับเส้นตรงเดิม
PROBE_STEP = 130
NEARBY_FIRST = False          # ตีเสร็จแล้วอย่าเลือกหินในภาพทันที: หมุนกล้อง 360° ดูก่อนว่าก้อนไหนใกล้สุดแล้วค่อยเดิน
NEARBY_DIST = 380             # หลังตีสำเร็จ+เก็บ: หินที่ห่างตัวไม่เกินนี้ (px อ้างอิง) = ล็อกก้อนใกล้ตัวก่อน ไม่หมุนหาใหม่
SMOOTH_DRAG_MS = 650          # หมุนเข้าเส้น: ลากช้าๆ ทีละนิด (ฉากขยับครั้งละไม่เกิน ALIGN_STEP_CAP) แล้วอ่านภาพทุกครั้ง
CAM_SWEEP_STEPS = 14          # กวาดซ้ายกี่ครั้งต่อ 1 รอบการมองหา
CAM_CENTER_BAND = 85          # หินอยู่ห่างกลางจอไม่เกินนี้ (px อ้างอิง) = 'อยู่กลาง' เดินตรงได้
CAM_ALIGN_MAX = 4             # หมุนปรับเข้าหาหินไม่เกินกี่ครั้งต่อก้าว
CAM_MAX_SHIFT = 260           # ฉากขยับต่อครั้งไม่เกินนี้ (px) กันวัดสลับรอบ (ROI กว้าง ~750)
CAM_RATIO_OK = (0.75, 1.6)     # cam3: เดิม 0.45-2.2 กว้างไป (27 ธ.ค. 20:43 กลางคืนที่บ้านวัดได้ 60/-67px ควร ~122 -> หันเกินไป 2 เท่า หมุนหาแร่ข้ามไปครึ่งรอบ)
CAM_MIN_SHIFT = 6.0           # ฉากต้องขยับอย่างน้อยกี่px ถึงนับว่ากล้องหมุน
CAM_FILE = os.path.join(DEBUG_DIR, "camera_cal.json")
CAM_SCENE_ROI = (250, 70, 1000, 290)     # ส่วนฉากไกล (ท้องฟ้า/ต้นไม้) ใช้วัดการหมุน ไม่โดน UI/ตัวละคร

# เลย์เอาต์ HUD: "A" = นาฬิกา/พิกัดมุมซ้ายบน (เครื่อง cloud ที่ทดสอบ)  "B" = นาฬิกาขวาบนข้างมินิแมพ + พิกัดใต้มินิแมพ (เครื่องจริง)  "auto" = ลองทั้งคู่
LAYOUT = "auto"
LAYOUT_ROI = {
    "A": {"clock": (0, 4, 64, 32), "coords": (40, 246, 290, 276)},
    "B": {"clock": (888, 3, 958, 25), "coords": (1072, 130, 1205, 160)},
    "C": {"clock": (352, 538, 418, 562), "coords": (1052, 130, 1190, 162)},     # นาฬิกาย้ายมาอยู่เหนือแถบแชท ซ้ายล่าง
}

# โปรไฟล์สีหินสำรอง (ถ้าไม่มีโฟลเดอร์ templates/rocks จะใช้ชุดนี้)
# ถ้ามีรูปใน templates/rocks/<dawn|day|night>/ บอทจะสร้างโปรไฟล์ใหม่จากรูปเองทุกครั้งที่เริ่ม
DEFAULT_PROFILES = {
    "dawn": {"s": [28, 158], "v": [40, 141], "hue": [[0, 9], [151, 179]]},
    "day": {"s": [0, 83], "v": [40, 172], "any_hue": True},
    "night": {"s": [4, 173], "v": [40, 143], "hue": [[99, 119]]},
}

DAY_MIN = 24 * 60
DEBUG = False


_real_sleep = time.sleep
STOP_FLAG = threading.Event()
ASK_PENDING = threading.Event()               # กำลังรอผู้ใช้ตอบ y/n (ตัวอ่านคีย์บอร์ดจะส่งคำตอบมาที่ ASK_ANSWER)
ASK_ANSWER = []
ASK_TTY = {"on": False}


def ask_yn(question, timeout=120):
    """ถามผู้ใช้ y/n ในหน้าจอ -> 'y' | 'n' | None (ไม่มีคีย์บอร์ด/หมดเวลา) หยุดบอทได้ระหว่างรอ"""
    if not ASK_TTY["on"]:
        return None
    del ASK_ANSWER[:]
    ASK_PENDING.set()
    try:
        ui(f"❓ {question}  (พิมพ์ y หรือ n แล้วกด Enter)")
        t0 = time.time()
        while time.time() - t0 < timeout:
            check_stop()
            if ASK_ANSWER:
                return ASK_ANSWER[-1]
            time.sleep(0.1)
        return None
    finally:
        ASK_PENDING.clear()

STOP_FILE = os.path.join(BASE_DIR, "STOP")
STOP_WORDS = {"q", "quit", "stop", "s", "x", "หยุด"}


class Stop(BaseException):      # ไม่ใช่ Exception: กัน except Exception ที่ไหนก็ตามกลืนคำสั่งหยุด
    pass


class AreaOut(BaseException):   # fix79: ยามพบว่าตัวละครหลุดพื้นที่ขุดระหว่างตีแร่ -> run() เดินกลับจุดตั้งต้นแล้วเริ่มรอบใหม่ (ไม่ใช่ Exception กันถูกกลืน)
    pass


QUIET = False                          # True ตอน run: log() ลงไฟล์อย่างเดียว หน้าจอแสดงเฉพาะ ui() (สั้น อ่านง่าย)
BOT_LOG = os.path.join(DEBUG_DIR, "bot.log")


def _dw(t):
    import unicodedata
    return sum(0 if unicodedata.category(c) in ("Mn", "Me", "Cf") else (2 if unicodedata.east_asian_width(c) in ("W", "F") else 1)
               for c in t)


def _fit(t, cols):
    out, w = "", 0
    for c in t:
        cw = _dw(c)
        if w + cw > cols - 1:
            return out.rstrip() + "…"
        out, w = out + c, w + cw
    return out


def _to_file(prefix, text):
    try:
        os.makedirs(DEBUG_DIR, exist_ok=True)
        with open(BOT_LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {prefix}{text}\n")
    except Exception:
        pass


def log(msg):
    """รายละเอียดเต็ม: ลงไฟล์ debug/bot.log เสมอ  หน้าจอแสดงเมื่อไม่ได้อยู่โหมด run (คำสั่ง doctor/test-input ฯลฯ)"""
    text = str(msg).lstrip(" ")
    _to_file("", text)
    if not QUIET:
        sys.stdout.write(f"\r{time.strftime('%H:%M:%S')}  {text}\n")
        sys.stdout.flush()


def ui(msg):
    """บรรทัดสั้นๆ สำหรับหน้าจอ (ชิดซ้าย ตัดให้พอดีความกว้างจอ ไม่มีเวลา) + เก็บลงไฟล์ด้วย"""
    text = str(msg).strip()
    _to_file("▸ ", text)
    cols = shutil.get_terminal_size((40, 20)).columns
    sys.stdout.write("\r" + _fit(text, cols) + "\n")
    sys.stdout.flush()


def stop_requested():
    if STOP_FLAG.is_set():
        return True
    if os.path.exists(STOP_FILE):
        STOP_FLAG.set()
        _arm_watchdog()
        try:
            os.remove(STOP_FILE)                 # ใช้แล้วลบทิ้ง ไม่ให้ค้างไปหยุดรอบหน้า
        except OSError:
            pass
        return True
    return False


def check_stop():
    if stop_requested():
        raise Stop("ผู้ใช้สั่งหยุด")


def nap(sec):
    """sleep ที่ถูกขัดจังหวะได้ทันทีเมื่อสั่งหยุด"""
    end = time.time() + sec
    while True:
        check_stop()
        left = end - time.time()
        if left <= 0:
            return
        _real_sleep(min(0.1, left))


def _arm_watchdog():
    """สั่งหยุดแล้วโปรแกรมยังไม่ปิดภายใน KILL_AFTER_STOP วินาที (เช่น ค้างในคำสั่งเครื่อง) = ปิดตัวเองทันที"""
    if getattr(_arm_watchdog, "armed", False):
        return
    _arm_watchdog.armed = True

    def kill():
        try:
            sys.stdout.write("\r\n⛔ บังคับปิดโปรแกรม\r\n")
            sys.stdout.flush()
        finally:
            os._exit(130)
    t = threading.Timer(KILL_AFTER_STOP, kill)
    t.daemon = True
    t.start()


def install_stop_handlers():
    """หยุดได้ตลอด: Ctrl+C / พิมพ์ q แล้ว Enter / สร้างไฟล์ STOP (คำสั่ง `stop`) / SIGTERM"""
    try:
        os.remove(STOP_FILE)
    except OSError:
        pass
    STOP_FLAG.clear()
    _arm_watchdog.armed = False
    hits = {"n": 0}

    def on_sig(signum, frame):
        hits["n"] += 1
        STOP_FLAG.set()
        _arm_watchdog()
        if hits["n"] >= 2:
            os._exit(130)
        try:
            ui("⏹ หยุดแล้ว (กด Ctrl+C อีกครั้ง=บังคับ)")
        except Exception:
            pass

    for sg in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sg, on_sig)
        except Exception:
            pass

    def reader():
        while not STOP_FLAG.is_set():
            try:
                line = sys.stdin.readline()
            except Exception:
                return
            if not line:
                return
            w_ = line.strip().lower()
            if ASK_PENDING.is_set() and w_ in ("y", "n", "yes", "no", "ใช่", "ไม่"):
                ASK_ANSWER.append("y" if w_ in ("y", "yes", "ใช่") else "n")
                continue
            if w_ in STOP_WORDS:
                STOP_FLAG.set()
                _arm_watchdog()
                ui("⏹ รับ q -> หยุด")
                return

    if sys.stdin is not None and sys.stdin.isatty():
        ASK_TTY["on"] = True
        threading.Thread(target=reader, daemon=True).start()
    ui("⏹ หยุดได้: Ctrl+C / พิมพ์ q+Enter")
    ui("   หรือหน้าต่างอื่น: python rock_loop.py stop")


# =============================================================================
# เครื่อง: จับภาพ + แปลงพิกัด + สั่งแตะ
# =============================================================================
class Frame:
    """หนึ่งเฟรมในแนวนอน + ตัวแปลงพิกัด"""

    def __init__(self, img, raw_shape, rotated):
        self.img = img
        self.h, self.w = img.shape[:2]
        self.raw_shape = raw_shape
        self.rotated = rotated
        self.sx, self.sy = self.w / REF_W, self.h / REF_H

    def A(self, name):
        x, y = ANCHORS[name]
        return int(x * self.sx), int(y * self.sy)

    def box(self, b):
        x1, y1, x2, y2 = ROI[b] if isinstance(b, str) else b
        return int(x1 * self.sx), int(y1 * self.sy), int(x2 * self.sx), int(y2 * self.sy)

    def crop(self, b):
        x1, y1, x2, y2 = self.box(b)
        return self.img[max(0, y1):y2, max(0, x1):x2]

    def to_touch(self, xl, yl):
        """พิกัดบนภาพแนวนอน -> พิกัดสัมผัสบนจอจริง (จอตั้ง: x = กว้าง-1-yl, y = xl)"""
        if self.rotated:
            return int(round(self.raw_shape[1] - 1 - yl)), int(round(xl))
        return int(round(xl)), int(round(yl))


def parse_raw_screencap(raw):
    """ผลลัพธ์ `screencap` ดิบ = หัว 12 หรือ 16 ไบต์ (กว้าง สูง รูปแบบ [สี]) + RGBA -> ภาพ BGR / None"""
    if not raw or len(raw) < 64:
        return None
    w, h = (int(v) for v in np.frombuffer(raw[:8], dtype="<u4"))
    if not (100 <= w <= 8000 and 100 <= h <= 8000):
        return None
    need = w * h * 4
    head = len(raw) - need
    if head not in (12, 16):
        return None
    rgba = np.frombuffer(raw, dtype=np.uint8, count=need, offset=head).reshape(h, w, 4)
    return cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGR)


def make_frame(raw):
    h, w = raw.shape[:2]
    rotated = (h > w) if SCREEN_ROTATED == "auto" else bool(SCREEN_ROTATED)
    if rotated:
        vh = min(h, VIEW_HEIGHT or int(h * 1210 / 1280))
        land = np.rot90(raw[:vh], 1).copy()        # หมุนทวนเข็มคืนเป็นแนวนอน
    else:
        land = raw
    return Frame(land, (h, w), rotated)


class Device:
    def __init__(self, dry=False):
        self.dry = dry
        self.last = None
        self.moved_t = 0.0        # fix85: เวลาที่ตัวละครเดินล่าสุด (ให้ยามรู้ว่าพิกัดอาจเปลี่ยน ไม่ต้องอ่านพิกัดซ้ำตอนยืนนิ่ง)

    def sh(self, cmd, binary=False, timeout=25):
        if self.dry:
            log(f"[dry] {cmd}")
            return b"" if binary else ""
        check_stop()
        p = subprocess.Popen(SHELL_PREFIX + [cmd], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, start_new_session=True)
        out = {}
        th = threading.Thread(target=lambda: out.update(r=p.communicate()), daemon=True)
        th.start()
        t0 = time.time()
        while th.is_alive():
            if stop_requested() or time.time() - t0 > timeout:
                try:
                    p.kill()
                except Exception:
                    pass
                th.join(1.0)
                check_stop()
                raise subprocess.TimeoutExpired(cmd, timeout)
            th.join(0.05)
        stdout = out.get("r", (b"", b""))[0] or b""
        return stdout if binary else stdout.decode("utf-8", "ignore")

    def root_ok(self):
        out = self.sh("id")
        return "uid=0" in out, out.strip()

    def _grab_raw(self):
        """screencap ดิบ (ไม่บีบ PNG บนเครื่อง เร็วกว่า) -> ภาพ BGR หรือ None ถ้าเครื่องนี้ไม่รองรับ"""
        raw = self.sh("screencap", binary=True)
        return parse_raw_screencap(raw)

    def grab(self):
        img = None
        if FAST_GRAB and not getattr(self, "_raw_bad", False):
            try:
                img = self._grab_raw()
            except subprocess.TimeoutExpired:
                raise
            if img is None:
                self._raw_bad = True                  # ครั้งแรกอ่านไม่ได้ = กลับไปใช้ PNG ตลอด
                log("[จับภาพ] screencap ดิบใช้ไม่ได้ -> ใช้ PNG")
        if img is None:
            raw = self.sh("screencap -p", binary=True)
            arr = np.frombuffer(raw, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR) if arr.size else None
        if img is not None:
            self.last = make_frame(img)
        return self.last

    # ---- แตะ / กดค้าง
    def tap(self, xl, yl):
        x, y = self.last.to_touch(xl, yl)
        log(f"  แตะ ({int(xl)},{int(yl)}) -> touch ({x},{y})")
        self.sh(f"input tap {x} {y}")

    def hold(self, xl, yl, ms):
        x, y = self.last.to_touch(xl, yl)
        if TOUCH_BACKEND["hold"] == "sendevent":
            self._events([(x, y)], ms)
        else:
            self.sh(f"input swipe {x} {y} {x} {y} {int(ms)}", timeout=ms / 1000 + 12)

    def burst(self, xl, yl, n, gap=BURST_GAP, press_ms=BURST_PRESS_MS):
        """แตะรัว n ครั้งในคำสั่งเดียว (ตีต่อเนื่อง ไม่เสียเวลาเรียกเครื่องทีละครั้ง)"""
        x, y = self.last.to_touch(xl, yl)
        if TOUCH_BACKEND["hold"] == "sendevent":
            for _ in range(n):
                self.hold(xl, yl, press_ms)
                nap(gap)
            return
        one = f"input swipe {x} {y} {x} {y} {int(press_ms)}"
        self.sh(f"; sleep {gap}; ".join([one] * n), timeout=n * (press_ms / 1000 + gap) + 12)

    def _swipe(self, p1, p2, ms, backend):
        x1, y1 = self.last.to_touch(*p1)
        x2, y2 = self.last.to_touch(*p2)
        if backend == "sendevent":
            n = max(6, int(ms / 25))
            pts = [(int(x1 + (x2 - x1) * i / n), int(y1 + (y2 - y1) * i / n)) for i in range(n + 1)]
            self._events(pts, ms)
        else:
            self.sh(f"input swipe {x1} {y1} {x2} {y2} {int(ms)}", timeout=ms / 1000 + 12)

    def joystick(self, dx, dy, ms):
        """ดันจอยไปทิศ (dx,dy) บนภาพแนวนอน (ขึ้น = dy ลบ) นาน ms"""
        n = math.hypot(dx, dy)
        if n < 1e-6:
            return
        ux, uy = dx / n, dy / n
        cx, cy = self.last.A("joy_center")
        r = ANCHORS["joy_radius"] * self.last.sy
        self._swipe((cx + ux * r * 0.45, cy + uy * r * 0.45), (cx + ux * r * 0.85, cy + uy * r * 0.85),
                    ms, TOUCH_BACKEND["joystick"])
        self.moved_t = time.time()
        MOVE_ACC[0] += ms / 1000.0

    def walk_and_turn(self, walk_ms, turn_px, turn_ms):
        """เดินตรงค้าง (จอยดันขึ้น) พร้อมกับลากหมุนกล้อง 1 ครั้งยาวช้าๆ (สองนิ้วพร้อมกัน ผ่าน input swipe สองคำสั่งขนานกัน)
        turn_px = ระยะลากนิ้วบนจอ (บวก = ลากไปทางขวาของจอแนวนอน) ใช้ได้เฉพาะวิธี input (ไม่ใช่ sendevent)"""
        cx, cy = self.last.A("joy_center")
        r = ANCHORS["joy_radius"] * self.last.sy
        jx1, jy1 = self.last.to_touch(cx, cy - r * 0.45)
        jx2, jy2 = self.last.to_touch(cx, cy - r * 0.85)
        sx, sy = self.last.A("camera_start")
        c1 = self.last.to_touch(sx, sy)
        c2 = self.last.to_touch(sx + turn_px, sy)
        cmd = (f"input swipe {jx1} {jy1} {jx2} {jy2} {int(walk_ms)} & "
               f"input swipe {c1[0]} {c1[1]} {c2[0]} {c2[1]} {int(turn_ms)}; wait")
        self.sh(cmd, timeout=max(walk_ms, turn_ms) / 1000 + 12)
        self.moved_t = time.time()
        MOVE_ACC[0] += walk_ms / 1000.0

    def walk_and_turn_interleave(self, walk_ms, turn_px, turn_ms, chunks=8):
        """เดินตรงสลับกับลากกล้องชิ้นเล็กๆ ต่อเนื่อง (ไม่ต้องใช้สองนิ้วพร้อมกัน ใช้ได้กับ input swipe) เดินช่วงละ walk_ms/chunks
        แล้วลากกล้อง turn_px/chunks ใน turn_ms/chunks -> ดูเหมือนเดินไปหมุนไป ไม่มีจังหวะที่นิ้วทับกัน"""
        w, c, t = walk_ms / chunks, turn_px / chunks, turn_ms / chunks
        for _ in range(chunks):
            self.joystick(0, -1, w)
            self.camera_drag(c, 0, t)

    def walk_and_turn_mt(self, walk_ms, turn_px, turn_ms, rng):
        """สองนิ้วจริง (multi-touch) ด้วย sendevent: นิ้วที่ 0 = จอยค้างดันขึ้น, นิ้วที่ 1 = ลากกล้อง ต้องรู้ช่วงพิกัดสัมผัสจาก probe-touch
        rng = {"dev","maxx","maxy"} (ทดลอง: ถ้าเครื่องไม่รองรับ multi-touch แบบ type B จะไม่เห็นกล้องหมุน)"""
        dev = rng["dev"]
        H, W = self.last.raw_shape[0], self.last.raw_shape[1]
        sc = lambda x, y: (int(x * rng["maxx"] / max(1, W - 1)), int(y * rng["maxy"] / max(1, H - 1)))
        cx, cy = self.last.A("joy_center")
        r = ANCHORS["joy_radius"] * self.last.sy
        jx, jy = sc(*self.last.to_touch(cx, cy - r * 0.8))
        sx, sy = self.last.A("camera_start")
        a = sc(*self.last.to_touch(sx, sy))
        b = sc(*self.last.to_touch(sx + turn_px, sy))
        ev = lambda t, c, v: f"sendevent {dev} {t} {c} {v};"
        tid0, tid1 = 3100 + int(time.time()) % 3000, 4100 + int(time.time()) % 3000
        steps = max(8, int(turn_ms / 40))
        dt = turn_ms / 1000.0 / steps
        sc_ = ev(3, 47, 0) + ev(3, 57, tid0) + ev(3, 53, jx) + ev(3, 54, jy)
        sc_ += ev(3, 47, 1) + ev(3, 57, tid1) + ev(3, 53, a[0]) + ev(3, 54, a[1]) + ev(1, 330, 1) + ev(0, 0, 0)
        up = False
        for i in range(1, steps + 1):
            x = int(a[0] + (b[0] - a[0]) * i / steps)
            y = int(a[1] + (b[1] - a[1]) * i / steps)
            sc_ += ev(3, 47, 1) + ev(3, 53, x) + ev(3, 54, y) + ev(0, 0, 0) + f"sleep {dt:.3f};"
            if not up and i * dt * 1000 >= walk_ms:
                sc_ += ev(3, 47, 0) + ev(3, 57, 4294967295) + ev(0, 0, 0)
                up = True
        sc_ += ev(3, 47, 1) + ev(3, 57, 4294967295) + ev(0, 0, 0)            # ยกนิ้วกล้องก่อน (ลากเสร็จ)
        if not up:                                                           # จอยยังค้างอยู่ -> ค้างต่อจนครบเวลาเดินแล้วค่อยปล่อย
            sc_ += f"sleep {max(0.0, (walk_ms - turn_ms) / 1000.0):.3f};" + ev(3, 47, 0) + ev(3, 57, 4294967295) + ev(0, 0, 0)
        sc_ += ev(1, 330, 0) + ev(0, 0, 0)
        self.sh(sc_, timeout=max(walk_ms, turn_ms) / 1000 + 20)
        self.moved_t = time.time()
        MOVE_ACC[0] += walk_ms / 1000.0

    def camera_available(self):
        return TOUCH_BACKEND["camera"] != "none"

    def camera_drag(self, dx_px, dy_px=0, ms=260):
        if not self.camera_available():
            return False
        sx, sy = self.last.A("camera_start")
        alt = getattr(self, "cam_start", None)                   # home2: อยู่บ้านมีปุ่ม "รายการของใกล้ตัว" ทับจุดลากเดิม (937,345) นิ้วโดนปุ่ม กล้องไม่หมุน
        if alt:
            sx, sy = alt[0] * self.last.sx, alt[1] * self.last.sy
        self._swipe((sx, sy), (sx + dx_px, sy + dy_px), ms, TOUCH_BACKEND["camera"])
        return True

    def _events(self, pts, ms):
        """ยิงสัญญาณแตะเข้าอุปกรณ์ตรงๆ ตามลำดับที่ getevent บันทึกจากนิ้วจริง (ทดลอง)"""
        dev = TOUCH_EVENT_DEVICE
        tid = 3000 + int(time.time()) % 5000
        dt = max(0.01, ms / 1000.0 / max(1, len(pts)))
        ev = lambda t, c, v: f"sendevent {dev} {t} {c} {v};"
        s = ""
        for i, (x, y) in enumerate(pts):
            s += ev(3, 57, tid) + ev(3, 53, x) + ev(3, 54, y)
            if i == 0:
                s += ev(1, 330, 1)
            s += ev(0, 2, 0) + ev(0, 0, 0) + f"sleep {dt:.3f};"
        s += ev(3, 57, 4294967295) + ev(0, 2, 0) + ev(1, 330, 0) + ev(0, 0, 0)
        self.sh(s, timeout=ms / 1000 + 25)


# =============================================================================
# มองหาหิน: โปรไฟล์สีตามช่วงเวลา
# =============================================================================
def _rock_pixels(img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(int)
    H, S, V = hsv[:, 0], hsv[:, 1], hsv[:, 2]
    grass = (H >= 33) & (H <= 95) & (S > 70)
    tan = (H >= 3) & (H <= 28) & (S > 70) & (V > 90)
    return hsv[~grass & ~tan]


def _hue_ranges(h, min_frac=0.015, pad=6):
    hist = np.bincount(h, minlength=180).astype(float)
    ext = np.concatenate([hist[-4:], hist, hist[:4]])
    sm = np.convolve(ext, np.ones(5) / 5.0, mode="same")[4:-4]
    on = sm >= min_frac * hist.sum()
    rng, i = [], 0
    while i < 180:
        if on[i]:
            j = i
            while j + 1 < 180 and on[j + 1]:
                j += 1
            rng.append([max(0, i - pad), min(179, j + pad)])
            i = j + 1
        else:
            i += 1
    merged = []
    for r in sorted(rng):
        if merged and r[0] <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], r[1])
        else:
            merged.append(r)
    return merged


def build_profiles(verbose=True):
    """สร้างโปรไฟล์สีหินจากรูปใน templates/rocks/<ช่วงเวลา>/ (ตัดภาพหินเป็นหลัก ขอบมีหญ้านิดหน่อยได้)"""
    profiles = {}
    for p in PERIODS:
        files = sorted(glob.glob(os.path.join(TEMPLATE_DIR, "rocks", p, "*.*")))
        pix = [_rock_pixels(im) for im in (cv2.imread(f) for f in files) if im is not None]
        if not pix:
            if p in DEFAULT_PROFILES:
                profiles[p] = DEFAULT_PROFILES[p]
            continue
        a = np.vstack(pix)
        s_lo, s_hi = np.percentile(a[:, 1], [2, 97])
        v_lo, v_hi = np.percentile(a[:, 2], [2, 97])
        prof = {"s": [int(max(0, s_lo - 12)), int(min(255, s_hi + 14))],
                "v": [int(max(ROCK_V_FLOOR, v_lo - 12)), int(min(255, v_hi + 18))],
                "images": len(files)}
        if float((a[:, 1] < 35).mean()) > 0.4:
            prof["any_hue"] = True
        else:
            prof["hue"] = _hue_ranges(a[a[:, 1] >= 35, 0])
        profiles[p] = prof
        if verbose:
            log(f"โปรไฟล์ {p}: {len(files)} รูป -> {json.dumps({k: v for k, v in prof.items() if k != 'images'})}")
    return profiles or dict(DEFAULT_PROFILES)


LIGHT_REF = {"day": 135.0, "dawn": 90.0, "night": 75.0}   # ความสว่างพื้นหญ้าเฉลี่ย (ช่องสีสว่างสุด) ที่โปรไฟล์ของแต่ละช่วงสร้างมา
LIGHT_GAIN_CLAMP = (0.8, 1.25)                              # ขยับเกณฑ์ความสว่างตามแสงฉากได้ไม่เกินนี้


def scene_light(img):
    """ความสว่างพื้นหญ้ารอบตัวละคร (ช่องสีสว่างสุดเฉลี่ย) ใช้ปรับเกณฑ์สีหินตามแสงจริงของเฟรม (แสงเปลี่ยนต่อเนื่อง ไม่ใช่ 3 ระดับ)"""
    h, w = img.shape[:2]
    reg = np.concatenate([img[int(h * .50):int(h * .62), int(w * .30):int(w * .45)].reshape(-1, 3),
                          img[int(h * .50):int(h * .62), int(w * .58):int(w * .78)].reshape(-1, 3)])
    return float(reg.max(1).mean())


def light_gain(name, light):
    ref = LIGHT_REF.get(name)
    if not ref or light < 35:                      # จอดำ/โหลด: ไม่ปรับ
        return 1.0
    return max(LIGHT_GAIN_CLAMP[0], min(LIGHT_GAIN_CLAMP[1], light / ref))


def rock_mask(img, names, profiles, adapt=True):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    H, S, V = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    out = np.zeros(H.shape, np.uint8)
    light = scene_light(img) if adapt else 0.0
    for n in names:
        p = profiles.get(n)
        if not p:
            continue
        hm = np.ones(H.shape, bool) if p.get("any_hue") else np.zeros(H.shape, bool)
        if not p.get("any_hue"):
            for h0, h1 in p["hue"]:
                hm |= (H >= h0) & (H <= h1)
        g = light_gain(n, light) if adapt else 1.0
        v0, v1 = p["v"][0] * g, p["v"][1] * g          # แสงสว่าง/มืดกว่าปกติ -> เลื่อนช่วงความสว่างตาม
        m = hm & (S >= p["s"][0]) & (S <= p["s"][1]) & (V >= v0) & (V <= v1)
        out |= m.astype(np.uint8) * 255
    return out


def ore_stats(px):
    """px = พิกเซล HSV (N,3) ของก้อน -> สถิติสีที่ใช้ตัดสินว่าเป็นแร่จริงไหม"""
    H, S, V = px[:, 0].astype(np.int16), px[:, 1].astype(np.int16), px[:, 2].astype(np.int16)
    n = float(max(1, len(H)))
    return {"mS": float(S.mean()), "mV": float(V.mean()),
            "blue": float(((H >= 98) & (H <= 125) & (S >= 80)).sum()) / n,
            "tan": float(((H >= 5) & (H <= 30) & (S >= 60)).sum()) / n,
            "green": float(((H >= 33) & (H <= 90) & (S >= 60)).sum()) / n,
            "purp": float((((H >= 125) & (H <= 179)) | (H <= 4)).sum()) / n,
            "mix": float(((S < 35) | (H >= 125) | (H <= 4)).sum()) / n}


def ore_color_ok(names, st):
    """สีแกนก้อนตรงกับแร่จริงของ 'ช่วงเวลาใดช่วงหนึ่ง' ในรายการ names"""
    for n in names:
        g = ORE_COLOR.get(n)
        if not g:
            continue
        if n == "night":
            ok = st["blue"] >= g["blue"] and st["mS"] >= g["mS"] and st["mV"] <= g["mV"]
        elif n == "dawn":
            ok = st["purp"] >= g["purp"] and st["tan"] <= g["tan"] and st["mS"] >= g["mS"] and st["mV"] <= g["mV"]
        else:
            ok = st["mV"] <= g["mV"] and st["green"] <= g["green"] and st["tan"] <= g["tan"] and st["mix"] >= g["mix"]
        if ok:
            return True
    return False


def ore_blob_ok(fr, hsv, lab, i, bbox, names):
    """ก้อนสีหินก้อนนี้ 'หน้าตาเหมือนแร่จริง' ไหม -> (ผ่าน?, เหตุผลที่ตัด)
    ขนาดต้องไม่ใหญ่เกินตำแหน่ง / รูปทรงทึบ / สีแกนตรงแร่ช่วงนั้น"""
    x, y, w, h = bbox
    if ORE_SIZE_GATE and not _ORE_TILT[0]:
        lim = max(ORE_SIZE_MIN, ORE_SIZE_A * ((y + h) / fr.sy) - ORE_SIZE_B)
        if max(w / fr.sx, h / fr.sy) > lim:
            return False, "ขนาดใหญ่เกินตำแหน่ง"
    if ORE_GRASS_MIN > 0 and (y + h) < 540 * fr.sy:
        by0, by1 = min(fr.h - 1, y + h - 3), min(fr.h, y + h + int(14 * fr.sy))
        bx0, bx1 = max(0, x - int(10 * fr.sx)), min(fr.w, x + w + int(10 * fr.sx))
        if by1 > by0 and bx1 > bx0:
            r = hsv[by0:by1, bx0:bx1].reshape(-1, 3)
            gb = float(((r[:, 0] >= 33) & (r[:, 0] <= 95) & (r[:, 1] >= 60)).mean())
            if gb < ORE_GRASS_MIN:
                return False, "ใต้ฐานไม่มีหญ้า"
    comp = (lab[y:y + h, x:x + w] == i).astype(np.uint8)
    cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return False, "ไม่มีรูปทรง"
    c = max(cnts, key=cv2.contourArea)
    a = cv2.contourArea(c)
    if a / max(1.0, cv2.contourArea(cv2.convexHull(c))) < ORE_SOLID_MIN:
        return False, "รูปทรงโปร่ง"
    if a / float(max(1, w * h)) < ORE_FILL_MIN:
        return False, "ไม่เต็มกรอบ"
    px = hsv[y:y + h, x:x + w][comp > 0]
    if px.shape[0] < 30:
        return False, "เล็กเกิน"
    if not ore_color_ok(names, ore_stats(px)):
        return False, "สีไม่ใช่แร่"
    return True, ""


def rock_rank(r):
    """คะแนนเลือกหินล็อก (ต่ำ=ดี): เลือก "ใกล้ตัวละครที่สุด" เสมอ (ระยะบนพื้นโดยประมาณ gdist)
    ไม่เอาขนาดหินมาชั่ง (ของเดิมให้หินใหญ่ไกลชนะก้อนเล็กที่ใกล้กว่า) ขนาดใช้ตัดสินแค่ตอนระยะเท่ากันเป๊ะ"""
    return float(r.get("gdist", r["dist"])) - min(9.0, float(r.get("area", 0)) / 10000.0)


def find_rocks(fr, names, profiles):
    """-> (รายการหินเรียงใกล้->ไกล, มาสก์) แต่ละก้อน {'base','bbox','area','dist'}"""
    m0 = rock_mask(fr.img, names, profiles)
    GATE_LAST.clear()
    rocks, m = _find_rocks(fr, names, m0.copy(), list(UI_EXCLUDE) + [CHAR_EXCLUDE])
    more, _ = _find_rocks(fr, names, m0, HUD_TIGHT)
    for r in more:
        x, y, w, h = r["bbox"]
        if all(x + w < q["bbox"][0] or x > q["bbox"][0] + q["bbox"][2] or y + h < q["bbox"][1] or y > q["bbox"][1] + q["bbox"][3] for q in rocks):
            rocks.append(r)
    rocks.sort(key=rock_rank)
    return rocks, m


def _find_rocks(fr, names, m, exclude):
    for b in exclude:
        x1, y1, x2, y2 = fr.box(b)
        m[max(0, y1):y2, max(0, x1):x2] = 0
    k = max(3, int(5 * fr.sy))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    feet = fr.A("char_feet")
    hsv_all = None
    rocks = []
    for i in range(1, n):
        x, y, w, h, a = [int(v) for v in st[i]]
        if a < 260 * fr.sx * fr.sy or a > 90000 * fr.sx * fr.sy:
            continue
        if w > 300 * fr.sx or a > 42000 * fr.sx * fr.sy:         # กำแพง/ฐานบ้านหินยาว (กว้าง 370-515px) ไม่ใช่แร่ (แร่จริงกว้างไม่เกิน ~250px)
            continue
        if h < 0.45 * w or h > 2.0 * w:                 # หินสูงพอๆ กับกว้าง (ตัดลำต้น/เสา)
            continue
        if (x <= 1 or x + w >= fr.w - 1) and w < 70 * fr.sx:
            continue
        if a / float(w * h) < 0.28:
            continue
        if hsv_all is None:
            hsv_all = cv2.cvtColor(fr.img, cv2.COLOR_BGR2HSV)
        px = hsv_all[y:y + h, x:x + w][lab[y:y + h, x:x + w] == i]
        if px.size and float(px[:, 1].mean()) > ROCK_MAX_SAT and float(px[:, 2].mean()) > ROCK_MAX_VAL:
            continue                                    # สว่าง+สีอิ่มตัว = ลำต้นปาล์มลายขาว/ทราย ไม่ใช่หินเทาเข้ม
        if px.size:                                     # ก้อนหินใหญ่สีส้ม/แทน (หินทราย ไม่ใช่แร่): H~13-16 S~100 V~120
            mh, ms, mv = [float(px[:, c].mean()) for c in range(3)]
            if 5 <= mh <= 45 and ms >= 70 and mv >= 85:      # สีทราย/น้ำตาลอมเหลือง (แร่จริงเทา-น้ำเงิน H>=50 หรือ S<70)
                continue
        base = (x + w // 2, y + h)
        if base[1] < ROCK_MIN_Y * fr.sy:
            continue
        if x + w > 925 * fr.sx and abs(y - int(HUD_ROW_Y * fr.sy)) <= 4:      # hud1: ถูกแถวปุ่มขวาบนตัดหัว = แยกลำต้นไม้ (ตรงดิ่ง) ออกจากแร่ (ฐานบานออก)
            c_ = lab[y:y + h, x:x + w] == i
            top_, bot_ = c_[:max(2, h // 6)].sum(1).mean(), c_[h // 2:].sum(1).max()
            if w < 1.05 * h or w < 60 * fr.sx or h < 28 * fr.sy or top_ > 0.8 * bot_:
                GATE_LAST["ต้นไม้หลังปุ่ม"] = GATE_LAST.get("ต้นไม้หลังปุ่ม", 0) + 1
                continue
        if CHAR_NEAR_SMALL and w < CHAR_NEAR_SMALL * fr.sx and h < CHAR_NEAR_SMALL * fr.sy and base[1] >= 340 * fr.sy:
            zx1, zy1, zx2, zy2 = fr.box(CHAR_NEAR_ZONE)
            if zx1 <= x + w / 2.0 <= zx2 and zy1 <= base[1] <= zy2:
                GATE_LAST["ติดตัวละคร"] = GATE_LAST.get("ติดตัวละคร", 0) + 1
                continue
        if ORE_GATE:
            if hsv_all is None:
                hsv_all = cv2.cvtColor(fr.img, cv2.COLOR_BGR2HSV)
            ok_, why_ = ore_blob_ok(fr, hsv_all, lab, i, (x, y, w, h), names)
            if not ok_:
                GATE_LAST[why_] = GATE_LAST.get(why_, 0) + 1
                continue
        dx, dy = base[0] - feet[0], base[1] - feet[1]
        gd = float(math.hypot(dx, dy * ROCK_DY_WEIGHT))        # ระยะบนพื้นโดยประมาณ (ถ่วงแนวตั้ง)
        rocks.append({"base": base, "bbox": (x, y, w, h), "area": a,
                      "dist": float(math.hypot(dx, dy)), "gdist": gd, "gref": gd / max(0.01, fr.sy)})
    rocks.sort(key=rock_rank)
    return rocks, m


def find_rocks_adaptive(fr, names, profiles):
    """-> (หินเรียงใกล้->ไกล, มาสก์, โปรไฟล์ที่ใช้)
    fix79: ใช้โปรไฟล์ตามนาฬิกาเกมเท่านั้น ไม่เจอแล้วแสงฉากเป็น dawn จริงถึงลอง dawn เพิ่ม"""
    # fix79: ใช้โปรไฟล์ตามนาฬิกาเท่านั้น (เดิมเอาโทนจากแสงฉากมาลองก่อน/เติมให้ -> กลางวันโดนใส่โปรไฟล์ night แล้วจับอาวุธเรืองแสง/กระจกบ้านเป็นหิน)
    # เสริม dawn ให้เฉพาะตอนแสงฉากเป็น dawn จริงและนาฬิกาไม่ได้บอก dawn มา
    names = list(names)
    rocks, m = find_rocks(fr, names, profiles)
    if not rocks:
        vis = visual_period(fr.img)
        if vis in ("dawn", "night") and vis not in names:
            # fix83: ไม่เจอแร่เลยตามโปรไฟล์ของนาฬิกา แต่แสงฉากมืดจริง (ฝน/เย็น/ฟ้าครึ้ม ตอนนาฬิกายังบอกกลางวัน สีแร่เป็นโทนกลางคืน H~107 S~155 V~85)
            # -> ลองโปรไฟล์ตามแสงฉาก (เฉพาะตอนไม่เจอแร่เลย; ตัวกรองสีแร่ของโปรไฟล์นั้นยังใช้เหมือนเดิม จึงไม่หลงไปจับแสงอาวุธ/ฐานบ้าน)
            r2, m2 = find_rocks(fr, [vis], profiles)
            if r2:
                return r2, m2, [vis]
    return rocks, m, names


# =============================================================================
# นาฬิกาในเกม -> ช่วงเวลา -> โปรไฟล์
# =============================================================================
def fmt_min(m):
    return f"{int(m) // 60:02d}:{int(m) % 60:02d}"


def minutes_to_period(m):
    m = int(m) % DAY_MIN
    for name, (a, b) in PERIODS.items():
        if (a <= m < b) if a <= b else (m >= a or m < b):
            return name
    return "day"


def profiles_for(m):
    """ใกล้รอยต่อของช่วง ใช้โทนม่วง 'dawn' ร่วมด้วย"""
    m = int(m) % DAY_MIN
    names = [minutes_to_period(m)]
    for bnd in [a for a, _ in PERIODS.values()] + [b for _, b in PERIODS.values()]:
        if min((m - bnd) % DAY_MIN, (bnd - m) % DAY_MIN) <= TWILIGHT_BLEND_MIN and "dawn" not in names:
            names.append("dawn")
    return names


def light_ok(best, img):
    """เวลาที่อ่านได้สอดคล้องกับความสว่างของฉากไหม (ตอนเช้า OCR มักเพี้ยน): ตรงกัน หรือฉากเป็น dawn (รอยต่อ) = ผ่าน"""
    v = visual_period(img)
    return v in profiles_for(best) or v == "dawn" or minutes_to_period(best) == "dawn"


def visual_period(img):
    """เดาช่วงเวลาจากแสงพื้นหญ้าหน้าตัวละคร (ทดสอบกับภาพจริง 30 ภาพ) -> day | dawn(รวมค่ำ) | night"""
    h, w = img.shape[:2]
    reg = np.concatenate([img[int(h * .50):int(h * .62), int(w * .30):int(w * .45)].reshape(-1, 3),
                          img[int(h * .50):int(h * .62), int(w * .58):int(w * .78)].reshape(-1, 3)])
    b, g, r = [float(x) for x in reg.mean(0)]
    if r - b < 12:
        return "night"
    return "day" if max(b, g, r) >= 112 else "dawn"


# =============================================================================
# OCR ที่ไม่ขึ้นกับพื้นหลัง: white top-hat (เก็บเฉพาะ "เส้นขาวบางๆ" ตัดท้องฟ้า/เมฆ/พื้นหลังสว่างทิ้ง)
# =============================================================================
_LAST_LAYOUT = [None]


def layouts_to_try():
    order = ["A", "B", "C"] if LAYOUT == "auto" else [LAYOUT]
    if _LAST_LAYOUT[0] in order:
        order.remove(_LAST_LAYOUT[0])
        order.insert(0, _LAST_LAYOUT[0])
    return order


def tophat_mask(roi, sc=4, ks=17, blur=True):
    """-> ภาพขาวดำ (ตัวหนังสือ=ขาว) ขยาย sc เท่า"""
    g = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    gb = cv2.resize(g, None, fx=sc, fy=sc, interpolation=cv2.INTER_CUBIC)
    k = int(ks * sc / 6) | 1
    th = cv2.morphologyEx(gb, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    if blur:
        th = cv2.GaussianBlur(th, (3, 3), 0)
    _, b = cv2.threshold(th, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return b


def tess(img_black_on_white, whitelist, psm=7):
    if not HAS_TESS:
        return ""
    v = cv2.copyMakeBorder(img_black_on_white, 25, 25, 25, 25, cv2.BORDER_CONSTANT, value=255)
    try:
        return pytesseract.image_to_string(v, config=f"--psm {psm} -c tessedit_char_whitelist={whitelist}").strip()
    except Exception:
        return ""


def segment_glyphs(mask):
    """แยกตัวอักษรตามคอลัมน์ -> [[x0,x1,y0,y1],...] ตัดจุด/ลูกน้ำ (เตี้ย) ทิ้ง"""
    H, W = mask.shape
    col = (mask > 0).sum(axis=0)
    runs, x = [], 0
    while x < W:
        if col[x] > 0:
            x0 = x
            while x < W and col[x] > 0:
                x += 1
            runs.append([x0, x])
        else:
            x += 1
    out = []
    for x0, x1 in runs:
        ys = np.where(mask[:, x0:x1].any(axis=1))[0]
        if len(ys):
            out.append([x0, x1, int(ys.min()), int(ys.max()) + 1])
    if not out:
        return []
    hmax = max(o[3] - o[2] for o in out)
    keep = [o for o in out if (o[3] - o[2]) >= 0.62 * hmax and (o[1] - o[0]) >= 0.10 * hmax]
    res = []
    for x0, x1, y0, y1 in keep:
        w, h = x1 - x0, y1 - y0
        if w > 1.15 * h:                      # ตัวเลขสองตัวติดกัน -> ตัดตรงจุดที่บางสุดกลางๆ
            seg = (mask[:, x0:x1] > 0).sum(axis=0).astype(float)
            lo, hi = int(0.35 * w), int(0.65 * w)
            cut = x0 + lo + int(np.argmin(seg[lo:hi]))
            res += [[x0, cut, y0, y1], [cut, x1, y0, y1]]
        else:
            res.append([x0, x1, y0, y1])
    return res


def read_digits_by_glyph(roi, kernels=(15, 17, 21)):
    """อ่านทีละตัวเลข (tesseract psm 10) หลายขนาดเคอร์เนล แล้วโหวตรายหลัก -> (x, y) หรือ None
    ใช้เมื่อแบ่งได้ 9 ตัวพอดี (xxxx,yyyyy) ตำแหน่งลูกน้ำ = ช่องว่างกว้างสุด"""
    votes, boxes_ref = None, None
    for ks in kernels:
        m = tophat_mask(roi, 4, ks)
        gl = segment_glyphs(m)
        if len(gl) > 9:
            gl = gl[-9:]                  # เลย์เอาต์ B มีไอคอน/เลขเกาะนำหน้า เอา 9 ตัวท้าย
        if len(gl) != 9:
            continue
        if votes is None:
            votes = [Counter() for _ in gl]
            gaps = [gl[i + 1][0] - gl[i][1] for i in range(8)]
            boxes_ref = int(np.argmax(gaps)) + 1
        for i, (x0, x1, y0, y1) in enumerate(gl):
            g = 255 - m[max(0, y0 - 2):y1 + 2, max(0, x0 - 2):x1 + 2]
            t = tess(g, "0123456789", psm=10)
            if t[:1].isdigit():
                votes[i][t[0]] += 1
    if votes is None or any(not v for v in votes):
        return None
    d = "".join(v.most_common(1)[0][0] for v in votes)
    k = boxes_ref
    if not (3 <= k <= 5):
        k = 4
    xy = int(d[:k]), int(d[k:])
    return xy if (xy[0] >= 1000 and xy[1] >= 1000) else None      # พิกัดจริงของแผนที่นี้เป็นเลข 4-5 หลักทั้งคู่ (กันอ่านผิดโซน)


class ClockReader:
    """อ่านเวลาในเกม: OCR หลายแบบ+โหวต -> กรองความสมเหตุสมผล -> เดินนาฬิกาเองด้วยอัตราที่วัดได้ -> สำรอง: ดูแสงฉาก"""

    def __init__(self):
        self.last_min = self.last_real = None
        self.pairs, self.rate, self.unwrapped = [], None, 0.0
        self.source, self._t = "none", 0.0
        self.override = None

    @staticmethod
    def _variants(roi):
        """สร้างภาพให้ tesseract ทีละแบบ (top-hat ก่อน ทนพื้นหลังท้องฟ้า แล้วค่อยแบบเดิมสำหรับพื้นหลังเข้ม)"""
        for ks in (17, 13, 21):
            for bl in (True, False):
                yield 255 - tophat_mask(roi, 5, ks, bl)
        g = cv2.resize(cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY), None, fx=6, fy=6, interpolation=cv2.INTER_CUBIC)
        _, o = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        a = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 41, -8)
        yield 255 - o
        yield o
        yield 255 - a

    def _ocr(self, fr):
        if not HAS_TESS:
            return []
        out = []
        for lay in layouts_to_try():
            roi = fr.crop(LAYOUT_ROI[lay]["clock"])
            if roi.size == 0:
                continue
            got = []
            for v in self._variants(roi):
                d = "".join(c for c in tess(v, "0123456789:") if c.isdigit())
                if len(d) == 4 and int(d[:2]) < 24 and int(d[2:]) < 60:
                    got.append(int(d[:2]) * 60 + int(d[2:]))
                    if Counter(got).most_common(1)[0][1] >= 3:
                        break
            if got and Counter(got).most_common(1)[0][1] >= 2:
                _LAST_LAYOUT[0] = lay
                return got
            out += got
        return out

    def _consistent(self, cand, now):
        if self.last_min is None:
            return False
        start, width = ((self.last_min + self.rate * (now - self.last_real)) % DAY_MIN, 25.0) if self.rate \
            else (self.last_min, 180.0)
        return (cand - start) % DAY_MIN <= width or (start - cand) % DAY_MIN <= 6

    def _accept(self, minutes, now):
        if self.last_min is not None:
            delta = (minutes - self.last_min) % DAY_MIN
            if delta > DAY_MIN / 2:                    # ถอยหลัง = อ่านเพี้ยน
                return
            self.unwrapped += delta
        self.last_min, self.last_real = minutes, now
        self.pairs = (self.pairs + [(now, self.unwrapped)])[-12:]
        old = [p for p in self.pairs if now - p[0] >= 25]
        if old and now > old[0][0] and self.unwrapped > old[0][1]:
            self.rate = (self.unwrapped - old[0][1]) / (now - old[0][0])

    def update(self, fr, force=False):
        now = time.time()
        if not force and now - self._t < CLOCK_READ_INTERVAL:
            return
        self._t = now
        cands = self._ocr(fr)
        if not cands:
            return
        best, n = Counter(cands).most_common(1)[0]
        if n < 4 and not light_ok(best, fr.img) and not (self.last_min is not None and self._consistent(best, now) and n >= 3):
            log(f"[เวลา] อ่านได้ {fmt_min(best)} แต่ไม่ตรงกับความสว่างฉาก ({visual_period(fr.img)}) -> ไม่เชื่อ")
            return
        if n >= 2 and (self.last_min is None or self._consistent(best, now) or n >= 3):
            self._accept(best, now)
            self.source = "ocr"
        elif n == 1:
            if self.last_min is not None:
                ok = [c for c in set(cands) if self._consistent(c, now)]
                if ok:
                    self._accept(ok[0], now)
                    self.source = "ocr?"
            elif visual_period(fr.img) in profiles_for(best):     # ครั้งแรก: เชื่อเมื่อตรงกับแสงฉาก
                self._accept(best, now)
                self.source = "ocr?"

    def now_minutes(self):
        if self.last_min is None:
            return None
        if self.rate:
            return (self.last_min + self.rate * (time.time() - self.last_real)) % DAY_MIN
        return self.last_min

    def current(self, fr):
        """-> (โปรไฟล์ที่ใช้, ช่วงหลัก, ข้อความเวลา, แหล่งที่มา)"""
        if self.override:
            return [self.override], self.override, "--:--", "override"
        self.update(fr)
        m = self.now_minutes()
        if m is not None:
            # fix79: เชื่อนาฬิกาเกมอย่างเดียว (เดิมเอาโทนแสงฉากมาเติม/ทับ -> กลางวันโดนอ่านเป็น night เพราะเงา แล้วจับอาวุธเรืองแสง/กระจกบ้านเป็นหิน)
            return profiles_for(m), minutes_to_period(m), fmt_min(m), self.source
        if CLOCK_FALLBACK_VISUAL:
            p = visual_period(fr.img)
            return ([p, "dawn"] if p != "dawn" else ["dawn"]), p, "--:--", "visual"
        return ["day"], "day", "--:--", "default"


# =============================================================================
# ตัวตรวจ UI (สี/รูปทรง ไม่พึ่งแสงกลางวัน-กลางคืน)
# =============================================================================
CYAN = ((82, 90, 170), (102, 255, 255))                # เส้นฟ้าใต้แถบเป้าหมาย
RED_LO, RED_HI = ((0, 110, 130), (9, 255, 255)), ((171, 110, 130), (179, 255, 255))
GREEN_BTN = ((40, 70, 120), (88, 255, 235))            # Pick All / Fix
YELLOW_BTN = ((15, 130, 170), (32, 255, 255))          # Equip Now


def hsv_range(img, lo, hi):
    return cv2.inRange(cv2.cvtColor(img, cv2.COLOR_BGR2HSV), np.array(lo, np.uint8), np.array(hi, np.uint8))


def largest_blob(mask, min_area=50, min_aspect=0.0, max_aspect=1e9, min_fill=0.0):
    n, _, st, cen = cv2.connectedComponentsWithStats(mask, connectivity=8)
    best = None
    for i in range(1, n):
        x, y, w, h, a = [int(v) for v in st[i]]
        if a < min_area or not (min_aspect <= w / float(max(1, h)) <= max_aspect) or a / float(w * h) < min_fill:
            continue
        if best is None or a > best[4]:
            best = (x + w // 2, y + h // 2, w, h, a)
    return best


def frame_diff(a, b):
    """ค่าต่างเฉลี่ยของสองเฟรม ใช้ตรวจว่าเดินแล้ว 'ติด' หรือไม่"""
    if a is None or b is None or a.shape != b.shape:
        return 99.0
    sa = cv2.resize(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), (160, 90)).astype(np.int16)
    sb = cv2.resize(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), (160, 90)).astype(np.int16)
    return float(np.mean(np.abs(sa - sb)))


def find_button(fr, kind, roi, min_area_ref, min_aspect=1.8, max_aspect=6.0):
    x1, y1, x2, y2 = fr.box(roi)
    x1, y1 = max(0, x1), max(0, y1)
    sub = fr.img[y1:y2, x1:x2]
    m = cv2.morphologyEx(hsv_range(sub, *(GREEN_BTN if kind == "green" else YELLOW_BTN)),
                         cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    b = largest_blob(m, min_area_ref * fr.sx * fr.sy, min_aspect, max_aspect, 0.6)
    return (x1 + b[0], y1 + b[1]) if b else None


def _runs_longest(m):
    """ช่วง True ต่อเนื่องยาวสุดของเวกเตอร์ -> (ความยาว, เริ่ม, จบ)"""
    best, i, n = (0, 0, 0), 0, len(m)
    while i < n:
        if m[i]:
            j = i
            while j + 1 < n and m[j + 1]:
                j += 1
            if j - i + 1 > best[0]:
                best = (j - i + 1, i, j)
            i = j + 1
        else:
            i += 1
    return best


HP_FROM_LEFT = False                                             # crystal13: นับเลือดเฉพาะสีแดงที่ต่อเนื่องจากซ้าย (ลูกศรแดงข้างแร่ทับปลายขวาของแถบได้)
HP_LEFT_RUN = False                    # bar1: นับเลือดเฉพาะแดงที่ต่อจากขอบซ้าย ไม่เปลี่ยนเกณฑ์สี (28 ธ.ค. 11:13 ไก่แดงหลังแถบว่าง อ่านเป็น 72% ตีเสียเปล่า ~40 วิ แร่หาย)


def _left_run(cols, width):
    """ตัดคอลัมน์แดงที่ไม่ต่อจากขอบซ้ายทิ้ง (ยอมขาดช่วงได้ 5% ของแถบ)"""
    gap, last, n = max(4, int(0.05 * width)), 0, 0
    for c in cols:
        if c - last > gap:
            break
        last, n = c, n + 1
    return cols[:n]


def _white_line_bar(fr, strip, x1, y1, out):
    """แถบเป้าหมายแบบเส้นขาว (เครื่องจริง): ชื่อ -> เส้นขาวบางยาว ~310px -> แถบเลือดแดงใต้เส้น"""
    hsv = cv2.cvtColor(strip, cv2.COLOR_BGR2HSV)
    S, V, H = hsv[..., 1], hsv[..., 2], hsv[..., 0]
    white = (S < 60) & (V > 200)
    red = (((H <= 9) | (H >= 171)) & (S > 110) & (V > 130))
    if HP_FROM_LEFT:                                     # crystal20: พื้นทรายแดงตอนเย็นหลังแถบว่าง (hue 4-9 มืด) ไม่ใช่เลือด / เลือดจริงชมพู hue 168-2 หรือสว่างกว่า
        red = (((H >= 168) | (H <= 2)) & (S > 100) & (V > 130)) | ((H <= 9) & (S > 110) & (V >= 170))
    rows = [(_runs_longest(white[y]), y) for y in range(white.shape[0])]
    lo, hi = 230 * fr.sx, 380 * fr.sx
    good = [(r, y) for r, y in rows if lo <= r[0] <= hi]
    if not good:
        return out
    (n, xa, xb), ly = max(good, key=lambda t: t[0][0])
    thick = sum(1 for r, y in good if abs(y - ly) <= 8)
    if thick > 8:                                       # หนาเกิน = เมฆ/ขอบอย่างอื่น ไม่ใช่เส้นแถบ
        return out
    ya, yb = ly + int(3 * fr.sy), min(strip.shape[0], ly + int(22 * fr.sy))
    if yb <= ya:
        return out
    below_red = red[ya:yb, xa:xb + 1]
    cols = np.where(below_red.sum(axis=0) >= max(2, int(3 * fr.sy)))[0]
    dark = float((V[ya:yb, xa:xb + 1].mean(axis=0) < 140).mean())
    if (HP_FROM_LEFT or HP_LEFT_RUN) and cols.size:
        cols = _left_run(cols, xb - xa + 1)
        dark = 1.0                                       # เจอแดง (ลูกศร) = มีเป้าอยู่ แค่เลือดอาจหมดแล้ว
    if cols.size == 0 and dark < 0.7:
        return out
    hp = (float(cols.max()) + 1.0) / float(xb - xa + 1) if cols.size else 0.0
    out.update(engaged=True, hp=0.0 if hp < 0.03 else min(1.0, hp), x0=x1 + xa, x1=x1 + xb, y=y1 + ly, kind="white")
    return out


_BAR_PREF = ["target_bar2"]


def read_target_bar(fr):
    """ลองตำแหน่งแถบที่เคยเจอก่อน แล้วค่อยลองอีกที่ (HUD เดิมกลางบน / ย้ายมาข้างซ้าย)"""
    names = [_BAR_PREF[0]] + [n for n in ("target_bar", "target_bar2") if n != _BAR_PREF[0]]
    out, best, best_sc = None, None, -1
    for nm in names:
        out = _read_bar_at(fr, nm)
        out["roi"] = nm
        if out["engaged"]:
            # fix84: ฟ้าสว่าง/เมฆขาวทำให้ ROI กลางบนเห็น "เส้นขาว" ปลอม (เลือด 0%) แล้วคืนก่อน -> ไม่เคยดูแถบจริงทางซ้าย -> อ่านชื่อจากที่ผิด = "ไม่ใช่หิน" ทั้งที่ตีแร่โดนแล้ว
            # เลยอ่านทุกตำแหน่งแล้วเลือกอันที่น่าเชื่อสุด: มีเลือดแดง > ไม่มี / เส้นฟ้า > เส้นขาว (เท่ากันเอาตำแหน่งที่เคยเจอก่อน)
            sc = (4 if out["hp"] > 0.02 else 0) + (1 if out["kind"] == "cyan" else 0)      # มีแถบเลือดแดงจริงสำคัญสุด (เส้นฟ้าปลอมจากท้องฟ้าเลือด 0 เสมอ)
            if sc > best_sc:
                best, best_sc = out, sc
    if best is not None:
        _BAR_PREF[0] = best["roi"]
        return best
    return out


def _read_bar_at(fr, roi_name):
    """-> dict(engaged, hp, x0, x1, y)  engaged = แถบเป้าหมายขึ้น (ตีโดนแล้ว), hp = เลือดที่เหลือ 0..1 (0 = หมด)
    หาแถบจากเส้นสีฟ้ายาวๆ ใต้ชื่อ (ชิ้นส่วนที่ต่อเนื่องยาวสุด) แล้ววัดความยาวสีแดงเหนือเส้น"""
    out = {"engaged": False, "hp": 1.0, "x0": 0, "x1": 0, "y": 0, "kind": ""}
    x1, y1, x2, y2 = fr.box(roi_name)
    x1, y1 = max(0, x1), max(0, y1)
    strip = fr.img[y1:y2, x1:x2]
    if strip.size == 0:
        return out
    cy = hsv_range(strip, *CYAN) > 0
    rows = cy.sum(axis=1)
    cand = np.where(rows >= 120 * fr.sx)[0]
    if cand.size == 0:
        return _white_line_bar(fr, strip, x1, y1, out)
    ly = int(cand[np.argmax(rows[cand])])
    line = cy[max(0, ly - 1):ly + 2].any(axis=0)
    best, i = (0, 0), 0                                   # ช่วงต่อเนื่องยาวสุด (ยอมขาดได้ 3px)
    while i < len(line):
        if line[i]:
            j, gap = i, 0
            while j + 1 < len(line) and (line[j + 1] or gap < 3):
                gap = 0 if line[j + 1] else gap + 1
                j += 1
            e = j - gap
            if e - i > best[1] - best[0]:
                best = (i, e)
            i = j + 1
        else:
            i += 1
    xa, xb = best
    if xb - xa < 150 * fr.sx:
        return _white_line_bar(fr, strip, x1, y1, out)       # เส้นฟ้าขาดช่วง (พื้นหลังสว่าง/เมฆ/ต้นไม้บัง) ลองอ่านแบบเส้นขาวแทน
    ya, yb = max(0, ly - int(28 * fr.sy)), max(1, ly - int(2 * fr.sy))
    band = strip[ya:yb, xa:xb + 1]
    red = hsv_range(band, *RED_LO) | hsv_range(band, *RED_HI)
    hit = np.where((red > 0).sum(axis=0) >= max(2, int(3 * fr.sy)))[0]
    hp = (float(hit.max()) + 1.0) / float(xb - xa + 1) if hit.size else 0.0
    out.update(engaged=True, hp=0.0 if hp < 0.03 else min(1.0, hp), x0=x1 + xa, x1=x1 + xb, y=y1 + ly, kind="cyan")
    return out


SWORD_TPL_B64 = {'A': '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', 'B': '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'}   # ต้นแบบปุ่มตี 2 แบบ (ดาบสั้นเลย์เอาต์เก่า / ดาบใหญ่เครื่องล่าสุด)
_SWORD_TPL = []


def _dog2(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    return cv2.GaussianBlur(g, (0, 0), 1.0) - cv2.GaussianBlur(g, (0, 0), 5.0)


def sword_present(fr, thr=0.6):
    """เห็นปุ่มตี (วงกลมมีดาบขาว) ที่ตำแหน่ง ANCHORS['sword'] ไหม -> (เห็น, คะแนน) ทนตอนปุ่มมืดลงระหว่างตี"""
    if not _SWORD_TPL:
        import base64
        for b in SWORD_TPL_B64.values():
            im = cv2.imdecode(np.frombuffer(base64.b64decode(b), np.uint8), cv2.IMREAD_COLOR)
            t = _dog2(im)
            _SWORD_TPL.append((t - t.mean()) / (t.std() + 1e-6))
    cx, cy = fr.A("sword")
    r, pad = int(48 * fr.sy), int(30 * fr.sy)
    win = _dog2(fr.img[max(0, cy - r - pad):cy + r + pad, max(0, cx - r - pad):cx + r + pad])
    best = 0.0
    for t in _SWORD_TPL:
        tt = cv2.resize(t, None, fx=fr.sx, fy=fr.sy, interpolation=cv2.INTER_AREA) if (fr.sx, fr.sy) != (1.0, 1.0) else t
        if tt.shape[0] > win.shape[0] or tt.shape[1] > win.shape[1]:
            continue
        best = max(best, float(cv2.matchTemplate(win, tt.astype(np.float32), cv2.TM_CCOEFF_NORMED).max()))
    return best >= thr, best


_CLIMB_TPL = [None]


CLIMB_TRIES = 8                                                  # climb3: กดปุ่มลงได้กี่ครั้งต่อการปีนหนึ่งครั้ง (~15 วิ)


def climbing(fr, thr=0.6):
    """climb1: ตัวละครปีนต้นไม้/กำแพงอยู่ -> ปุ่มดาบกลายเป็นลูกศรลงสองชั้น (กดแล้วลงมา)"""
    if _CLIMB_TPL[0] is None:
        t = cv2.imread(os.path.join(HOME_ICON_DIR, "climb_down.png"))
        if t is None:
            return False
        _CLIMB_TPL[0] = _dog2(t)
    t = cv2.resize(_CLIMB_TPL[0], None, fx=fr.sx, fy=fr.sy, interpolation=cv2.INTER_AREA)
    cx, cy = fr.A("sword")
    r, pad = int(38 * fr.sy), int(14 * fr.sy)
    win = _dog2(fr.img[max(0, cy - r - pad):cy + r + pad, max(0, cx - r - pad):cx + r + pad])
    if t.shape[0] > win.shape[0] or t.shape[1] > win.shape[1]:
        return False
    return float(cv2.matchTemplate(win, t, cv2.TM_CCOEFF_NORMED).max()) >= thr


NAME_TPL_B64 = {"iron mine": [
    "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",
]}   # ต้นแบบตัวหนังสือชื่อ (ฝังในไฟล์ ไม่ต้องมีโฟลเดอร์ templates)


_NAME_TPL = {}


def _dog(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    return cv2.GaussianBlur(g, (0, 0), 0.8) - cv2.GaussianBlur(g, (0, 0), 3.0)


def name_templates():
    """ภาพต้นแบบตัวหนังสือชื่อเป้าหมาย templates/ui/name_<ชื่อ>_<n>.png (ชื่อขึ้นต้น bad- = ห้ามตี) -> {ชื่อ: [dog]}"""
    if not _NAME_TPL:
        import base64
        for label, lst in NAME_TPL_B64.items():                  # ต้นแบบที่ฝังในไฟล์
            for b64 in lst:
                im = cv2.imdecode(np.frombuffer(base64.b64decode(b64), np.uint8), cv2.IMREAD_COLOR)
                t = _dog(im)
                _NAME_TPL.setdefault(label, []).append((t - t.mean()) / (t.std() + 1e-6))
        files = glob.glob(os.path.join(TEMPLATE_DIR, "ui", "name_*.png")) + glob.glob(os.path.join(ICONS_DIR, "name_*.png"))
        for f in sorted(files):                                  # เพิ่มเองได้: name_<ชื่อ>_<n>.png (ชื่อขึ้นต้น bad- = ห้ามตี)
            im = cv2.imread(f)
            if im is None:
                continue
            label = os.path.basename(f)[5:-4].rsplit("_", 1)[0].replace("_", " ").replace("bad-", "bad ")
            t = _dog(im)
            _NAME_TPL.setdefault(label, []).append((t - t.mean()) / (t.std() + 1e-6))
    return _NAME_TPL


def name_by_template(fr, bar, thr=0.5):
    """จับคู่ภาพตัวหนังสือชื่อกับต้นแบบ (ทนพื้นหลังท้องฟ้า/หญ้า) -> (ชื่อ, คะแนน) หรือ ('', 0)"""
    tpls = name_templates()
    if not tpls or not bar["engaged"]:
        return "", 0.0
    ya, yb = max(0, bar["y"] - int(40 * fr.sy)), min(fr.h, bar["y"] + int(4 * fr.sy))
    xa, xb = max(0, bar["x0"] - int(10 * fr.sx)), min(fr.w, bar["x1"] + int(10 * fr.sx))
    band = _dog(fr.img[ya:yb, xa:xb])
    best = ("", 0.0)
    for label, ts in tpls.items():
        for t in ts:
            for sc in (0.9, 1.0, 1.1):
                tt = cv2.resize(t, None, fx=sc * fr.sx, fy=sc * fr.sy, interpolation=cv2.INTER_AREA)
                if tt.shape[0] > band.shape[0] or tt.shape[1] > band.shape[1]:
                    continue
                v = float(cv2.matchTemplate(band, tt.astype(np.float32), cv2.TM_CCOEFF_NORMED).max())
                if v > best[1]:
                    best = (label, v)
    return (best[0], best[1]) if best[1] >= thr else ("", best[1])


def read_target_name(fr, bar):
    """อ่านชื่อเป้าหมายบนแถบ (ตัวพิมพ์เล็ก): จับคู่ภาพต้นแบบก่อน (แม่นกว่า) แล้ว OCR เสริม"""
    if not bar["engaged"]:
        return ""
    texts = []
    lab, sc = name_by_template(fr, bar)
    if lab:
        texts.append(lab)
    if HAS_TESS:
        ya, yb = max(0, bar["y"] - int(40 * fr.sy)), max(1, bar["y"] - int(1 * fr.sy))
        w = bar["x1"] - bar["x0"]
        roi = fr.img[ya:yb, bar["x0"] + int(w * 0.18):bar["x1"] - int(w * 0.18)]
        if roi.size:
            g = cv2.resize(cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY), None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
            imgs = []
            _, o = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            imgs += [o, 255 - o]
            bg = cv2.GaussianBlur(g, (0, 0), 25)
            d = cv2.normalize(cv2.subtract(g, bg), None, 0, 255, cv2.NORM_MINMAX)
            imgs.append(255 - cv2.threshold(d, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1])
            imgs.append(255 - cv2.createCLAHE(3.0, (2, 2)).apply(g))
            for ks in (13, 17):
                imgs.append(255 - tophat_mask(roi, 4, ks, True))
            for t in imgs:
                t = cv2.copyMakeBorder(t, 15, 15, 15, 15, cv2.BORDER_CONSTANT, value=255)
                try:
                    texts.append(pytesseract.image_to_string(t, config="--psm 7").strip().lower())
                except Exception:
                    pass
    return " | ".join(x for x in texts if x)


def name_verdict(text, period, strict=None):
    """-> 'ore' | 'bad' | 'unknown' ตาม ORE_NAME_KEYWORDS / NAME_BLOCKLIST (เทียบแบบเผื่อ OCR เพี้ยน)"""
    if not text:
        return "unknown"
    words = [w for w in text.replace("|", " ").split() if w]
    segs = [g.lower() for g in text.split("|")]
    n_stone = sum(1 for g in segs if any(difflib.SequenceMatcher(None, "stone", w).ratio() >= 0.8 for w in g.replace("_", " ").split()))
    n_iron = sum(1 for g in segs if any(difflib.SequenceMatcher(None, "iron", w).ratio() >= 0.75 for w in g.replace("_", " ").split()))
    sure = sum(1 for g in segs if any(difflib.SequenceMatcher(None, "stone", w).ratio() >= 0.85 for w in g.replace("_", " ").split()))
    iron_ocr = sum(1 for g in segs if g.strip() != "iron mine" and any(difflib.SequenceMatcher(None, "iron", w).ratio() >= 0.75 for w in g.replace("_", " ").split()))
    if sure >= 2 or (sure >= 1 and iron_ocr == 0):          # ภาพต้นแบบ "iron mine" จับ "mine" ของ Stone Mine ได้ด้วย: อย่านับเป็นเสียงเหล็ก
        return "bad"
    if n_stone and n_stone > n_iron:
        return "bad"                                    # ชื่อ Stone Mine = หินธรรมดา ไม่ใช่แร่ (โหวตตามจำนวนรอบ OCR ที่อ่านได้)
    close = lambda k, thr: k in text or any(difflib.SequenceMatcher(None, k, w).ratio() >= thr for w in words)
    if any(close(b, 0.75) for b in NAME_BLOCKLIST):
        return "bad"
    if any(close(k, 0.7) for k in ORE_NAME_KEYWORDS.get(period, [])):
        return "ore"
    if (NAME_STRICT if strict is None else strict) and any(sum(ch.isalpha() for ch in seg) >= 4 for seg in text.split("|")):
        return "bad"                                    # อ่านชื่อออกเป็นตัวหนังสือ แต่ไม่ใช่แร่ = ไม่ใช่หิน
    return "unknown"


def name_clear(text, period):
    """name0: มีช่องไหนอ่านได้ใกล้ชื่อแร่ทั้งชื่อจริงๆ ไหม (OCR พื้นหญ้าได้ตัวอักษรมั่วๆ 'mie/mimmimir' ก็เคยผ่านเป็น mine)"""
    segs = [" ".join("".join(ch if ch.isalpha() else " " for ch in g.lower()).split()) for g in (text or "").split("|")]
    return any(3 <= len(g) <= 24 and difflib.SequenceMatcher(None, "iron mine", g).ratio() >= 0.7 for g in segs) \
        or any(k in g for g in segs if len(g) <= 24 for k in ORE_NAME_KEYWORDS.get(period, []) if len(k) >= 4)


def find_pick_all_white(fr):
    """ปุ่ม Pick All แบบขาว (หน้าต่างเก็บของเครื่องใหม่): ปุ่มสี่เหลี่ยมขาวคู่ข้างกัน Cancel(ซ้าย) | Pick All(ขวา) -> (x, y) ของ Pick All"""
    x1, y1, x2, y2 = fr.box((300, 300, 920, 620))
    sub = fr.img[y1:y2, x1:x2]
    if sub.size == 0:
        return None
    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 2] >= 205) & (hsv[..., 1] <= 45)).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (7, 5)))
    n, _, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    boxes = []
    for i in range(1, n):
        x, y, w, h, a = [int(v) for v in st[i]]
        rw, rh = w / fr.sx, h / fr.sy
        if 120 <= rw <= 230 and 36 <= rh <= 72 and a / float(w * h) >= 0.72 and 2.0 <= w / float(h) <= 5.0:
            boxes.append((x1 + x + w // 2, y1 + y + h // 2, w, h))
    for bx in boxes:                                     # ต้องมีปุ่มคู่ซ้ายมือแนวเดียวกัน (Cancel)
        for bl in boxes:
            dx = (bx[0] - bl[0]) / fr.sx
            if bl is not bx and 140 <= dx <= 290 and abs(bx[1] - bl[1]) <= 14 * fr.sy:
                return bx[0], bx[1]
    return None


def find_pick_all(fr):
    """เจอปุ่ม Pick All ได้ 2 แบบ: เขียว(+Cancel แดง) หรือขาว(+Cancel ขาว) -> (x, y)"""
    return _find_pick_all_green(fr) or find_pick_all_white(fr)


def _find_pick_all_green(fr):
    """ปุ่ม Pick All (เขียว) + ต้องมีปุ่ม Cancel สีแดงอยู่ซ้ายมือแนวเดียวกัน -> (x, y)"""
    p = find_button(fr, "green", "dialog", 3500)
    if not p:
        return None
    x, y = p
    sub = fr.img[max(0, int(y - 35 * fr.sy)):int(y + 35 * fr.sy), max(0, int(x - 330 * fr.sx)):max(1, int(x - 80 * fr.sx))]
    if sub.size == 0:
        return None
    red = hsv_range(sub, (165, 90, 150), (179, 255, 255)) | hsv_range(sub, (0, 90, 150), (8, 255, 255))
    return p if largest_blob(red, 2500 * fr.sx * fr.sy, 1.8, 6.0, 0.6) else None


def find_close_x(fr):
    x1, y1, x2, y2 = fr.box("repair")
    x1, y1 = max(0, x1), max(0, y1)
    sub = fr.img[y1:y2, x1:x2]
    m = hsv_range(sub, (0, 80, 120), (10, 255, 255)) | hsv_range(sub, (165, 80, 120), (179, 255, 255))
    b = largest_blob(m, 300 * fr.sx * fr.sy, 0.6, 1.5, 0.35)       # วงกลมแดง (มี X สีขาวอยู่ข้างใน)
    return (x1 + b[0], y1 + b[1]) if b else None


def find_fix(fr):
    return find_button(fr, "green", "repair", 6000) if find_close_x(fr) else None


def find_equip(fr):
    return find_button(fr, "yellow", "repair", 6000) if find_close_x(fr) else None


def banner_present(fr):
    """แถบข้อความมืดโปร่งแสงพาดกลางจอ (เช่น 'ฉันเหนื่อยแล้ว ต้องพักสักครู่')"""
    h, w = fr.h, fr.w
    y0, y1 = int(h * 0.25), int(h * 0.52)
    v = cv2.cvtColor(fr.img[y0:y1, int(w * 0.04):int(w * 0.96)], cv2.COLOR_BGR2HSV)[..., 2].astype(np.float32).mean(axis=1)
    k, lo, hi = max(2, int(10 * fr.sy)), int(30 * fr.sy), int(75 * fr.sy)
    for top in range(k, len(v) - lo - k):
        for hh in (lo, (lo + hi) // 2, hi):
            bot = top + hh
            if bot + k > len(v):
                continue
            inside, above, below = v[top + 3:bot - 3].mean(), v[top - k:top - 1].mean(), v[bot + 1:bot + k].mean()
            if inside < 0.68 * above and inside < 0.68 * below and above > 40 and below > 40 \
                    and v[top + 3:bot - 3].std() < 0.55 * inside + 12:
                # แถบจริงมีตัวอักษร/ไอคอน "!" สีขาวอยู่กลางแถบ หินสีเข้มที่บังกลางจอไม่มี -> กันเข้าใจผิดว่าเหนื่อย
                x0w, x1w = int(w * 0.28), int(w * 0.72)
                reg = cv2.cvtColor(fr.img[y0 + top + 3:y0 + bot - 3, x0w:x1w], cv2.COLOR_BGR2HSV)
                white = int(((reg[..., 1] < 60) & (reg[..., 2] > 200)).sum())
                if white >= 80 * fr.sx * fr.sy:
                    return True
    return False


PICK_RED_FULL = 180           # axe2: พิกเซลแดงขั้นต่ำของแถบขวานพังจริง (จอ 1280x720)
_PICK_DBG = [(0, 0, 0)]


WEAK_DROP = 0.06                # equip1: ตีหนึ่งชุดแล้วเลือดเป้าลดไม่ถึงเท่านี้ = เบาผิดปกติ
WEAK_CYCLES = 3


def slot1_frame(fr):
    """equip1: กรอบเหลืองรอบช่องขวาน (ถืออยู่) 0..1 ค่ามากสุดของสามด้าน กลางคืนสีเพี้ยน จึงใช้คู่กับแรงตีเท่านั้น"""
    h, w = fr.img.shape[:2]
    sx, sy = w / 1210.0, h / 720.0
    y1, x1 = int(632 * sy), int(326 * sx)
    hsv = cv2.cvtColor(fr.img[y1:int(706 * sy), x1:int(416 * sx)], cv2.COLOR_BGR2HSV)
    m = (hsv[..., 0] >= 20) & (hsv[..., 0] <= 42) & (hsv[..., 1] >= 60) & (hsv[..., 2] >= 165)
    c = lambda xa, ya, xb, yb: m[int(ya * sy) - y1:int(yb * sy) - y1, int(xa * sx) - x1:int(xb * sx) - x1]
    a, b, t = c(331, 650, 345, 700), c(398, 650, 412, 700), c(348, 636, 396, 652)
    return max(float(a.max(axis=1).mean()), float(b.max(axis=1).mean()), float(t.max(axis=0).mean()))


def pickaxe_state(fr):
    """'ok' = แถบเขียว | 'broken' = แดง/หมด | 'unknown'"""
    roi = fr.crop("durability")
    if roi.size == 0:
        return "unknown"
    H, S, V = [cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)[..., i] for i in range(3)]
    green = int(((H >= 40) & (H <= 90) & (S > 130) & (V > 120)).sum())
    orange = int(((H >= 10) & (H <= 34) & (S > 130) & (V > 120)).sum())
    red = int((((H <= 9) | (H >= 171)) & (S > 130) & (V > 130)).sum())
    _PICK_DBG[0] = (green, orange, red)
    if green >= 6 and red < PICK_RED_FULL and (green >= 1.5 * red or green >= 40):   # axe2: ขวานพังจริงแถบแดงเต็ม (วัดได้ 320-335) แดงนิดเดียวปนเขียว = ตัวละคร/กระรอกอยู่หลังช่องโปร่งใส (15, 49, 104)
        return "ok"
    if red >= 6 and red >= orange:                           # แดงต้องเช็กก่อนเขียว: หญ้าหลังช่องของโปร่งใสนับเป็นเขียวหลอก (ทำให้ตีมือเปล่าไม่ซ่อม)
        return "broken"
    if green >= 6 and green >= orange:
        return "ok"
    if red >= 4:
        return "broken"
    if orange >= 5:
        return "ok"                                          # pick3: แถบเป็นเขียวจนหมดแล้วค่อยแดง ไม่มีสีส้มจริง (ส้มที่นับได้ = หญ้าเหลืองหลังช่องโปร่งใส)
    if green + orange + red < 3 and float(V.mean()) > 40:
        return "empty"                                       # ไม่มีแถบเลย = ความทนทาน 0
    return "unknown"


_HAND_TPL = []


def hand_templates():
    if not _HAND_TPL:
        import base64
        for b in (HAND_TPL_B64, HAND_TPL2_B64):
            _HAND_TPL.append(cv2.imdecode(np.frombuffer(base64.b64decode(b), np.uint8), cv2.IMREAD_GRAYSCALE))
    return _HAND_TPL


def hand_template():
    return hand_templates()[0]


def find_hand(fr):
    """รูปมือสีขาวที่ลอยใกล้ตัวละคร (ของที่ดรอป/เก็บได้) -> (x, y) กลางรูปมือ | None"""
    x1, y1, x2, y2 = fr.box(HAND_ZONE)
    x1, y1 = max(0, x1), max(0, y1)
    sub = fr.img[y1:y2, x1:x2]
    if sub.size == 0:
        return None
    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 1] < 65) & (hsv[..., 2] > 190)).astype(np.uint8) * 255
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    tpls = hand_templates()
    best = None
    for i in range(1, n):
        x, y, w, h, a = [int(v) for v in st[i]]
        rw, rh = w / fr.sx, h / fr.sy
        if not (22 <= rw <= 62 and 22 <= rh <= 62) or a / float(w * h) < 0.30:
            continue
        blob = (lab[y:y + h, x:x + w] == i).astype(np.uint8) * 255
        iou = 0.0
        for tpl in tpls:
            t = cv2.resize(tpl, (w, h), interpolation=cv2.INTER_AREA)
            union = float(((blob > 0) | (t > 127)).sum())
            iou = max(iou, float(((blob > 0) & (t > 127)).sum()) / union if union else 0.0)
        sat = float(hsv[y:y + h, x:x + w, 1][lab[y:y + h, x:x + w] == i].mean())     # มือขาวบริสุทธิ์ (เมฆ/ฟ้ามีสีอมฟ้า)
        if iou >= 0.60 and sat <= 32 and (best is None or iou > best[0]):
            best = (iou, x1 + x + w // 2, y1 + y + h // 2)
    return (best[1], best[2]) if best else None


FIGHT_ENABLED = True          # โดนมอนสเตอร์ตี (เลือดตัวละครลด) -> ตีสวนด้วยปุ่มดาบเลย (มอนตายง่าย)
FIGHT_DROP = 0.05             # เลือดตัวละครลดเกินเท่านี้ระหว่างอ่าน 2 ครั้ง = โดนตี
PANIC_HP = 0.30                # panic1: เลือดต่ำกว่านี้ = ใกล้ตาย -> กดปุ่มโฮมของเครื่องทันที แล้วหยุดบอท (ผู้ใช้สั่ง)
SAFE_STOPS = ("เริ่มไม่ได้", "ผู้ใช้สั่งหยุด", "กลับบ้านสำเร็จ", "กลับบ้านแล้ว")   # หยุดแบบปกติ/ปลอดภัยแล้ว: ไม่ต้องกดโฮม
FLEE_HP = 0.50                 # เลือดต่ำกว่านี้และยังโดนตี -> เลิกสู้ วิ่งหนีให้พ้นก่อน แล้วค่อยกดหินวาร์ป (โดนตีตอนร่าย = วาร์ปถูกขัด)
FLEE_MAX_SEC = 150
FLEE_CAST_SEC = 14.0
FIGHT_MAX_SEC = 30            # สู้ไม่เกินกี่วินาทีต่อครั้ง
FIGHT_QUIET_SEC = 4.0         # เลือดไม่ลดต่อเนื่องเท่านี้ = จบการต่อสู้


def player_hp(fr):
    """สัดส่วนหลอดเลือดตัวละคร 0..1 (นับคอลัมน์สีฟ้าเขียว) / None ถ้าอ่านไม่ได้"""
    roi = fr.crop("player_hp")
    if roi.size == 0:
        return None
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    cy = (hsv[..., 0] >= 80) & (hsv[..., 0] <= 105) & (hsv[..., 1] > 60) & (hsv[..., 2] > 120)
    return float((cy.mean(axis=0) > 0.4).mean())


def bar_fill(fr, name):
    """สัดส่วนแถบขาวของหลอด (0..1): นับคอลัมน์ที่มีพิกเซลขาวสว่าง"""
    roi = fr.crop(name)
    if roi.size == 0:
        return None
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    white = (hsv[..., 2] > 185) & (hsv[..., 1] < 70)
    return float((white.mean(axis=0) > 0.5).mean())


PET_BTN = (35, 343)            # pet1: ปุ่มสัตว์เลี้ยงซ้ายจอ (รูปอุ้งเท้า) ใช้อยู่ = มีวงแหวนสีฟ้า
PET_ALWAYS = True              # pet4: เรียกไว้ตลอด เก็บเฉพาะตอนเกะกะ/กลับบ้าน (ผู้ใช้สั่ง 26 ธ.ค. 14:44) | False = เรียกเฉพาะตอนโดนมอนตี
PET_REST_SEC = 600.0           # pet4: เกะกะแล้วเก็บพักเท่านี้ ค่อยเรียกใหม่ (เกะกะครบ 3 หน -> กลับไปเรียกเฉพาะตอนสู้)
PET_KEEP_SEC = 30.0            # สู้จบแล้วปล่อยสัตว์เลี้ยงตีต่ออีกเท่านี้ แล้วเก็บ (กันเกะกะตอนขุด)


def pet_name(name):
    """ชื่อเป้าที่อ่านได้ = สัตว์เลี้ยงของเรา (Bomb squirrel)"""
    ws = (name or "").replace("|", " ").replace("_", " ").lower().split()
    return any(len(w) >= 6 and difflib.SequenceMatcher(None, "squirrel", w).ratio() >= 0.72 for w in ws)


def pet_state(fr):
    """'on' = เรียกออกมาแล้ว (วงแหวนฟ้า) | 'ready' = กดเรียกได้ | None = ไม่มีปุ่ม/กำลังพัก"""
    cx, cy = PET_BTN[0] * fr.sx, PET_BTN[1] * fr.sy
    y0, x0 = max(0, int(cy - 54)), max(0, int(cx - 54))
    sub = fr.img[y0:int(cy + 55), x0:int(cx + 55)]
    if sub.size == 0:
        return None
    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    yy, xx = np.mgrid[y0:y0 + sub.shape[0], x0:x0 + sub.shape[1]]
    d = np.hypot(xx - cx, yy - cy)
    cyan = (hsv[..., 0] >= 86) & (hsv[..., 0] <= 106) & (hsv[..., 1] >= 90) & (hsv[..., 2] >= 170)
    ang = (np.degrees(np.arctan2(yy - cy, xx - cx)) // 15).astype(int)
    band = (d >= 29) & (d <= 40)
    on = [bool((cyan & band & (ang == a)).any()) for a in range(-7, 7)]          # ครึ่งขวา ไม่โดนขอบจอตัด
    side = xx - cx >= -20
    inn, out = side & (d >= 15) & (d <= 25), side & (d >= 45) & (d <= 52)       # pet3: วงฟ้าจริง = ข้างในและข้างนอกวงไม่ฟ้า (หลังคาฟ้าในบ้านเคยถูกอ่านเป็นวง แล้วกดเรียกผิดที่)
    if sum(on) >= 11 and cyan[inn].mean() < 0.25 and (not out.any() or cyan[out].mean() < 0.35):
        return "on"
    g = hsv[..., 2].astype(np.float32)
    white = (g >= 190) & (hsv[..., 1] <= 110)
    petals = [(-9, -17), (9, -17), (-18, -5), (18, -5)]                         # กลีบอุ้งเท้า 4 กลีบ
    hit = [bool(white[(np.hypot(xx - cx - a, yy - cy - b) <= 3)].mean() >= 0.6) for a, b in petals]
    gap = [bool(white[(np.hypot(xx - cx - a, yy - cy - b) <= 2)].mean() <= 0.3) for a, b in ((0, -27), (-27, -14), (27, -14), (0, 26))]
    return "ready" if all(hit) and sum(gap) >= 3 else None


def repair_left(fr):
    """fixbag1: อ่านของซ่อมที่เหลือจากหน้าต่างซ่อม (74/7 , 339/10) -> (คริสตัล, หินเขียว) ตัวที่อ่านไม่ออก = None"""
    out = []
    for x in (466, 744):
        n = None
        if pytesseract is not None and HAS_TESS:
            a, b = int((x - 52) * fr.sx), int(445 * fr.sy)
            g = cv2.cvtColor(fr.img[b:int(475 * fr.sy), a:int((x + 52) * fr.sx)], cv2.COLOR_BGR2GRAY)
            g = cv2.resize(g, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
            try:
                t = pytesseract.image_to_string(g, config="--psm 7 -c tessedit_char_whitelist=0123456789/")
                m = re.match(r"^(\d{1,4})/(\d{1,2})$", t.strip())
                n = int(m.group(1)) if m else None
            except Exception as e:
                log(f"[ซ่อม] อ่านจำนวนพลาด {e!r}")
        out.append(n)
    return tuple(out)


def repair_dialog_open(fr):
    """หน้าต่าง Equipment Repair: กรอบสีครีมสว่างตรงกลางจอ"""
    x1, y1, x2, y2 = fr.box((420, 215, 800, 475))
    sub = fr.img[max(0, y1):y2, max(0, x1):x2]
    if sub.size == 0:
        return False
    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    return float(((hsv[..., 2] > 195) & (hsv[..., 1] < 45)).mean()) >= 0.55


def bag_state(fr):
    """ลองตำแหน่งวงแหวนกระเป๋าทั้ง 2 แบบ (HUD เดิม/ที่ย้ายใหม่)"""
    for nm in ("bag_ring2",):                                 # ตำแหน่งเก่า (bag_ring) เลิกใช้: ทับฉากเกม อ่านเหลืองหลอก                      # ตำแหน่งใหม่ก่อน: ตำแหน่งเก่าตอนนี้ทับฉากเกม (หญ้า/ข้าวเหลือง = เต็มหลอก)
        r = _bag_state_at(fr, nm)
        if r != "unknown":
            return r
    return "unknown"


BAG_TRACK_REL = 0.80           # fix82: สีบนเส้นวงสว่างน้อยกว่า 80% ของพื้นหลังนอกวง = 'ราง' มืดโปร่งใส (ส่วนที่ยังไม่เต็ม)
BAG_WARM_COVER = 0.70          # fix82: เส้นวงสีเหลือง/ส้ม/แดงสดต้องคลุมกี่ส่วนของมุมที่ใช้ได้ ถึงถือว่าเต็ม
BAG_TRACK_MAX_FULL = 0.20      # fix82: มีรางมืดเกินนี้ = ยังไม่เต็ม
BAG_NANG = 72                  # fix82: สุ่มสีรอบวง 72 มุม
BAG_LAST = {}                  # ค่าที่วัดล่าสุด (ไว้ log/เซฟภาพตอนตัดสินว่าเต็ม)


def bag_ring_read(fr, roi_name="bag_ring2"):
    """fix82: อ่านวงแหวนกระเป๋า 'ต่อมุม' แทนการนับพิกเซลทั้งแถบ
    วงแหวน = ส่วนที่เต็มแล้วเป็นเส้นสี (เขียว -> เหลือง/ส้ม/แดงตอนใกล้เต็ม) + ส่วนที่ยังว่างเป็นรางมืดโปร่งใส ซึ่ง 'มืดกว่าพื้นหลังเสมอ'
    ดังนั้นแต่ละมุมเทียบสีบนเส้นวงกับพื้นหลังนอกวงมุมเดียวกัน: มืดลง >20% = ราง (ไม่ใช่เส้นสี) ไม่ว่าพื้นหลังจะเป็นหญ้าเหลืองตอนเที่ยง/ผนังไม้ส้ม/กลางคืน
    (เดิมนับสีพิกเซลในแถบกว้างรวมพื้นหลัง: หญ้าเหลืองหลังวงโปร่งแสงถูกนับเป็นวงเหลือง -> วาร์ปกลับบ้านทั้งที่กระเป๋าไม่เต็ม)
    full = เส้นสีอุ่นคลุม >= BAG_WARM_COVER ของมุม และรางมืด <= BAG_TRACK_MAX_FULL | ok = มีรางมืด/เส้นสีเขียว | unknown = อ่านไม่ชัด
    -> dict(state, warm, track, cool, n)"""
    res = {"state": "unknown", "warm": 0.0, "track": 0.0, "cool": 0.0, "n": 0}
    try:
        x1, y1, x2, y2 = ROI[roi_name]
    except KeyError:
        return res
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    wr = float(x2 - x1)
    sx, sy = fr.sx, fr.sy
    bx1, bx2 = max(0, int((cx - 0.70 * wr) * sx)), min(fr.w, int((cx + 0.70 * wr) * sx) + 1)
    by1, by2 = max(0, int((cy - 0.70 * wr) * sy)), min(fr.h, int((cy + 0.70 * wr) * sy) + 1)
    crop = fr.img[by1:by2, bx1:bx2]
    if crop.size == 0 or crop.shape[0] < 12 or crop.shape[1] < 12:
        return res
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    ang = np.linspace(0.0, 2 * np.pi, BAG_NANG, endpoint=False)
    ang = ang[~((ang >= 0.0) & (ang <= np.pi / 2 + 0.06))]           # ตัดมุมขวาบน (12->3 นาฬิกา): จุดแดงแจ้งเตือน (เมล/ของใหม่)

    def samples(r_lo, r_hi):
        rs = np.linspace(r_lo * wr, r_hi * wr, 6)
        xs = np.rint((cx + rs[None, :] * np.sin(ang)[:, None]) * sx - bx1).astype(int)
        ys = np.rint((cy - rs[None, :] * np.cos(ang)[:, None]) * sy - by1).astype(int)
        inb = (xs >= 0) & (xs < hsv.shape[1]) & (ys >= 0) & (ys < hsv.shape[0])
        px = hsv[np.clip(ys, 0, hsv.shape[0] - 1), np.clip(xs, 0, hsv.shape[1] - 1)].astype(np.float32)
        px[..., 0] = (px[..., 0] + 20.0) % 180.0                      # เลื่อนสีให้โทนแดง-เหลืองไม่ขาดตรงรอยต่อ 0/180
        px[~inb] = np.nan
        return px

    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        core = np.nanmedian(samples(0.327, 0.397), axis=1)           # เส้นกลางวง (r ~25-31px ในกรอบอ้างอิง)
        out = np.nanmedian(samples(0.474, 0.564), axis=1)            # พื้นหลังนอกวง (r ~37-44px)
    good = np.isfinite(core).all(axis=1) & np.isfinite(out).all(axis=1)
    n = int(good.sum())
    res["n"] = n
    if n < 36:
        return res
    Hc, Sc, Vc = core[good, 0], core[good, 1], core[good, 2]
    Vo = out[good, 2]
    track = (Vc / np.maximum(Vo, 1.0)) < BAG_TRACK_REL
    lit = (~track) & (Vc >= 90)
    warm = lit & (Sc >= 110) & (Hc >= 12) & (Hc <= 54)               # แดง/ส้ม/เหลือง (หลังเลื่อนสี)
    cool = lit & (Sc >= 90) & (Hc >= 65) & (Hc <= 120)               # เขียว/ฟ้า
    res.update(warm=float(warm.mean()), track=float(track.mean()), cool=float(cool.mean()))
    if res["warm"] >= BAG_WARM_COVER and res["track"] <= BAG_TRACK_MAX_FULL:
        res["state"] = "full"
    elif res["track"] > BAG_TRACK_MAX_FULL or res["cool"] >= 0.4:
        res["state"] = "ok"
    return res


RING_YELLOW_FULL = 0.45         # ring2: วงเหลืองคลุมมุมเกินนี้ = เต็ม (ภาพจริง: เต็ม 0.57-1.0 / ไม่เต็ม 180 ภาพ <= 0.23)


def ring_yellow(fr, roi_name="bag_ring2"):
    """ring2: วงแหวนเป็นเส้นบาง ค่ากลางของแถบ (fix82) เจือพื้นหลังจนอ่าน 'unknown' ทั้งที่วงเหลืองเต็ม
    -> แต่ละมุมหาพิกเซลเส้นเหลือง/เขียวตามแนวรัศมี และต้องสว่างกว่าพื้นหลังนอกวง (กันหญ้าเหลือง) -> (สัดส่วนเหลือง, เขียว)"""
    x1, y1, x2, y2 = ROI[roi_name]
    img = fr.img if fr.img.shape[:2] == (720, 1210) else cv2.resize(fr.img, (1210, 720), interpolation=cv2.INTER_AREA)
    cx, cy, wr = (x1 + x2) / 2.0, (y1 + y2) / 2.0, float(x2 - x1)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(int)
    H, W = hsv.shape[:2]
    y = g = n = 0
    for a in np.linspace(0, 2 * np.pi, 72, endpoint=False):
        if a <= np.pi / 2 + 0.06:                                 # จุดแดงแจ้งเตือนมุมขวาบน
            continue
        n += 1
        px = lambda q: hsv[min(H - 1, max(0, int(round(cy - q * wr * math.cos(a))))), min(W - 1, max(0, int(round(cx + q * wr * math.sin(a)))))]
        c = [px(q) for q in np.linspace(0.28, 0.45, 10)]
        o = np.median([px(q)[2] for q in np.linspace(0.50, 0.60, 4)])
        wy = [p[2] for p in c if 18 <= p[0] <= 36 and p[1] >= 100 and p[2] >= 150]
        if len(wy) >= 2 and max(wy) > o * 1.12:
            y += 1
        elif sum(1 for p in c if 45 <= p[0] <= 85 and p[1] >= 100 and p[2] >= 110) >= 2:
            g += 1
    return y / float(n), g / float(n)


def _bag_state_at(fr, roi_name):
    """'ok' = ยังไม่เต็ม | 'full' = วงเต็มและเป็นสีเหลือง-ส้ม-แดง (ที่กำหนด: เหลือง = หยุด) | 'unknown'"""
    r = bag_ring_read(fr, roi_name)
    BAG_LAST.clear()
    BAG_LAST.update(r)
    try:
        yy, gg = ring_yellow(fr, roi_name)
        BAG_LAST.update(yellow=yy, green=gg)
        if yy >= RING_YELLOW_FULL and gg <= 0.25:
            return "full"
        if r["state"] == "full" and yy < 0.25:                    # วิธีเดิมว่าเต็ม แต่ไม่เห็นเส้นเหลืองจริง = หลอก
            return "ok"
    except Exception as e:
        log(f"[กระเป๋า] อ่านวงเหลืองพลาด {e!r}")
    return r["state"]


# =============================================================================
# CONFIG ของบอทวนทดสอบ (ใส่พิกัดที่นี่)
# =============================================================================
SEARCH_COORD = None            # (x, y) พิกัดจุดมองหาหิน   เช่น (6345, 14165)   None = ใช้ตำแหน่งตอนเริ่มเป็นจุดมองหา
BOX_COORD = None               # (x, y) พิกัดกล่อง(บ้าน)   เช่น (6300, 14100)   None = ข้ามขั้นตอนไปกล่อง
GOTO_TOL = 5                   # ถึงพิกัดเมื่อห่างไม่เกินกี่หน่วย
BOX_TOL = 4
BAG_BOX_COORD = (6349, 13447)  # กระเป๋าเต็ม -> เดินไปพิกัดนี้ (ใกล้เคียงพอ) แล้วหยุดรอผู้ใช้เคลียร์
BAG_BOX_TOL = 22
GOTO_MAX_STEPS = 60
MAX_ROCK_GREF_FAR = 560        # สแกนครบรอบแล้วไม่เจอแร่ใกล้ -> ยอมรับแร่ไกลถึงค่านี้ (ตีเสร็จแล้วกลับไปใช้ค่าใกล้)
MAX_ROCK_GREF = 470            # ไม่ไล่ตามแร่ที่ไกลกว่านี้ (ไกล = เดินหลุดจุดขุดไปเมือง/ป่า) เห็นแต่ไกลให้หมุน/เดินสุ่มสั้นๆ แทน
PULL_BACK = 55                    # ต้นรอบ: ห่างจุดขุด (--pos) เกินนี้ (หน่วยพิกัด) -> เดินกลับจุดตั้งต้นก่อนหาแร่
# --- fix79: กันตัวละครหลุดพื้นที่ขุด (เดินตามของหลอก/เดินสุ่มจนเข้าป่า-เมือง-บ้าน) ใช้พิกัดที่อ่านทุก ~25 วิ ---
AREA_RADIUS = 75                  # ห่างจุดตั้งต้นเกินนี้ = "หลุดพื้นที่" -> ยามสั่งเดินกลับ (ตอนกำลังตีแร่ ไม่ขัดจังหวะก่อน)
AREA_FORBID = [(6200, 13380, 6350, 13620)]   # สี่เหลี่ยมต้องห้าม (x1,y1,x2,y2) = เมือง/ป่าฝั่งตะวันตก: เข้าแล้วดึงกลับทันที (ใช้เฉพาะเมื่อจุดตั้งต้นอยู่นอกสี่เหลี่ยมนี้)
AREA_EXTRA = []                   # area2: ทุ่งแร่เพิ่ม [(x, y, รัศมี)] ที่ไปขุดต่อได้ (ตั้งจากไฟล์ของบอทแต่ละแร่)
AREA_WARN = 35                    # ห่างจุดตั้งต้นเกินนี้ -> แสดงเตือนบนหน้าจอ (ทุก 30 วิ) ให้เห็นก่อนจะหลุด
AREA_HOME_TOL = 15                # เดินกลับถึงระยะนี้จากจุดตั้งต้นถือว่าถึง
AREA_RETURN_STEPS = 40            # เดินกลับได้สูงสุดกี่ก้าว (ก้าวละ <=1.8 วิ + อ่านพิกัด)
AREA_MAX_RETURNS = 8              # หลุดแล้วดึงกลับเกินกี่ครั้งใน 10 นาที = หยุดเตือนผู้ใช้
NO_ORE_STOP_SEC = 720             # ไม่ตีแร่สำเร็จเลยเกินกี่วินาที (แร่หมด/ยืนผิดที่) -> หยุดเตือนผู้ใช้ (0 = ไม่หยุด)
TOWN_X_MIN = -1              # x ต่ำกว่านี้ = เขตเมือง/อาคาร ห้ามเดินสุ่มเข้า
LEASH = 10**9                     # หาหินแล้วเดินหลุดจากจุดมองหาเกินกี่หน่วย -> กลับไปจุดมองหาก่อน
CAL_MS = 1200                  # เดินทดสอบเพื่อเรียนรู้ทิศ (พิกัด<->จอย) ครั้งละกี่ ms
COORD_SETTLE = 1.2             # รอพิกัดบนจอ "ดีเล" ก่อนอ่านหลังเดิน (วินาที)
ROCKS_PER_VISIT = 6            # ไม่เจอหินกี่รอบ(เดินสุ่ม) แล้วกลับไปจุดมองหาใหม่
ROCK_TRIES_PER_ROUND = 5       # ตีไม่สำเร็จ/ไม่ใช่แร่ ลองหินกี่ก้อนต่อรอบ
SEARCH_LOOK_WAIT = 0.6

# ไอคอนที่ผู้ใช้เก็บไว้ (รูปหินตามช่วงเวลา + รูปมือ) ชื่อไฟล์ไม่ต้องบอกช่วงเวลา บอทจัดกลุ่มจากสีให้เอง
ICONS_DIR = os.path.expanduser("~/UtopiaFarmAI/icons")
ROCK_ICON_PATTERNS = ["*rock*", "*stone*", "*หิน*", "*ore*", "dawn_*", "day_*", "night_*"]    # ไฟล์ใน ICONS_DIR ที่ถือเป็นรูปหิน
ROCK_ICON_EXCLUDE = {"iron_mine.png"}                 # iron_mine.png = รูปตัวหนังสือชื่อบนแถบเป้า (ไม่ใช่หิน) ห้ามเอามาเป็นสีหิน
ROCK_ICON_PERIOD = {}          # บังคับช่วงเวลาของไฟล์ เช่น {"rock_night.png": "night"}
HAND_ICON_PATTERNS = ["*hand*", "*มือ*", "*pickup*"]
HAND_THRESHOLD = 0.6           # คะแนนจับไอคอนมือ (ทดสอบ: เห็นมือ 0.87-1.0 / ไม่เห็น <= 0.51)
HAND_SCALES = [0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 0.8, 0.9, 1.0, 1.15]
COORD_REFS = []                # พิกัดอ้างอิง [ตามตัว, ...]: ใช้ซ่อมเลข OCR ที่เพี้ยน (เช่น 14178 อ่านเป็น 11173)  ตั้งด้วย run --pos X,Y
COORD_SNAP_R = 400             # ซ่อมเฉพาะเมื่ออยู่ห่างจากอ้างอิงไม่เกินนี้
POS_REF_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pos_ref.json")
COORD_MAX_JUMP = 120           # พิกัดที่อ่านได้กระโดดเกินนี้จากค่าก่อน ถือว่าอ่านผิด (ยกเว้นยืนยันซ้ำ)
ROI["coords"] = LAYOUT_ROI["A"]["coords"]
TIME_LOG = os.path.join(DEBUG_DIR, "time_log.csv")


# =============================================================================
# รูปหินจาก icons -> โปรไฟล์สีตามช่วงเวลา
# =============================================================================
def classify_icon(img):
    """จัดรูปหินเข้ากลุ่มช่วงเวลาจากสี: ฟ้า=night, ม่วง(อิ่มสี)=dawn, เทา(อิ่มสีต่ำ)=day"""
    a = _rock_pixels(img)
    if len(a) < 50:
        return "day"
    H, S = a[:, 0], a[:, 1]
    if float(((H >= 95) & (H <= 125) & (S > 90)).mean()) >= 0.35:
        return "night"
    if float(np.median(S)) < 40:
        return "day"
    purple = ((H >= 145) | (H <= 12)) & (S >= 30)
    return "dawn" if float(purple.mean()) >= 0.4 else "day"


def _match_files(folder, patterns):
    out = []
    if os.path.isdir(folder):
        for p in patterns:
            out += glob.glob(os.path.join(folder, p))
            out += glob.glob(os.path.join(folder, p.upper()))
    seen, res = set(), []
    for f in out:
        if f.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".webp")) and f not in seen:
            seen.add(f)
            res.append(f)
    return sorted(res)


def _profile_from_pixels(a, n_images):
    s_lo, s_hi = np.percentile(a[:, 1], [2, 97])
    v_lo, v_hi = np.percentile(a[:, 2], [2, 97])
    prof = {"s": [int(max(0, s_lo - 12)), int(min(255, s_hi + 14))],
            "v": [int(max(ROCK_V_FLOOR, v_lo - 12)), int(min(255, v_hi + 18))], "images": n_images}
    if float((a[:, 1] < 35).mean()) > 0.4:
        prof["any_hue"] = True
    else:
        prof["hue"] = _hue_ranges(a[a[:, 1] >= 35, 0])
    return prof


def load_profiles(verbose=True):
    """รวมรูปหินจาก ICONS_DIR (จัดกลุ่มตามสีอัตโนมัติ) + templates/rocks/<ช่วงเวลา>/ -> โปรไฟล์ต่อช่วงเวลา"""
    groups = {p: [] for p in PERIODS}
    names = {p: [] for p in PERIODS}
    for f in _match_files(ICONS_DIR, ROCK_ICON_PATTERNS):
        if os.path.basename(f) in ROCK_ICON_EXCLUDE:
            continue
        im = cv2.imread(f)
        if im is None:
            continue
        bn = os.path.basename(f).lower()
        pre = next((q for q in PERIODS if bn.startswith(q + "_") or bn.startswith("rock_" + q + "_")), None)   # ชื่อไฟล์ขึ้นต้นช่วงเวลา = บังคับช่วงนั้น
        p = ROCK_ICON_PERIOD.get(os.path.basename(f)) or pre or classify_icon(im)
        groups[p].append(_rock_pixels(im))
        names[p].append(os.path.basename(f))
    for p in PERIODS:
        for f in sorted(glob.glob(os.path.join(TEMPLATE_DIR, "rocks", p, "*.*"))):
            im = cv2.imread(f)
            if im is not None:
                groups[p].append(_rock_pixels(im))
                names[p].append("templates/" + os.path.basename(f))
    profiles = {}
    for p in PERIODS:
        if groups[p]:
            profiles[p] = _profile_from_pixels(np.vstack(groups[p]), len(groups[p]))
        elif p in DEFAULT_PROFILES:
            profiles[p] = DEFAULT_PROFILES[p]
            names[p].append("(ค่าสำรองในโค้ด)")
        if verbose:
            log(f"รูปหินช่วง {p:5s}: {len(names[p])} รูป {names[p]}")
    if verbose and not _match_files(ICONS_DIR, ROCK_ICON_PATTERNS):
        log(f"หมายเหตุ: ไม่พบรูปหินใน {ICONS_DIR} (ชื่อไฟล์ต้องตรง {ROCK_ICON_PATTERNS}) -> ใช้รูปใน templates/rocks")
    return profiles


# =============================================================================
# ไอคอนมือ (ขึ้นเมื่อเข้าใกล้กล่อง/ของที่เก็บได้)
# =============================================================================
def _lowS_mask(img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    return (((hsv[..., 1] < 55) & (hsv[..., 2] > 115) & (hsv[..., 2] < 225)) * 255).astype(np.uint8)


_HAND_MASKS = None


def hand_masks():
    global _HAND_MASKS
    if _HAND_MASKS is None:
        files = _match_files(ICONS_DIR, HAND_ICON_PATTERNS) + glob.glob(os.path.join(TEMPLATE_DIR, "ui", "hand*.png"))
        _HAND_MASKS = []
        for f in files:
            im = cv2.imread(f)
            if im is not None and im.shape[0] >= 20:
                _HAND_MASKS.append(_lowS_mask(im))
    return _HAND_MASKS


def hand_present(fr):
    """-> (เห็นรูปมือไหม, คะแนน)  ค้นรอบตำแหน่งปุ่มมือ (ปุ่มขึ้นตรงเดิมเสมอ) หลายขนาด"""
    cx, cy = fr.A("hand_guess")
    rx, ry = int(130 * fr.sx), int(110 * fr.sy)
    roi = fr.img[max(0, cy - ry):cy + ry, max(0, cx - rx):cx + rx]
    if roi.size == 0:
        return False, 0.0
    m = _lowS_mask(roi).astype(np.float32)
    best = 0.0
    for t in hand_masks():
        for s in HAND_SCALES:
            tt = cv2.resize(t, None, fx=s, fy=s, interpolation=cv2.INTER_AREA).astype(np.float32)
            if tt.shape[0] >= m.shape[0] or tt.shape[1] >= m.shape[1] or tt.std() < 1e-3:
                continue
            best = max(best, float(cv2.matchTemplate(m, tt, cv2.TM_CCOEFF_NORMED).max()))
    return best >= HAND_THRESHOLD, best


# =============================================================================
# พิกัดบนจอ (OCR) + เดินไปตามพิกัด
# =============================================================================
def _coord_variants(roi):
    for ks in (17, 21, 13):
        yield 255 - tophat_mask(roi, 4, ks, True)
    g = cv2.resize(cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY), None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    _, o = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    yield 255 - o
    yield o


def _parse_coord(text):
    import re
    m = re.findall(r"\d+", text)
    if len(m) >= 3:
        m = m[-2:]                      # เลย์เอาต์ B มีเลขเกาะ/โซนนำหน้า เอาสองกลุ่มท้าย
    if len(m) >= 2 and 4 <= len(m[0]) <= 5 and 4 <= len(m[1]) <= 6:
        return int(m[0]), int(m[1])
    d = "".join(m)
    if len(m) == 1 and len(d) == 9:
        return int(d[:4]), int(d[4:])
    return None


def _ham(a, b):
    return sum(1 for p, q in zip(a, b) if p != q) + abs(len(a) - len(b))


def snap_coords(c, refs=None):
    """ซ่อมเลขพิกัดที่ OCR อ่านเพี้ยนบางหลัก: หาพิกัดใกล้จุดอ้างอิงที่ตัวเลขต่างจากที่อ่านได้น้อยหลักที่สุด
    -> ((x, y), จำนวนหลักที่แก้) | (c, None) ถ้าไม่มีอ้างอิง/อ่านต่างเกินไป (เช่น เทเลพอร์ตไปไกล)"""
    refs = COORD_REFS if refs is None else refs
    if not c or not refs:
        return c, None
    xs, ys, best = f"{c[0]:04d}", f"{c[1]:05d}", None
    r = COORD_SNAP_R
    for rx, ry in refs:
        bx = min((_ham(xs, f"{x:04d}"), abs(x - rx), x) for x in range(max(0, rx - r), rx + r + 1))
        by = min((_ham(ys, f"{y:05d}"), abs(y - ry), y) for y in range(max(0, ry - r), ry + r + 1))
        h = bx[0] + by[0]
        if bx[0] <= 1 and by[0] <= 2 and h <= 3:
            key = (h, bx[1] + by[1])
            if best is None or key < best[0]:
                best = (key, (bx[2], by[2]), h)
    return (best[1], best[2]) if best else (c, None)


MOVE_ACC = [0.0]               # fix86: เวลาเดินสะสมจริง (วินาที) นับเฉพาะตอนดันจอย ไม่นับตอนยืนหมุนกล้อง/ตี
TRUST_REJ = [0]                # fix86: อ่านพิกัดไม่สอดคล้องติดกันกี่ครั้ง (เกิน 3 = กลับไปใช้ระยะตามเวลาแบบเดิม กันติด)
POS_TRUST = [None, 0.0, 0.0]   # fix81 (+fix86 ช่อง 3 = MOVE_ACC ตอนได้ค่า): [(x, y) ตำแหน่งล่าสุดที่เชื่อได้, เวลาที่ได้มา]  OCR ที่อ่านเพี้ยนต้อง "สอดคล้องกับระยะที่เดินได้" จากค่านี้
TRUST_BASE_R = 12.0            # ระยะเผื่อพื้นฐาน (หน่วยพิกัด)
TRUST_V = 1.5                  # ตัวละครเดินได้ไม่เกินกี่หน่วย/วินาที (วัดจริง ~1.2)
TRUST_CAP_R = 120.0            # ระยะเผื่อสูงสุด
TRUST_INIT_AGE = 20.0          # ตอนเริ่ม (--pos) นับว่าตำแหน่งเก่า 20 วิ: เผื่อผู้ใช้พิมพ์พิกัดคลาดเล็กน้อย (~42 หน่วย)


_RAW_RUN = [None, set(), 0]    # coord1: [ส่วนต่างที่แก้, หลักสิบที่เคยเห็น, นับ]


def snap_trust(c, now=None):
    """fix81: ซ่อมเลขพิกัดที่ OCR อ่านเพี้ยน โดยเลือกค่าที่ 'อยู่ในระยะที่เดินได้จากตำแหน่งที่เชื่อล่าสุด' และตัวเลขต่างจากที่อ่านน้อยหลักที่สุด
    (เดิมซ่อมในรัศมี 400 -> เลข 13442 อ่านเป็น 13142 ถือว่าเป็นไปได้ แล้วบอทเดินกลับ 'จุดตั้งต้น' ไกล 300 หน่วย)
    -> (x, y) | None = อ่านไม่สอดคล้องกับตำแหน่งเดิม (ถือว่าอ่านไม่ได้ครั้งนี้)"""
    if not c or POS_TRUST[0] is None:
        return c
    now = time.time() if now is None else now
    tx, ty = POS_TRUST[0]
    # fix86: เดิมระยะเผื่อโตตามเวลานาฬิกา -> ยืนสู้มอน/หมุนกล้อง 30-60 วิ ระยะเผื่อโตเป็น ~90 แล้วยอมรับเลขอ่านผิด
    # (6381 อ่านเป็น 6331 = ห่าง 50) ว่าเป็นไปได้ -> บอทคิดว่าเข้าเขตเมืองแล้วเดินหนีออกจากจุด  ตอนนี้นับเฉพาะเวลาที่เดินจริง
    if TRUST_REJ[0] >= 3:
        el = max(0.0, now - POS_TRUST[1])
    else:
        el = max(0.0, MOVE_ACC[0] - (POS_TRUST[2] if len(POS_TRUST) > 2 else 0.0)) + 1.0
    R = min(TRUST_CAP_R, TRUST_BASE_R + TRUST_V * el)
    ri = int(math.ceil(R))
    xs, ys = f"{c[0]:04d}", f"{c[1]:05d}"
    cx = [(h, x) for x in range(max(0, tx - ri), tx + ri + 1) for h in (_ham(xs, f"{x:04d}"),) if h <= 2]
    cy = [(h, y) for y in range(max(0, ty - ri), ty + ri + 1) for h in (_ham(ys, f"{y:05d}"),) if h <= 2]
    best = None
    for hx, x in cx:
        for hy, y in cy:
            if hx + hy > 3:
                continue
            d = math.hypot(x - tx, y - ty)
            if d > R:
                continue
            key = (hx + hy, d)
            if best is None or key < best[0]:
                best = (key, (x, y))
    # coord1: แก้เลขด้วยส่วนต่างเดิมซ้ำๆ ทั้งที่หลักสิบเปลี่ยนไปแล้ว = ที่อ่านได้ถูก ตำแหน่งที่เชื่ออยู่ต่างหากที่ผิด
    # (อ่านเพี้ยนจริงจะไม่คงส่วนต่างเดิมข้ามหลักสิบ) 26 ธ.ค. 10:19-10:31 เชื่อผิดไป 20-60 หน่วยนาน 12 นาที เดินกลับผิดทาง
    if best is None or best[1] == tuple(c):
        if best is not None:
            _RAW_RUN[:] = [None, set(), 0]
        return best[1] if best else None
    dl = (c[0] - best[1][0], c[1] - best[1][1])
    if dl != _RAW_RUN[0]:
        _RAW_RUN[:] = [dl, set(), 0]
    _RAW_RUN[1].add(tuple(v // 10 for v, e in zip(c, dl) if e))
    _RAW_RUN[2] += 1
    if _RAW_RUN[2] >= 3 and len(_RAW_RUN[1]) >= 2:
        log(f"[พิกัด] อ่านได้ {c[0]},{c[1]} ต่างจากที่เชื่อเท่าเดิม {_RAW_RUN[2]} ครั้ง -> เชื่อค่าที่อ่านได้")
        _RAW_RUN[:] = [None, set(), 0]
        return tuple(c)
    return best[1]


def set_coord_ref(pos):
    COORD_REFS[:] = [tuple(pos), tuple(pos)]
    POS_TRUST[0], POS_TRUST[1] = tuple(pos), time.time() - TRUST_INIT_AGE
    POS_TRUST[2] = MOVE_ACC[0] - TRUST_INIT_AGE                 # fix86: ตอนเริ่มเผื่อผู้ใช้พิมพ์พิกัดคลาด (เท่าเดินมา 20 วิ)
    TRUST_REJ[0] = 0


def load_pos_ref():
    return                                                       # ไม่โหลดพิกัดอ้างอิงเก่า: ย้ายจุดขุดแล้วค่าเก่าทำให้ "ซ่อมเลข" แก้พิกัดที่อ่านถูกให้ผิด
    try:
        with open(POS_REF_FILE, encoding="utf-8") as f:
            d = json.load(f)
        set_coord_ref((int(d["x"]), int(d["y"])))
    except Exception:
        pass


def save_pos_ref():
    if COORD_REFS:
        try:
            with open(POS_REF_FILE, "w", encoding="utf-8") as f:
                json.dump({"x": COORD_REFS[0][0], "y": COORD_REFS[0][1]}, f)
        except Exception:
            pass


def vote_coords(reads):
    """โหวตทีละหลักจากการอ่านหลายรอบ (OCR เพี้ยนบางหลักเป็นครั้งคราว เช่น 14→12) -> (x, y) หรือ None"""
    ok = [r for r in reads if r]
    if not ok:
        return None
    if len(ok) < 3:
        return ok[0]
    strs = [f"{x:04d}{y:05d}" for x, y in ok if 1000 <= x <= 9999 and 10000 <= y <= 99999] or [f"{x:04d}{y:05d}" for x, y in ok if 0 <= x <= 9999 and 0 <= y <= 99999]
    if not strs:
        return ok[0]
    n = max(len(t) for t in strs)
    strs = [t for t in strs if len(t) == n] or strs
    digs = "".join(Counter(t[i] for t in strs).most_common(1)[0][0] for i in range(len(strs[0])))
    return int(digs[:4]), int(digs[4:])


TRUST_FAST, _FAST_OK = False, [False]
DIAG_JUMP = 200                # jump1: หลังเดินเฉียง ระยะเพิ่มเกินนี้ (พิกเซลที่จอ 720) = เล็งผิดก้อน หาใหม่


def read_coords_once(fr):
    """อ่านพิกัด แล้วซ่อมเลขเพี้ยนด้วยจุดอ้างอิง (ถ้ามี) -> (x, y) หรือ None"""
    try:
        c = _read_coords_raw(fr)
    except Exception as e:                                   # อ่านพิกัดพัง (OCR/ภาพจอเพี้ยน): ไม่ให้บอทล้ม ถือว่าอ่านไม่ได้ครั้งนี้
        import traceback
        _n = globals().get("_COORD_ERR_N", 0) + 1
        globals()["_COORD_ERR_N"] = _n
        if _n <= 5:
            log(f"[พิกัด] อ่านพังชั่วคราว: {type(e).__name__}: {e} | " + traceback.format_exc()[-600:].replace("\n", " / "))
        return None
    if c and TRUST_FAST and _FAST_OK[0] and POS_TRUST[0] is not None \
            and math.hypot(c[0] - POS_TRUST[0][0], c[1] - POS_TRUST[0][1]) <= 15 + 3.5 * max(0.0, time.time() - POS_TRUST[1]):
        c2 = c                                               # crystal23: อ่านชัดทุกหลักและเดินถึงได้จริง ไม่ต้อง "ซ่อม" (26 ธ.ค. 21:06 หนีไกล 38 ช่อง แล้วเลขจริงถูกแก้ผิด เดินหลง)
        TRUST_REJ[0] = 0
        POS_TRUST[0], POS_TRUST[1], POS_TRUST[2] = c2, time.time(), MOVE_ACC[0]
        if COORD_REFS:
            COORD_REFS[0] = c2
        return c2
    if c and POS_TRUST[0] is not None:
        c2 = snap_trust(c)
        TRUST_REJ[0] = TRUST_REJ[0] + 1 if c2 is None else 0
        if c2 is None:
            log(f"[พิกัด] อ่านได้ {c[0]},{c[1]} แต่ไม่สอดคล้องกับตำแหน่งล่าสุด {POS_TRUST[0][0]},{POS_TRUST[0][1]} (เกินระยะที่เดินได้) -> ไม่เชื่อ")
            return None
        if c2 != c:
            log(f"[พิกัด] ซ่อมเลข {c[0]},{c[1]} -> {c2[0]},{c2[1]} (ตามตำแหน่งล่าสุด)")
        POS_TRUST[0], POS_TRUST[1], POS_TRUST[2] = c2, time.time(), MOVE_ACC[0]
        if COORD_REFS:
            COORD_REFS[0] = c2
        return c2
    if c and COORD_REFS:
        c2, h = snap_coords(c)
        if h is not None:
            if h:
                log(f"[พิกัด] ซ่อมเลข {c[0]},{c[1]} -> {c2[0]},{c2[1]} ({h} หลัก)")
            if h <= 2:
                COORD_REFS[0] = c2                    # จุดอ้างอิงขยับตามตัวละคร
            return c2
    return c


# digits1: เลขพิกัดเป็นตัวอักษรกว้างเท่ากัน อยู่ตำแหน่งเดิมเสมอ -> เทียบรูปเลข 0-9 ตรงช่องเลย (~10-30 มิลลิวินาที แทน tesseract 27 ครั้ง ~8 วิ)
DIGIT_CX = (5.9, 18.3, 30.7, 43.1, 67.4, 79.8, 92.2, 104.6, 117.0)      # กลางช่องเลขทั้ง 9 ตัวใน ROI 146x32
DIGIT_CX_BIG = (5.9, 18.3, 30.7, 43.1, 55.5, 79.8, 92.2, 104.6, 117.0)
DIGIT_MIN, DIGIT_MARGIN = 0.80, 0.04       # คะแนนต่ำสุด/ห่างจากอันดับสองของทุกหลัก (ภาพจริง 15 ภาพ: >= 0.85 / >= 0.07) ไม่ถึง = ใช้ OCR เดิม
_DIGITS = [None]


def read_coords_fast(fr):
    """-> (x, y) หรือ None (ไม่มั่นใจ)"""
    try:
        if _DIGITS[0] is None:
            _DIGITS[0] = np.load(os.path.join(BASE_DIR, "icons", "coord_digits.npy"))
        roi = fr.crop(LAYOUT_ROI["C"]["coords"])
        if roi is None or roi.size == 0:
            return None
        S, hw, pad = 4, 6.2, 8
        g = cv2.resize(roi, (146 * S, 32 * S), interpolation=cv2.INTER_CUBIC).min(axis=2)
        th = cv2.morphologyEx(g, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))).astype(np.float32)
        q = np.pad(th, 40)
        big = bool(COORD_REFS) and COORD_REFS[0][0] >= 10000                 # crystal3: ทะเลทราย x 5 หลัก y 4 หลัก (11442, 9325) เดิมอ่านแบบเร็วไม่ได้ ตกไป OCR ช้า 12 วิ/ครั้ง
        w, out = int(2 * hw * S), ""
        for cx in (DIGIT_CX_BIG if big else DIGIT_CX):
            x0 = 40 + int(round((cx - hw) * S)) - pad
            c = q[40 + 5 * S - pad:40 + 26 * S + pad, x0:x0 + w + 2 * pad]
            sc = [float(cv2.matchTemplate(c, t, cv2.TM_CCOEFF_NORMED).max()) for t in _DIGITS[0]]
            o = np.argsort(sc)[::-1]
            if sc[o[0]] < DIGIT_MIN or sc[o[0]] - sc[o[1]] < DIGIT_MARGIN:
                return None
            out += str(int(o[0]))
        x, y = (int(out[:5]), int(out[5:])) if big else (int(out[:4]), int(out[4:]))
        return (x, y) if (x >= 10000 and y >= 1000 if big else x >= 1000 and y >= 10000) else None
    except Exception as e:
        log(f"[พิกัด] อ่านแบบเร็วพลาด {e!r}")
        return None


def _read_coords_raw(fr):
    """อ่านพิกัด 'x, y': (1) อ่านทีละตัวเลขแล้วโหวต (2) ทั้งบรรทัดหลายแบบแล้วโหวต -> (x, y) หรือ None"""
    c = read_coords_fast(fr)
    _FAST_OK[0] = bool(c)
    if c:
        _LAST_LAYOUT[0] = "C"
        return c
    if not HAS_TESS:
        return None
    for lay in layouts_to_try():
        roi = fr.crop(LAYOUT_ROI[lay]["coords"])
        if roi.size == 0:
            continue
        c = read_digits_by_glyph(roi)
        if c:
            _LAST_LAYOUT[0] = lay
            return c
        votes = []
        for v in _coord_variants(roi):
            c = _parse_coord(tess(v, "0123456789,. "))
            if c:
                votes.append(c)
        if votes:
            best, n = Counter(votes).most_common(1)[0]
            if n >= 2 or len(set(votes)) == 1:
                _LAST_LAYOUT[0] = lay
                return best
    return None


# =============================================================================
# กล้อง: วัดการหมุนจากการขยับของฉาก (phase correlation) แล้วควบคุมแบบวงปิด
# =============================================================================
def scene_gray(fr):
    x1, y1, x2, y2 = fr.box(CAM_SCENE_ROI)
    g = cv2.cvtColor(fr.img[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(g, (5, 5), 0).astype(np.float32)


def scene_shift(a, b):
    """ฉากใน b ขยับเทียบกับ a -> (dx, dy, ความมั่นใจ)  dx บวก = เนื้อฉากเลื่อนขวา = กล้องหันซ้าย / dy = เงย-ก้ม"""
    if a.shape != b.shape:                                   # จับภาพได้คนละขนาด (จอกำลังเปลี่ยน/สลับหน้าต่าง) ปรับให้เท่ากันก่อน กัน error
        b = cv2.resize(b, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_AREA)
    win = cv2.createHanningWindow((a.shape[1], a.shape[0]), cv2.CV_32F)
    (dx, dy), resp = cv2.phaseCorrelate(a, b, win)
    return float(dx), float(dy), float(resp)


class Camera:
    """ratio = ฉากขยับแนวนอนกี่ px ต่อการลากนิ้ว 1 px (มีเครื่องหมาย วัดจริง)
    axis = ลากแนวไหนของจอแนวนอนแล้วกล้อง 'หมุนซ้าย-ขวา' ("x" ลากซ้าย-ขวา / "y" ลากขึ้น-ลง) วัดเอง
    (บางเครื่องลากแนวนอนแล้วกล้องเงย-ก้มแทน จึงต้องลองทั้งสองแกน)"""

    def __init__(self, dev):
        self.dev = dev
        self.ratio = None
        self.ratio_dir = {}                           # อัตราแยกทิศลาก (+1/-1): กล้องหมุนซ้ายกับขวาได้ไม่เท่ากัน เรียนรู้จากผลจริง
        self.axis = "x"
        self.ok = False

    def _snap(self):
        fr = self.dev.grab()
        if fr is None:
            raise Stop("จับภาพหน้าจอไม่ได้ (เช็คสิทธิ์รูท / su)")
        return fr

    def _drag_axis(self, d, axis, ms=None):
        if axis == "x":
            self.dev.camera_drag(d, 0, ms or CAM_DRAG_MS)
        else:
            self.dev.camera_drag(0, d, ms or CAM_DRAG_MS)

    def settle(self, tries=14, base=None):
        """รอให้ฉากนิ่ง (เกม RPG มีดีเลย์: สั่งแล้วภาพเพิ่งเริ่มขยับช้า + กล้องมีแรงเฉื่อย)
        base = ภาพก่อนลาก: ถ้าให้มา จะรอจนฉากเริ่มขยับก่อน (สูงสุด ~2.5วิ) แล้วค่อยรอให้นิ่งติดกัน 2 รอบ
        -> ภาพฉากตอนนิ่ง"""
        prev = scene_gray(self._snap())
        moved = base is None
        calm = 0
        for i in range(tries):
            nap(0.25)
            cur = scene_gray(self._snap())
            dx, dy, _ = scene_shift(prev, cur)
            if not moved:
                bx, by, _ = scene_shift(base, cur)
                if abs(bx) >= 3 or abs(by) >= 3:
                    moved = True
            prev = cur
            if not moved and i >= 4:                             # turn1: กลางคืนวัดการขยับไม่ได้ รอต่อก็ไม่เห็น (เดิมรอครบ 14 รอบ = 10 วิ ต่อการหมุน 1 ครั้ง)
                break
            if moved and abs(dx) < 1.5 and abs(dy) < 1.5:
                calm += 1
                if calm >= 2:
                    break
            else:
                calm = 0
        return prev

    def drag(self, d, axis=None, ms=None):
        """ลากกล้อง d px ตามแกน -> (ฉากขยับแนวนอน px, แนวตั้ง px) วัดหลังฉากนิ่งแล้ว (รอดีเลย์ของเกมด้วย)"""
        a = scene_gray(self._snap())
        self._drag_axis(d, axis or self.axis, ms)
        nap(0.3)
        dx, dy, _ = scene_shift(a, self.settle(base=a))
        if self.ratio and abs(d) >= 40 and abs(dx) >= 8 and abs(dx) >= 1.5 * abs(dy) and (axis or self.axis) == self.axis:
            r = dx / d
            if r * self.ratio > 0 and 0.5 <= abs(r / self.ratio) <= 2.0:
                k = 1 if d > 0 else -1
                old = self.ratio_dir.get(k)
                self.ratio_dir[k] = r if old is None else 0.6 * old + 0.4 * r
        return dx, dy

    def try_calibrate(self, verbose=True):
        """ลองลากสองแกน (ซ้าย-ขวา แล้วขึ้น-ลง) หาแกนที่ทำให้ฉากเลื่อนแนวนอน (= หมุนกล้อง)"""
        for axis in ("x", "y"):
            rs, pitch = [], 0.0
            for d in (-140, 140, -140, 140):
                dx, dy = self.drag(d, axis)
                pitch = max(pitch, abs(dy))
                if verbose:
                    log(f"[กล้อง] ลาก{'ซ้าย-ขวา' if axis == 'x' else 'ขึ้น-ลง'} {d:+d}px -> ฉากขยับ แนวนอน {dx:+.0f} แนวตั้ง {dy:+.0f}")
                if abs(dx) >= CAM_MIN_SHIFT and abs(dx) >= 1.5 * abs(dy):
                    rs.append(dx / d)
            pos, neg = [r for r in rs if r > 0], [r for r in rs if r < 0]
            if len(rs) >= 3 and (not pos or not neg):
                self.ratio, self.axis, self.ok = float(np.median(rs)), axis, True
                return True
            if verbose and pitch >= CAM_MIN_SHIFT:
                log(f"[กล้อง] แกน{'ซ้าย-ขวา' if axis == 'x' else 'ขึ้น-ลง'} = เงย/ก้ม (ฉากขยับแนวตั้ง {pitch:.0f}px) ไม่ใช่หมุนซ้ายขวา")
        return False

    def calibrate(self, backends=None):
        """ลองหลายวิธีสั่งลาก (input/sendevent, ช้า/เร็ว) จนกว่ากล้องจะหมุนซ้ายขวา แล้วจำค่าที่ใช้ได้"""
        global CAM_DRAG_MS
        combos = backends or [("input", 380), ("input", 700), ("sendevent", 600), ("input", 200)]
        for be, ms in combos:
            TOUCH_BACKEND["camera"] = be
            CAM_DRAG_MS = ms
            log(f"[กล้อง] ลองวิธี {be} ลาก {ms}ms")
            if self.try_calibrate():
                log(f"[กล้อง] ✅ หมุนซ้ายขวาได้ ({be}, {ms}ms, ลากแนว{'นอน' if self.axis == 'x' else 'ตั้ง'}) ลาก 100px -> ฉากขยับ {self.ratio * 100:+.0f}px")
                self.save()
                return True
            if not getattr(self, "_asked", False) and self.ask_trust():     # วัดวิธีแรกไม่ได้: ถามผู้ใช้ก่อนลองวิธีอื่นที่ช้า
                return True
        log("[กล้อง] ❌ กล้องไม่หมุนซ้ายขวาทุกวิธี -> บอทจะหามองหินด้วยการเดินแทน")
        TOUCH_BACKEND["camera"] = "none"
        self.ok = False
        return False

    def save(self):
        os.makedirs(DEBUG_DIR, exist_ok=True)
        with open(CAM_FILE, "w") as f:
            json.dump({"v": 2, "backend": TOUCH_BACKEND["camera"], "ms": CAM_DRAG_MS, "ratio": self.ratio, "axis": self.axis}, f)

    def load(self):
        global CAM_DRAG_MS
        try:
            d = json.load(open(CAM_FILE))
            if d.get("v") != 2:
                return False                        # ไฟล์เก่า (ยังไม่รู้เรื่องแกน) -> วัดใหม่
            TOUCH_BACKEND["camera"], CAM_DRAG_MS, self.ratio, self.axis = d["backend"], d["ms"], d["ratio"], d["axis"]
            self.ok = abs(self.ratio) > 1e-3 and TOUCH_BACKEND["camera"] != "none"
            return self.ok
        except Exception:
            return False

    def verify(self):
        """หมุนกล้องซ้าย แล้วหมุนกลับขวา (วัดทุกครั้งหลังฉากนิ่ง) เช็กว่ายังหมุนได้ และกลับที่เดิมไหม -> True/False"""
        prev = self.ratio                                 # ค่าที่ใช้ได้จริงมาก่อน
        for attempt in range(2):
            start = scene_gray(self._snap())
            rs = []
            for d in (-110, 110):
                dx, dy = self.drag(d)
                ui(f"🎥 หมุนทดสอบ {'ซ้าย' if d < 0 else 'ขวา'} → ฉากขยับ {dx:+.0f}px")
                if abs(dx) >= CAM_MIN_SHIFT and abs(dx) >= 1.5 * abs(dy):
                    rs.append(dx / d)
            rx, _, _ = scene_shift(start, self.settle())
            log(f"[กล้อง] ไป-กลับแล้ว คลาดจากจุดเดิม {rx:+.0f}px (รอบ {attempt + 1})")
            if prev and len(rs) == 2 and not all(CAM_RATIO_OK[0] <= r_ / prev <= CAM_RATIO_OK[1] for r_ in rs):
                # cam1: ยืนข้างบ้าน/ฉากมีแต่หญ้า วัดได้ -21/+13px (ควร +122/-122) แล้วเอาไปใช้ -> หันผิดทิศ เดินวน (27 ธ.ค. 16:14)
                log(f"[กล้อง] วัดได้ {rs[0]:+.2f}/{rs[1]:+.2f} ต่างจากค่าที่ใช้ได้ {prev:+.2f} มาก = วัดพลาด ไม่ใช้")
                rs = []
            if len(rs) == 2 and rs[0] * rs[1] > 0:
                if prev and not 0.8 <= float(np.median(rs)) / prev <= 1.25:      # cam3: ใช้ได้แต่คลาด -> ไม่ขยับค่าหลักไกลเกิน
                    self.ratio, self.ratio_dir = prev, {}
                    return True
                self.ratio = float(np.median(rs))
                self.ratio_dir = {-1: rs[0], 1: rs[1]}                 # ลากซ้าย(-110)/ขวา(+110) ได้อัตราไม่เท่ากัน เก็บแยกทิศ
                return True
            if attempt == 0:
                ui("🎥 วัดไม่ชัด ลองหมุนทดสอบอีกรอบ")
        if prev:
            self.ratio, self.ratio_dir = prev, {}
            ui(f"🎥 วัดไม่ชัด → ใช้อัตราเดิม {prev:+.2f}")
            return True
        return False

    def ensure(self):
        if getattr(self.dev, "dry", False):
            return False
        if self.load():
            log(f"[กล้อง] ใช้ค่าที่วัดไว้ ({TOUCH_BACKEND['camera']}, {CAM_DRAG_MS}ms, แกน {self.axis}, อัตรา {self.ratio:+.2f})")
            if self.verify():
                return True
            if self.ask_trust():
                return True
            ui("🎥 ค่าที่จำไว้ใช้ไม่ได้ → วัดกล้องใหม่")
            self.ok = False
        return self.calibrate()

    def ask_trust(self):
        """วัดกล้องไม่ได้ (ฉากขยับ ~0px) -> ถามผู้ใช้ว่ากล้องหมุนจริงไหม y = หมุนจริงแต่บอทอ่านไม่ออก -> เชื่อ ใช้อัตราที่จำไว้/ค่าเริ่มต้น ไม่ต้องวัดซ้ำให้ช้า"""
        self._asked = True
        if self.ratio is not None and abs(self.ratio) >= 0.3:
            ui(f"🎥 วัดไม่ชัด (ฉากมืด/ไม่มีอะไรให้จับ) แต่เคยวัดไว้แล้ว (อัตรา {self.ratio:+.2f}) → เชื่อค่าเดิม ไม่ถาม")
            self.ok = True
            self.save()
            return True
        ans = ask_yn("กล้องในเกมหมุนจริงไหม? y=หมุนจริง (บอทอ่านไม่ออก ข้ามการวัด) / n=ไม่หมุน (ให้วัดใหม่)")
        if ans != "y":
            return False
        if self.ratio is None or abs(self.ratio) < 0.3:
            self.ratio = CAM_DEFAULT_RATIO
        self.ok = True
        ui(f"🎥 เชื่อผู้ใช้: กล้องหมุนได้ (อัตรา {self.ratio:+.2f})")
        self.save()
        return True

    def sweep_left(self):
        """หมุนกล้องไปทางซ้าย 1 ก้าว (ฉากเลื่อนไปทางขวา) -> ฉากขยับจริงกี่ px"""
        d = math.copysign(min(CAM_DRAG_PX, CAM_MAX_SHIFT / abs(self.ratio)), self.ratio)
        sh, _ = self.drag(d)
        if abs(sh) < CAM_MIN_SHIFT:
            log("[กล้อง] ลากแล้วฉากไม่หมุน")
        return sh

    @staticmethod
    def _sky_frac(img):
        """สัดส่วนท้องฟ้า(ฟ้า/เมฆขาว) ในครึ่งบนของภาพ — ก้มกล้องถูกทิศต้องไม่เพิ่ม"""
        img = getattr(img, "img", img)                      # รับได้ทั้งภาพและ Frame
        h = img.shape[0]
        hsv = cv2.cvtColor(img[int(h * 0.12):int(h * 0.5)], cv2.COLOR_BGR2HSV)
        H, S, V = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        sky = ((H >= 90) & (H <= 130) & (S >= 35) & (V >= 150)) | ((S < 40) & (V > 215))
        return float(sky.mean())

    def tilt_down(self, px=NAME_TILT_PX):
        """ก้มกล้องลง 1 ระยะ (ลากแกนตั้งฉากกับแกนหมุนซ้ายขวา) ทิศวัดเอง: ก้ม = ฉากเลื่อนขึ้น -> คืนระยะที่ลากจริง (มีเครื่องหมาย) หรือ 0 ถ้าทำไม่ได้"""
        pa = "y" if self.axis == "x" else "x"
        sign = getattr(self, "pitch_sign", None) or 1
        for _ in range(2):
            im0 = self._snap()
            a = scene_gray(im0)
            try:
                sky0 = self._sky_frac(im0)
            except Exception:
                sky0 = 0.0
            self._drag_axis(sign * px, pa)
            nap(0.35)
            try:
                im1 = self._snap()
                _, dy, _ = scene_shift(a, scene_gray(im1))
                sky1 = self._sky_frac(im1)
            except Exception as e:                           # พลาดกลางทาง: ลากกลับ ไม่ทิ้งกล้องก้มค้าง
                log(f"[กล้อง] วัดตอนก้มพลาด {e} -> ลากกลับ")
                self._drag_axis(-sign * px, pa)
                nap(0.3)
                return 0
            log(f"[กล้อง] ก้ม ลาก {sign * px:+d}px -> ฉากขยับแนวตั้ง {dy:+.0f} ฟ้า {sky0:.2f}->{sky1:.2f}")
            if sky1 > sky0 + 0.06:                          # ท้องฟ้าเพิ่ม = เงยขึ้นผิดทิศ -> ลากกลับ ลองทิศตรงข้าม
                self._drag_axis(-sign * px, pa)
                nap(0.3)
                sign = -sign
                continue
            if dy < -CAM_MIN_SHIFT:
                self.pitch_sign = sign
                return sign * px
            if abs(dy) < CAM_MIN_SHIFT and getattr(self, "pitch_sign", None) and getattr(self, "_from_floor", 0) >= px:
                self._from_floor -= px                    # pitch6: กลางคืนวัดการขยับไม่ได้ แต่รู้ว่ากล้องอยู่เหนือจุดก้มสุดพอ = ก้มไปจริง ต้องคืนกล้องทีหลัง
                return sign * px
            if abs(dy) < CAM_MIN_SHIFT and abs(sky1 - sky0) < 0.03:
                log("[กล้อง] ลากก้มแล้วภาพไม่ขยับ (ก้มสุด/ชนขีดจำกัด) -> ไม่ลากกลับ (เดิมลากกลับทำให้กล้องเงยขึ้นเองทุกครั้ง)")
                return 0                                  # fix84
            self._drag_axis(-sign * px, pa)               # ทิศผิด/ไม่ขยับ: ลากกลับแล้วลองทิศตรงข้าม
            nap(0.3)
            if abs(dy) < CAM_MIN_SHIFT:
                return 0
            sign = -sign
        return 0

    def reset_pitch(self, extra=0):
        """fix87: กล้องค่อยๆ ก้มลงสุด (เกม/การก้มหาแร่) จนมองเห็นแค่พื้นรอบตัว แร่ที่อยู่ห่างออกไปไม่อยู่ในภาพ
        -> ลากก้มให้สุดก่อน (จุดอ้างอิงแน่นอน) แล้วเงยขึ้นระยะคงที่ ได้มุมเดิมทุกรอบ ไม่ว่าก่อนหน้านี้กล้องอยู่มุมไหน"""
        if not getattr(self, "ok", False) or not PITCH_RESET:
            return False
        sign = getattr(self, "pitch_sign", None)
        if not sign:                                    # ยังไม่รู้ว่าลากทางไหนคือก้ม: ให้ tilt_down วัดก่อน
            try:
                d0 = self.tilt_down()
            except Exception:
                d0 = 0
            sign = getattr(self, "pitch_sign", None)
            if not sign:                                # fix89: ก้มสุดอยู่แล้ว ลากก้มเลยไม่ขยับ วัดทิศไม่ได้ -> ใช้ทิศที่วัดได้ประจำบนเครื่องนี้ (+ = ก้ม)
                sign = 1
                self.pitch_sign = 1
                log("[กล้อง] วัดทิศก้มไม่ได้ (ก้มสุดอยู่แล้ว) ใช้ +1 = ก้ม")
        pa = "y" if self.axis == "x" else "x"
        left = PITCH_FLOOR_PX
        while left > 0:
            step = min(220, left)
            self._drag_axis(sign * step, pa)
            left -= step
            nap(0.15)
        nap(0.3)
        if PITCH_CAL and not getattr(self, "_pcal", False):     # วัดครั้งเดียวต่อการรัน: ถ่ายภาพทุกระดับมุมไว้เลือกค่า
            self._pcal = True
            done = 0
            for lv in PITCH_CAL:
                self._drag_axis(-sign * (lv - done), pa)
                done = lv
                nap(0.6)
                try:
                    save_event(f"pitch{lv}", self._snap())
                except Exception as e:
                    log(f"[กล้อง] เก็บภาพวัดมุมพลาด {e!r}")
            left = PITCH_FLOOR_PX
            while left > 0:
                self._drag_axis(sign * 220, pa)
                left -= 220
                nap(0.15)
        up = total_up = PITCH_STD_UP + int(extra)
        self._from_floor = total_up
        part = up / math.ceil(up / 140.0)                       # แบ่งเท่าๆ กัน (เศษสั้นๆ < 16px นิ้วไม่ติด = มุมเพี้ยน)
        while up > 1:
            step = part
            self._drag_axis(-sign * step, pa)
            up -= step
            nap(0.15)
        nap(0.35)
        try:
            sky = self._sky_frac(self._snap())
            log(f"[กล้อง] ตั้งมุมใหม่: ก้มสุดแล้วเงย {total_up}px -> ฟ้า {sky:.2f}")
        except Exception:
            pass
        return True

    def level_pitch(self):
        """fix84: กล้องเงยสูงเกิน (เกมเด้งมุมเองตอนตี/ชนของ) เห็นแร่ยาก เดินยาก -> ก้มลงทีละนิดจนท้องฟ้าไม่เกิน SKY_HI
        วัดจากสัดส่วนท้องฟ้า ทำได้เฉพาะตอนฟ้าสว่าง (มืด/เช้ามืดวัดไม่ได้ = ไม่ทำอะไร) -> คืนจำนวน px ที่ก้มไป"""
        if not getattr(self, "ok", False):
            return 0
        now = time.time()
        if now - getattr(self, "_level_t", 0.0) < 6.0:
            return 0
        self._level_t = now
        pa = "y" if self.axis == "x" else "x"
        sign = getattr(self, "pitch_sign", None) or 1
        total = 0
        for _ in range(LEVEL_MAX_STEPS):
            try:
                s0 = self._sky_frac(self._snap())
            except Exception:
                return total
            if s0 <= SKY_HI:
                break
            self._drag_axis(sign * LEVEL_STEP_PX, pa)
            nap(0.4)
            try:
                s1 = self._sky_frac(self._snap())
            except Exception:
                return total
            log(f"[กล้อง] ปรับมุม: ท้องฟ้า {s0:.2f} -> {s1:.2f} (ลาก {sign * LEVEL_STEP_PX:+d}px)")
            if s1 > s0 + 0.05:                                  # เงยขึ้นผิดทิศ: ลากกลับแล้วสลับทิศ
                self._drag_axis(-sign * LEVEL_STEP_PX, pa)
                nap(0.3)
                sign = -sign
                self.pitch_sign = sign
                continue
            if s1 >= s0 - 0.01:                                 # ไม่ลดลง (ก้มสุดแล้ว/ภาพขาวไม่ใช่ฟ้า) หยุด
                break
            self.pitch_sign = sign
            total += sign * LEVEL_STEP_PX
        if total:
            ui("🎥 กล้องเงยสูงไป → ก้มลงให้เห็นพื้น")
        return total

    def tilt_up(self, px=NAME_TILT_PX):
        """เงยกล้องขึ้นมองไกล (ตรงข้ามกับ tilt_down) -> คืนระยะที่ลากจริง (มีเครื่องหมาย) หรือ 0 ถ้าทำไม่ได้"""
        if not getattr(self, "pitch_sign", None):
            d0 = self.tilt_down()                              # ให้ tilt_down วัดทิศก้ม/เงยก่อน แล้วคืนกล้อง
            if not d0:
                return 0
            self.tilt_restore(d0)
        s = -self.pitch_sign
        self._drag_axis(s * px, "y" if self.axis == "x" else "x")
        nap(0.35)
        return s * px

    def tilt_restore(self, done):
        """เงยกลับจุดเดิมหลัง tilt_down"""
        if done:
            self._drag_axis(-done, "y" if self.axis == "x" else "x")
            nap(0.3)

    def turn_left_blind(self, shift_px):
        """หมุนกล้องไปทางซ้ายให้ฉากเลื่อนประมาณ shift_px โดยไม่วัดซ้ำ (เร็ว) ลากทีละไม่เกิน CAM_DRAG_PX*1.5"""
        total = shift_px / abs(self.ratio)
        chunk = CAM_DRAG_PX * 1.5
        sgn = 1 if self.ratio > 0 else -1
        while total > 1:
            d = min(chunk, total)
            self._drag_axis(sgn * d, self.axis)
            total -= d
            nap(0.15)

    def turn_right_blind(self, shift_px):
        """หมุนกล้องไปทางขวา (ตรงข้าม turn_left_blind) ให้ฉากเลื่อนประมาณ shift_px โดยไม่วัดซ้ำ"""
        total = shift_px / abs(self.ratio)
        chunk = CAM_DRAG_PX * 1.5
        sgn = -1 if self.ratio > 0 else 1
        while total > 1:
            d = min(chunk, total)
            self._drag_axis(sgn * d, self.axis)
            total -= d
            nap(0.15)

    def turn_by(self, shift_px, ms=None):
        """หมุนให้ฉากขยับ shift_px (บวก = กล้องหันซ้าย / ลบ = หันขวา) -> ฉากขยับจริงกี่ px"""
        shift_px = max(-CAM_MAX_SHIFT, min(CAM_MAX_SHIFT, shift_px))
        k = 1 if shift_px / self.ratio > 0 else -1
        d = shift_px / (self.ratio_dir.get(k) or self.ratio)
        d = max(-CAM_DRAG_PX, min(CAM_DRAG_PX, d))
        if abs(d) < 12:
            d = math.copysign(12, d)
        sh, _ = self.drag(d, ms=ms)
        return sh


TOWN_AHEAD = 25                   # town1: แร่ที่ยังเห็นไกล (> TOWN_FAR พิกเซล) หลังลากยาวแล้ว อยู่ห่างอย่างน้อยเท่านี้ (27 ธ.ค. 07:18 เดิน 26 หน่วย ระยะในภาพลดแค่ 309->262)
TOWN_FAR = 270


def heads_to_forbid(p0, p1, ahead=TOWN_AHEAD):
    """town1: เดินจาก p0 มา p1 แล้วถ้าเดินต่อทิศเดิมอีก TOWN_AHEAD หน่วยจะเข้าเขตต้องห้าม (เมือง) ไหม"""
    if not p0 or not p1:
        return False
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    d = math.hypot(dx, dy)
    if not 3 <= d <= 40:                                       # ยังไม่ขยับ / เลขอ่านเพี้ยน
        return False
    x, y = p1[0] + dx / d * ahead, p1[1] + dy / d * ahead
    return any(x1 <= x <= x2 and y1 <= y <= y2 for x1, y1, x2, y2 in AREA_FORBID)


_T_LOAD = time.time()             # reload1: เวลาที่โหลดโค้ดชุดนี้


def reload_cmd(argv, pos, t_load, mtime=os.path.getmtime):
    """reload1: มีโค้ดใหม่ลงเครื่องหลังเริ่มรันไหม -> คำสั่งเริ่มตัวเองใหม่ (เปลี่ยน --pos เป็น pos) | None"""
    files = [os.path.join(BASE_DIR, f) for f in ("rock_loop.py", "iron_ore.py")] + [os.path.abspath(argv[0])]
    if max(mtime(f) for f in files) <= t_load + 1:
        return None
    for f in files:                                            # ไฟล์เสีย/ลงไม่ครบ = ใช้ชุดเดิมต่อ
        with open(f, encoding="utf-8") as h:
            compile(h.read(), f, "exec")
    a = list(argv)
    if "--pos" not in a or a.index("--pos") + 1 >= len(a):
        return None
    a[a.index("--pos") + 1] = f"{pos[0]},{pos[1]}"
    return [sys.executable] + a


def area_state(c, home):
    """fix79: พิกัดนี้ยังอยู่ในพื้นที่ขุดไหม -> (ระดับ, เหตุผล): 0 ปกติ / 1 ห่างเกิน PULL_BACK (ดึงกลับต้นรอบ) / 2 ห่างเกิน AREA_RADIUS (หลุด) / 3 เขตต้องห้าม (หยุด)"""
    if not c or not home:
        return 0, ""
    for x1, y1, x2, y2 in AREA_FORBID:
        if x1 <= c[0] <= x2 and y1 <= c[1] <= y2 and not (x1 <= home[0] <= x2 and y1 <= home[1] <= y2):
            return 3, "เข้าเขตเมือง/ป่า (ต้องห้าม)"
    for ex, ey, er in AREA_EXTRA:                              # area2: ทุ่งแร่ที่ติดกัน = อยู่ในพื้นที่ขุดด้วย
        if math.hypot(c[0] - ex, c[1] - ey) <= er and math.hypot(home[0] - ex, home[1] - ey) <= 110:
            return 0, ""
    d = math.hypot(c[0] - home[0], c[1] - home[1])
    if d > AREA_RADIUS:
        return 2, f"ห่างจุดขุด {d:.0f} หน่วย (เกิน {AREA_RADIUS})"
    if d > PULL_BACK:
        return 1, f"ห่างจุดขุด {d:.0f} หน่วย (เกิน {PULL_BACK})"
    return 0, ""


class Nav:
    """เดินไปตามพิกัด: เรียนรู้ก่อนว่า 'ดันจอยขึ้น/ขวา' พิกัดเปลี่ยนทางไหนเท่าไร (กล้องไม่หมุน ทิศจึงคงที่)"""

    def __init__(self, dev):
        self.dev = dev
        self.last = None
        self.M = None            # คอลัมน์ f (เดินหน้า), r (เดินขวา) หน่วยพิกัดต่อการดัน CAL_MS
        self.speed = None        # หน่วยพิกัดต่อ ms

    def grab(self):
        fr = self.dev.grab()
        if fr is None:
            raise Stop("จับภาพหน้าจอไม่ได้ (เช็คสิทธิ์รูท / su)")
        return fr

    def read(self, tries=4):
        """อ่านพิกัด (โหวต 3 ภาพ) กรองค่ากระโดดผิดปกติ: ถ้าอ่านได้ค่าใหม่ที่ไกลจากค่าก่อน แต่สองรอบติดกันตรงกันเอง
        = ตัวละครวาร์ป/ค่าอ้างอิงเดิมผิด -> ยอมรับค่าใหม่ (ของเดิมจะปฏิเสธไปเรื่อยๆ จนอ่านไม่ได้)"""
        cand = None
        for _ in range(tries):
            c = vote_coords([read_coords_once(self.grab()) for _ in range(3)])
            if c and (self.last is None or math.hypot(c[0] - self.last[0], c[1] - self.last[1]) <= COORD_MAX_JUMP):
                self.last = c
                return c
            if c and cand and math.hypot(c[0] - cand[0], c[1] - cand[1]) <= 6:
                log(f"[พิกัด] ค่าใหม่ {c} ไกลจากเดิม {self.last} แต่อ่านซ้ำตรงกัน -> ยอมรับ (วาร์ป/ค่าเดิมผิด)")
                self.last = c
                set_coord_ref(c)
                return c
            cand = c or cand
            nap(0.4)
        return None

    def read_stable(self, timeout=5.0):
        """พิกัดบนจอดีเล: อ่านซ้ำจนสองครั้งติดกันเท่ากัน"""
        t0, prev = time.time(), None
        nap(COORD_SETTLE)
        while time.time() - t0 < timeout:
            c = self.read(tries=2)
            if c and c == prev:
                return c
            prev = c or prev
            nap(0.5)
        return prev

    def calibrate(self):
        p0 = self.read_stable()
        if not p0:
            log("[พิกัด] อ่านพิกัดไม่ได้ (เช็ค ROI['coords'] ด้วย calibrate / ติดตั้ง tesseract)")
            return False
        self.dev.joystick(0, -1, CAL_MS)
        p1 = self.read_stable()
        self.dev.joystick(1, 0, CAL_MS)
        p2 = self.read_stable()
        if not p1 or not p2:
            return False
        f = (p1[0] - p0[0], p1[1] - p0[1])
        r = (p2[0] - p1[0], p2[1] - p1[1])
        nf, nr = math.hypot(*f), math.hypot(*r)
        det = f[0] * r[1] - r[0] * f[1]
        log(f"[พิกัด] เรียนรู้ทิศ: เดินหน้า -> พิกัดเปลี่ยน {f} | เดินขวา -> {r}")
        if nf < 2 or nr < 2 or abs(det) < 0.25 * nf * nr:
            log("[พิกัด] เรียนรู้ทิศไม่สำเร็จ (ติดสิ่งกีดขวาง/ขยับน้อย) จะลองใหม่ที่จุดอื่น")
            return False
        self.M = (f, r)
        self.speed = ((nf + nr) / 2.0) / CAL_MS
        return True

    def unstick(self, d):
        """ติดสิ่งกีดขวาง: ถอยนิดหน่อย แล้วเดินเฉียงไปทางข้าง (สุ่มซ้าย/ขวา) ก่อนลองเดินเข้าเป้าใหม่"""
        self.stuck_events = getattr(self, "stuck_events", 0) + 1
        side = random.choice((-1, 1))
        log(f"[พิกัด] ติด -> ถอยแล้วเลี่ยง{'ขวา' if side > 0 else 'ซ้าย'} (ครั้งที่ {self.stuck_events})")
        self.dev.joystick(0, 1, 350)
        self.dev.joystick(side, -0.3, 900)
        self.dev.joystick(0, -1, 700)

    def goto(self, target, tol, label, max_steps=None):
        """เดินไปใกล้พิกัด target -> True เมื่อถึง
        เรียนรู้ความเร็วจริงจากทุกก้าว (EMA) / จับอาการติด (ขยับน้อยกว่าที่ควรมาก) แล้วหลบ / ใกล้เป้าเดินสั้นลงกันเลย"""
        log(f"[พิกัด] เดินไป{label} {target}")
        bad = stuck = 0
        best = None
        prev = None                                  # (พิกัดก่อนก้าว, ms ที่สั่ง)
        for step in range(max_steps or GOTO_MAX_STEPS):
            pos = self.read_stable()
            if not pos:
                log("[พิกัด] อ่านพิกัดไม่ได้")
                return False
            d = (target[0] - pos[0], target[1] - pos[1])
            dist = math.hypot(*d)
            if prev is not None and self.speed:
                moved = math.hypot(pos[0] - prev[0][0], pos[1] - prev[0][1])
                exp = self.speed * prev[1]
                if prev[1] >= 400 and exp > 1:
                    ratio = moved / exp
                    if ratio < 0.2:
                        stuck += 1
                    else:
                        stuck = 0
                        if 0.4 <= ratio <= 1.8:
                            self.speed = 0.7 * self.speed + 0.3 * (moved / prev[1])    # ปรับความเร็วตามจริง
            log(f"[พิกัด] ก้าว {step + 1}: ตอนนี้ {pos} -> เป้า {target} ห่าง {dist:.1f}")
            if dist <= tol:
                log(f"[พิกัด] ถึง{label}แล้ว {pos}")
                return True
            if self.M is None and not self.calibrate():
                self.dev.joystick(random.uniform(-1, 1), random.uniform(-1, 1), 700)   # ขยับหนีที่ติดแล้วลองใหม่
                continue
            if stuck >= 2:
                self.unstick(d)
                stuck = 0
                prev = None
                continue
            (f, r) = self.M
            det = f[0] * r[1] - r[0] * f[1]
            a = (d[0] * r[1] - r[0] * d[1]) / det           # ส่วนที่ต้องเดินหน้า
            b = (f[0] * d[1] - d[0] * f[1]) / det           # ส่วนที่ต้องเดินขวา
            gain = 0.8 if dist > 4 * tol else 0.6           # ใกล้เป้าเดินสั้นลง ไม่เลยเป้า
            ms = int(min(1800, max(120, gain * dist / max(self.speed, 1e-6))))
            self.dev.joystick(b, -a, ms)
            prev = (pos, ms)
            if best is not None and dist >= best - 0.5:
                bad += 1
                if bad >= 3:
                    log("[พิกัด] ระยะไม่ลดลง -> เรียนรู้ทิศใหม่ (อาจติดสิ่งกีดขวาง/กล้องขยับ)")
                    self.M = None
                    bad = 0
            else:
                bad = 0
            best = dist if best is None else min(best, dist)
        log(f"[พิกัด] เดินไป{label}ไม่ถึงภายใน {GOTO_MAX_STEPS} ก้าว")
        return False


# =============================================================================
# บันทึกเวลา/โปรไฟล์ เพื่อตรวจว่าอ่านเวลา/เลือกรูปหินถูกช่วงไหม
# =============================================================================
def log_time_row(row):
    os.makedirs(DEBUG_DIR, exist_ok=True)
    new = not os.path.exists(TIME_LOG)
    with open(TIME_LOG, "a", encoding="utf-8") as f:
        if new:
            f.write("เวลาจริง,เวลาในเกม,ช่วง,แหล่งเวลา,โปรไฟล์ที่ใช้,แสงฉากบอกว่า,หินต่อโปรไฟล์(dawn/day/night),พิกัด,เหตุการณ์\n")
        f.write(",".join(str(x) for x in row) + "\n")


# =============================================================================
# ตัวบอทวน
# =============================================================================
def seg_dist(fr, pt):
    """ระยะจากจุด pt ถึงตัวละคร (เส้นตรงจากเท้าถึงหัว) -> ใกล้ = หินชิดข้างตัว/ชิดหน้า (ระยะเท้า->ฐานหินไม่พอ เพราะตัวละครยาวราว 220px)"""
    hx, hy = fr.A("char_head")
    fx, fy = fr.A("char_feet")
    cy = min(max(pt[1], hy), fy)
    return math.hypot(pt[0] - hx, pt[1] - cy)


def draw_track(fr, rocks, tgt, off, aligned, dist, lost=False):
    """วาดผลล็อกเป้าลงภาพ: หินทุกก้อน = กรอบเทา, เป้าที่ล็อก = กรอบ+เส้นจากตัวละคร (แดง = ยังไม่ตรง / เขียว = ล็อกและหันตรงแล้ว)"""
    img = fr.img.copy()
    feet = fr.A("char_feet")
    for r in rocks:
        x, y, w, h = r["bbox"]
        cv2.rectangle(img, (int(x), int(y)), (int(x + w), int(y + h)), (170, 170, 170), 1)
    cx = feet[0]
    for sgn in (-1, 1):                                                      # เส้นทางตรงหน้าตัวละคร (หินต้องอยู่ระหว่างเส้นนี้)
        lx = int(cx + sgn * LANE_HALF * fr.sx)
        cv2.line(img, (lx, 0), (lx, img.shape[0]), (255, 255, 0), 2)
    if tgt is not None:
        col = (0, 220, 0) if aligned else (0, 0, 255)
        x, y, w, h = tgt["bbox"]
        cv2.rectangle(img, (int(x), int(y)), (int(x + w), int(y + h)), col, 4)
        cv2.line(img, (int(feet[0]), int(feet[1])), (int(tgt["base"][0]), int(tgt["base"][1])), col, 4)
        cv2.circle(img, (int(tgt["base"][0]), int(tgt["base"][1])), 8, col, -1)
        txt = ("LOCK OK  " if aligned else "TURNING  ") + f"dist={dist:.0f} off={off:+.0f}"
    else:
        col, txt = (0, 0, 255), "NO TARGET" if lost else "SEARCH"
    cv2.rectangle(img, (0, img.shape[0] - 40), (img.shape[1], img.shape[0]), (0, 0, 0), -1)
    cv2.putText(img, txt, (12, img.shape[0] - 12), cv2.FONT_HERSHEY_SIMPLEX, 1.0, col, 2)
    return img


def save_live(img):
    if not VIZ:
        return
    try:
        os.makedirs(DEBUG_DIR, exist_ok=True)
        tmp = os.path.join(DEBUG_DIR, "live_tmp.jpg")
        cv2.imwrite(tmp, img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        os.replace(tmp, os.path.join(DEBUG_DIR, "live.jpg"))
    except Exception:
        pass


def save_event(tag, fr, keep=30):
    """เก็บภาพจอตอนเกิดปัญหา -> debug/events/<วัน>_<เวลา>_<tag>.jpg (เก็บล่าสุด keep ภาพ) ให้ส่งขึ้น GitHub ดูย้อนหลังได้โดยไม่ต้องรอ"""
    try:
        img = getattr(fr, "img", None)
        if img is None:
            return
        d = os.path.join(DEBUG_DIR, "events")
        os.makedirs(d, exist_ok=True)
        h, w = img.shape[:2]
        if w > 720:
            img = cv2.resize(img, (720, int(h * 720 / w)), interpolation=cv2.INTER_AREA)
        cv2.imwrite(os.path.join(d, time.strftime("%d_%H%M%S") + "_" + tag + ".jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 65])
        for f in sorted(glob.glob(os.path.join(d, "*.jpg")), key=os.path.getmtime)[:-keep]:
            os.remove(f)
    except Exception:
        pass


def start_viewer(port):
    """เว็บดูสดเล็กๆ: เปิด http://127.0.0.1:PORT ในเบราว์เซอร์ จะเห็น debug/live.jpg รีเฟรชทุกวินาที"""
    import http.server
    os.makedirs(DEBUG_DIR, exist_ok=True)
    with open(os.path.join(DEBUG_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write('<meta charset="utf-8"><title>บอทล็อกเป้า</title><body style="margin:0;background:#000">'
                '<img id="i" style="width:100%"><script>setInterval(()=>{i.src="live.jpg?"+Date.now()},700)</script>')

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=DEBUG_DIR, **k)

        def log_message(self, *a):
            pass
    try:
        srv = http.server.ThreadingHTTPServer(("0.0.0.0", port), H)
    except OSError as e:
        ui(f"⚠️ เปิดเว็บดูสดไม่ได้ ({e})")
        return
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ui(f"🖥 ดูสด: เปิด http://127.0.0.1:{port} ในเบราว์เซอร์")


TURN_BUDGET = 20.0              # turn2: หมุนกล้องเข้าเส้นรวมเกินนี้ (วินาที) ต่อแร่หนึ่งก้อน = เลิก ไปก้อนอื่น (25 ธ.ค. 20:12 หมุนสลับซ้ายขวาระหว่างแร่สองก้อน 4 นาที)
APPROACH_BUDGET = 75.0


def far_step_ms(d):
    """fast1: เดินเฉียงก้าวละกี่ ms ตามระยะในภาพ (วัดจากล็อกจริง 25 ธ.ค.: จากระยะ 225/275/325 px ต้องเดินอีกอย่างน้อย 1000/1000/1500 ms ถึงจะชิด)"""
    return 1400 if d >= 325 else 900 if d >= 275 else 750 if d >= 225 else 500


LONG_WALK = True
# long2: ภาพ -> พื้นจริง (หน่วย = ms ที่ต้องเดิน) หาค่าจากก้าวเดินจริง 279 ก้าว 26 ธ.ค.: เส้นขอบฟ้าอยู่เหนือเท้า 479px
# ของที่อยู่สูงในภาพไกลกว่าที่เห็นมาก ของข้างตัวใกล้กว่า -> ทิศจอยต้องใช้ทิศบนพื้น ไม่ใช่ทิศบนภาพ (long1 ใช้ทิศบนภาพ ลากยาวแล้วเลยไปข้างๆ)
GND_H, GND_A, GND_B = 479.0, 3300.0, 3.75
LONG_STOP = 2500               # long3: ลากให้หยุดก่อนถึงแร่ระยะนี้ (ms, ~210px ในภาพ) แล้วเดินแบบเดิมต่อ (long2 ลากใกล้เกิน แร่หายหลังตัวละคร จำก้อนเดิมไม่ได้ 5 ใน 9 ครั้ง)
LONG_FRAC, LONG_MAX = 0.85, 4000
LONG_TOWN = (6353, 2.8)        # (ขอบเมือง x, หน่วยพิกัดต่อวินาที): ลากไม่เกินที่จะไปถึงขอบเมือง


def to_ground(dx, dy):
    """ตำแหน่งฐานหินเทียบเท้า (px อ้างอิง 720, ขึ้น = ลบ) -> (ขวา, หน้า) บนพื้น หน่วย ms"""
    q = max(60.0, GND_H + dy)
    return GND_B * dx * GND_H / q, -GND_A * dy / q


def from_ground(x, z):
    z = max(-0.5 * GND_A, z)
    dy = -z * GND_H / (GND_A + z)
    return x * max(60.0, GND_H + dy) / (GND_B * GND_H), dy


def k_report(bot, rnd, rock):
    bot.report_time(f"มองหาหิน รอบ{rnd + 1} {'เจอ' if rock else 'ไม่เจอ'}")
    return rock is not None


# --- ฝากแร่เข้ากล่อง "sell" ที่บ้าน หลังวาร์ปกลับ (กระเป๋าเต็ม) แล้วกลับไปขุดต่อ -----------------
EXPLORE_MS = 2000                      # เดินสุ่มหาแร่ก้าวละกี่ ms (เดิม 800 = แค่ ~2 หน่วย วนอยู่ที่เดิม)
HOME_DEPOSIT = True
HOME_ICON_DIR = os.path.join(BASE_DIR, "icons", "home")
DEPOSIT_ORES = ("ore_copper", "ore_stone", "ore_crystal", "ore_coal", "ore_gold")    # แร่ที่ย้ายเข้ากล่อง (ore_crystal = ผลึกเทา) คริสตัลม่วงต้องเก็บไว้ซ่อมขวาน
ORE_COLOR_TOL = 38.0                   # locker1: สีเฉลี่ยของช่องต้องตรงต้นแบบ (คริสตัลม่วงรูปทรงเหมือนผลึกเทา เคยถูกย้ายลงกล่องจนซ่อมขวานไม่ได้)
BOX_NAMES = ("locker", "sell")         # ชื่อกล่องของเรา เรียงตามที่อยากใช้ก่อน (Crystal Locker ที่ย้ายมาใกล้จุดวาร์ป)
BAG_ZONE = (140, 105, 565, 700)        # ช่องของใน "My Bag" (ซ้าย) เท่านั้น ไม่แตะฝั่งกล่อง
ORE_TPL_THR = 0.70
COUNT_THR = 0.52
COUNT_NONE = 0.42
# refill1: ของใช้ที่ผู้ใช้ใส่กล่องไว้ให้หยิบเมื่อใกล้หมด (ไอคอน, ชื่อ, เหลือน้อยกว่านี้ = หยิบ) ซ่อมขวาน 1 ครั้ง = คริสตัลม่วง 7 + หินเขียว 10
REFILL_BY_COUNT = True                 # เทียบกับภาพจริงขนาดเต็มแล้ว (25 ธ.ค. 18:48: 27/145/246/194 ถูกหมด) อ่านก้ำกึ่ง = ไม่หยิบ รอจนหมด
REFILL_ALWAYS = ("use_food",)           # food1: ผู้ใช้สั่ง (25 ธ.ค. 19:36) มีอาหารในกล่องเมื่อไหร่ หยิบมาเลย ไม่ต้องรอใกล้หมด
REFILL = (("use_food", "อาหาร", 6), ("use_crystal", "คริสตัลม่วง", 21), ("use_orb", "หินเขียว", 30))
BOX_ZONE = (575, 105, 985, 700)        # ช่องของในกล่อง (ขวา)
OPEN_TPL_THR = 0.60
MYBAG_TPL_THR = 0.60
BAG_X = (1168, 27)                     # bagx1: กลางปุ่ม X ของหน้ากระเป๋า (วัดจากภาพจริง 27 ธ.ค.)
CLOSE_X = (1182, 26)                   # ปุ่ม X ขาวมุมขวาบน ปิดหน้าต่างกล่อง
BOX_WORDS = {"sell": ("sell", "sel", "ell"), "locker": ("locker", "crystal", "lock", "ocker", "cryst", "rystal")}
TARGET_BAR = (60, 300, 430, 390)       # แถบชื่อเป้าหมายซ้ายจอ: ชื่อกล่องที่ค้างอยู่ตรงนี้ไม่ใช่ป้ายในฉาก
HOME_CAM_START = (760, 250)            # จุดเริ่มลากกล้องตอนอยู่บ้าน (ไม่ทับปุ่ม)
NEAR_LIST_BTN = (937, 345)             # ปุ่มรายการของใกล้ตัว (ขึ้นเมื่ออยู่ใกล้ของที่กดได้)
MENU_NEXT = (708, 387)                 # ลูกศร > เลือกของชิ้นถัดไปในหน้าเมนูกล่อง
TURN_K_FILE = os.path.join(DEBUG_DIR, "turn_k.json")   # iron1: อัตราหมุนกล้องที่เรียนรู้จากการเดินจริง
FACE_MIN_DEG = 12                      # เป้าเบี่ยงน้อยกว่านี้ไม่ต้องหันจอ
MINE_PT = (6370, 13437)                # กลางดงแร่ (ใช้เมื่อเริ่มรันจากที่บ้าน จะได้ไม่วนหาแร่ข้างบ้าน)
HOME_WARP_PT = (6339, 13453)           # จุดที่หินวาร์ปพามา
HOME_EXIT_PT = (6347, 13444)           # exit1: เชิงบันไดหน้าบ้าน (กล่องอยู่บนบันได มีกำแพงสองข้าง) ลงมาตรงนี้ก่อนค่อยไปดงแร่
HOUSE_BACK = (6325, 13461, 6351, 13500)   # exit2: ด้านหลัง/ข้างบ้าน (x1,y1,x2,y2) เดินตรงไปทุ่งแร่จะชนกำแพงบ้านวนไม่ออก (25 ธ.ค. 18:19)
HOUSE_BACK_VIA = (6366, 13478)            # ต้องอ้อมไปทางตะวันออกจุดนี้ก่อน
_HOME_TPL = {}


def _home_tpl(name):
    if name not in _HOME_TPL:
        _HOME_TPL[name] = cv2.imread(os.path.join(HOME_ICON_DIR, name + ".png"))
    return _HOME_TPL[name]


def find_tpl(fr, name, roi, thr):
    """หาไอคอน (ต้นแบบขนาดอ้างอิง 1210x720) ใน roi -> (คะแนน, x, y กลางไอคอน) หรือ None"""
    t = _home_tpl(name)
    if t is None:
        return None
    x1, y1, x2, y2 = fr.box(roi)
    x1, y1 = max(0, x1), max(0, y1)
    sub = fr.img[y1:y2, x1:x2]
    best = None
    for s in (0.92, 1.0, 1.08):
        tt = cv2.resize(t, None, fx=fr.sx * s, fy=fr.sy * s, interpolation=cv2.INTER_AREA)
        if tt.shape[0] >= sub.shape[0] or tt.shape[1] >= sub.shape[1]:
            continue
        r = cv2.matchTemplate(sub, tt, cv2.TM_CCOEFF_NORMED)
        _, v, _, loc = cv2.minMaxLoc(r)
        if best is None or v > best[0]:
            best = (float(v), x1 + loc[0] + tt.shape[1] // 2, y1 + loc[1] + tt.shape[0] // 2)
    return best if best and best[0] >= thr else None


# --- trash1 (ผู้ใช้สั่ง 26 ธ.ค. 14:52): กระเป๋าเต็ม -> เปิดกระเป๋า กดหิน กด Destroy ยืนยัน ปิด แล้วขุดต่อ ไม่ต้องกลับบ้านทุกรอบ
# ลบแล้วหายถาวร: ลบได้เฉพาะช่องที่ "รูป" ตรงหินเทา และ "ชื่อ" อ่านได้ว่า Stone X <จำนวน> ทั้งในหน้าข้อมูลและหน้ายืนยัน
TRASH_STONE = False            # บอทแร่แต่ละชนิดเปิดเอง (iron_ore เปิด)
BAG_BTN = (871, 678)           # ไอคอนกระเป๋าท้ายแถบล่าง (กลางวงแหวน)
TRASH_WAIT = 0.9               # รอหน้าต่างเปลี่ยน (วินาที)
TRASH_MIN_ORES = 3             # ลบหินแล้วขุดได้ไม่ถึง 3 ก้อนก็เต็มอีก = กระเป๋าเต็มด้วยแร่จริง -> กลับบ้านฝาก (27 ธ.ค. 03:35 ลบ 33 วิ ได้แร่ทีละ 1 ก้อนวนไป)
TRASH_TEST = False             # ผู้ใช้สั่ง 26 ธ.ค.: ลบหินเฉพาะตอนกระเป๋าเต็ม ไม่ต้องลองก่อน
TRASH_TEST_ORES = 3            # ลองจริงหนึ่งครั้งหลังเก็บได้กี่ก้อน (หินยังน้อย) พลาดก็ปิดระบบนี้ กลับบ้านแบบเดิม


def _white_text(img, k=3, s_max=60, v_min=175):
    """ตัวหนังสือขาว -> ดำบนพื้นขาว (อ่านแม่นกว่าส่งภาพตรงๆ เพราะพื้นหลังโปร่งแสง)"""
    h = cv2.cvtColor(cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC), cv2.COLOR_BGR2HSV)
    return np.where((h[..., 1] <= s_max) & (h[..., 2] >= v_min), 0, 255).astype(np.uint8)


def ocr_words(img, psm=11):
    """-> [(คำตัวเล็ก, x, y กลางคำ, กว้าง)] ตัวหนังสือสว่าง (ลองหลายเกณฑ์) และตัวมืดบนปุ่มขาว"""
    out = []
    if pytesseract is None or not HAS_TESS or img.size == 0:
        return out
    k = 3
    g = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    for t in (_white_text(img, k), _white_text(img, k, 70, 200), cv2.threshold(g, 150, 255, cv2.THRESH_BINARY)[1]):
        d = pytesseract.image_to_data(cv2.copyMakeBorder(t, 15, 15, 15, 15, cv2.BORDER_CONSTANT, value=255), config=f"--psm {psm}", output_type=pytesseract.Output.DICT)
        for w, x, y, ww, hh in zip(d["text"], d["left"], d["top"], d["width"], d["height"]):
            w = re.sub(r"[^a-z0-9]", "", w.lower())
            if w:
                out.append((w, (x - 15 + ww / 2.0) / k, (y - 15 + hh / 2.0) / k, ww / k))
    return out


def white_buttons(fr, roi):
    """ปุ่มสี่เหลี่ยมขาว (มีตัวหนังสือมืด) ใน roi สัดส่วนจอ -> [(x, y, w, h)] ซ้ายไปขวา"""
    x0, y0, x1, y1 = int(roi[0] * fr.w), int(roi[1] * fr.h), int(roi[2] * fr.w), int(roi[3] * fr.h)
    h = cv2.cvtColor(fr.img[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    m = ((h[..., 1] < 30) & (h[..., 2] > 215)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(m)
    out = []
    for i in range(1, n):
        x, y, w, hh, a = st[i]
        if 55 * fr.sy <= w <= 170 * fr.sy and 26 * fr.sy <= hh <= 60 * fr.sy and a >= 0.8 * w * hh:
            out.append((x0 + x, y0 + y, w, hh))
    return sorted(out)


def tap_continue(fr):
    """เห็น "Tap to Continue.." กลางจอ -> จุดแตะ | None"""
    x0, y0, x1, y1 = int(0.36 * fr.w), int(0.58 * fr.h), int(0.64 * fr.w), int(0.76 * fr.h)
    for w in ocr_words(fr.img[y0:y1, x0:x1], psm=6):
        if len(w[0]) >= 6 and _like("continue", w[0], 0.75):
            return int(0.5 * fr.w), int(y0 + w[2])
    return None


def _like(a, b, thr):
    return difflib.SequenceMatcher(None, a, b).ratio() >= thr


def stone_title(img, thr=0.88):
    """หัวข้อของชิ้นที่เลือก = 'Stone X <n>' เท่านั้น -> n | None (คำหน้า X ต้องมีคำเดียวและเป็น stone; ต้องอ่านได้เลขเดียวกัน 2 ครั้ง)"""
    if pytesseract is None or not HAS_TESS or img.size == 0:
        return None
    g = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    got = Counter()
    for t in (_white_text(img), _white_text(img, 3, 60, 200), cv2.threshold(g, 185, 255, cv2.THRESH_BINARY_INV)[1], cv2.threshold(g, 205, 255, cv2.THRESH_BINARY_INV)[1], g, 255 - g):
        for line in pytesseract.image_to_string(cv2.copyMakeBorder(t, 15, 15, 15, 15, cv2.BORDER_REPLICATE), config="--psm 6").lower().splitlines():
            m = re.search(r"([a-z' -]+?)\s*[x\u00d7]\s*(\d{1,4})\s*$", line.strip(" .|_-"))
            if not m:
                continue
            ws = [w for w in m.group(1).split() if len(w) > 2]
            if len(ws) == 1 and _like("stone", ws[0], thr):
                got[int(m.group(2))] += 1
    top = got.most_common(1)
    return top[0][0] if top and top[0][1] >= 2 else None


def find_bag_stone(fr):
    """หน้ากระเป๋า: ช่องหินเทา -> (คะแนน, x, y) | None (ช่องในหน้านี้ใหญ่กว่าหน้ากล่อง จึงลองหลายขนาด)"""
    t = _home_tpl("ore_stone")
    if t is None:
        return None
    sub = fr.img[int(70 * fr.sy):int(625 * fr.sy), :int(0.58 * fr.w)]
    best = None
    for k in (1.0, 1.06, 1.12, 1.18, 1.24, 0.94):
        tt = cv2.resize(t, None, fx=1.058 * fr.sy * k, fy=fr.sy * k, interpolation=cv2.INTER_AREA)
        th, tw = tt.shape[:2]
        res = cv2.matchTemplate(sub, tt, cv2.TM_CCOEFF_NORMED)
        want = tt.reshape(-1, 3).mean(axis=0)
        for _ in range(6):
            _, v, _, (lx, ly) = cv2.minMaxLoc(res)
            if v < 0.62 or (best and v <= best[0]):
                break
            got = sub[ly:ly + th, lx:lx + tw].reshape(-1, 3).mean(axis=0)
            if float(np.abs(got - want).max()) <= ORE_COLOR_TOL:
                best = (float(v), lx + tw // 2, int(70 * fr.sy) + ly + th // 2)
                break
            res[max(0, ly - th // 2):ly + th // 2 + 1, max(0, lx - tw // 2):lx + tw // 2 + 1] = -1.0
    return best


def find_destroy(fr, confirm=False):
    """ปุ่ม Destroy -> (x, y) | None. หน้าข้อมูล = ปุ่มขาวซ้ายล่างของแผงขวา, confirm=True = หน้ายืนยันกลางจอ (ตัวหนังสือขาวบนปุ่มเทา)"""
    if not confirm:
        for x, y, w, h in white_buttons(fr, (0.48, 0.70, 0.98, 0.92)):
            sub = fr.img[y:y + h, x:x + w]
            g = cv2.resize(cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY), None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
            for t in (g, cv2.threshold(g, 150, 255, cv2.THRESH_BINARY)[1]):
                if any(_like("destroy", re.sub("[^a-z]", "", q), 0.8) for q in pytesseract.image_to_string(t, config="--psm 7").lower().split()):
                    return int(x + w // 2), int(y + h // 2)
        return None
    x0, y0 = int(0.33 * fr.w), int(0.61 * fr.h)
    ws = ocr_words(fr.img[y0:int(0.70 * fr.h), x0:int(0.68 * fr.w)], psm=6)
    cs = [w for w in ws if _like("cancel", w[0], 0.8) and w[3] < 130 * fr.sy]
    ds = [w for w in ws if _like("destroy", w[0], 0.8) and 60 * fr.sy < w[3] < 130 * fr.sy]      # กล่องคำกว้างผิดปกติ = จุดกลางเพี้ยน ไม่ใช้
    h = cv2.cvtColor(fr.img[y0:int(0.70 * fr.h), x0:int(0.68 * fr.w)], cv2.COLOR_BGR2HSV)
    ys, xs = np.nonzero(((h[..., 0] < 10) | (h[..., 0] > 170)) & (h[..., 1] > 70) & (h[..., 2] > 150))      # ไอคอนถังขยะแดงหน้าคำ Destroy (เครื่องจริง 26 ธ.ค.: อ่าน Cancel ไม่ออกบางที)
    red = (float(np.median(xs)), float(np.median(ys))) if len(xs) >= 40 * fr.sy ** 2 else None
    ds = [d for d in ds if x0 + d[1] < 0.5 * fr.w and all(c[1] - d[1] > 120 * fr.sy for c in cs)
          and (cs or (red and 50 * fr.sy < d[1] - red[0] < 110 * fr.sy and abs(d[2] - red[1]) < 14 * fr.sy))]
    return (int(x0 + ds[0][1]), int(y0 + ds[0][2])) if ds else None


def bag_page_open(fr):
    """หน้า Bag เปิดอยู่ (หัวข้อ Bag มุมซ้ายบน และไม่เห็นปุ่มดาบ)"""
    if sword_present(fr)[0]:
        return False
    return any(_like("bag", w[0], 0.99) or w[0].endswith("kg") for w in ocr_words(fr.img[0:int(64 * fr.sy), :int(0.5 * fr.w)], psm=6))


def find_ore_slot(fr, name, roi, thr):
    """เหมือน find_tpl แต่ลองทุกช่องที่รูปทรงผ่าน แล้วเอาเฉพาะช่องที่ "สี" ตรงต้นแบบ -> (คะแนน, x, y) หรือ None"""
    t = _home_tpl(name)
    if t is None:
        return None
    tt = cv2.resize(t, None, fx=fr.sx, fy=fr.sy, interpolation=cv2.INTER_AREA)
    th, tw = tt.shape[:2]
    x1, y1, x2, y2 = fr.box(roi)
    x1, y1 = max(0, x1), max(0, y1)
    sub = fr.img[y1:y2, x1:x2]
    if th >= sub.shape[0] or tw >= sub.shape[1]:
        return None
    r = cv2.matchTemplate(sub, tt, cv2.TM_CCOEFF_NORMED)
    want = tt.reshape(-1, 3).mean(axis=0)
    for _ in range(12):
        _, v, _, (lx, ly) = cv2.minMaxLoc(r)
        if v < thr:
            return None
        got = sub[ly:ly + th, lx:lx + tw].reshape(-1, 3).mean(axis=0)
        if float(np.abs(got - want).max()) <= ORE_COLOR_TOL:
            return float(v), x1 + lx + tw // 2, y1 + ly + th // 2
        r[max(0, ly - th // 2):ly + th // 2 + 1, max(0, lx - tw // 2):lx + tw // 2 + 1] = -1.0      # สีไม่ตรง: ข้ามช่องนี้
    return None


_COUNT_T = [None]


def read_count(fr, m):
    """refill1: อ่านจำนวนมุมขวาล่างของช่องที่ find_ore_slot เจอ (m = คะแนน, x, y) -> จำนวน | None ถ้าอ่านไม่ชัด"""
    if _COUNT_T[0] is None:
        _COUNT_T[0] = np.load(os.path.join(HOME_ICON_DIR, "count_digits.npy"))
    x0, y0 = m[1] - 33 * fr.sx, m[2] - 25 * fr.sy                  # มุมซ้ายบนของช่อง (ขนาดอ้างอิง 66x70)
    a, b = max(0, int(round(x0 - 4 * fr.sx))), max(0, int(round(y0 + 38 * fr.sy)))
    sub = fr.img[b:int(round(y0 + 74 * fr.sy)), a:int(round(x0 + 70 * fr.sx))]
    if sub.size == 0:
        return None
    g = cv2.cvtColor(cv2.resize(sub, (74, 36), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
    R_ = np.stack([cv2.matchTemplate(g, t.astype(np.float32), cv2.TM_CCOEFF_NORMED) for t in _COUNT_T[0]])
    q = R_[:, 3:12, 49:58]                                          # หลักหน่วย: ขอบขวาคงที่ ยอมคลาดเล็กน้อย
    if q.size == 0 or float(q.max()) < COUNT_THR:
        return None
    d, y, x = np.unravel_index(int(q.argmax()), q.shape)
    y, x, out = y + 3, x + 49, str(int(d))
    for k in (1, 2):                                               # ช่องหนึ่งไม่เกิน 999 = 3 หลัก
        x2 = int(round(x - 11.2))                                # cnt6: ยอมคลาด 2px และยึดตำแหน่งหลักที่เพิ่งเจอ (เดิมคลาดสะสม อ่าน 63 เป็น 53, 339 เป็น 39)
        w = R_[:, max(0, y - 1):y + 2, x2 - 2:x2 + 3]
        v = float(w.max())
        if v < COUNT_NONE or (k == 2 and v < 0.62):            # cnt5: ลายคริสตัลเหมือนเลข 3 (0.54) อ่าน 81 เป็น 381; หลักร้อยจริงได้ >= 0.7
            break                                                  # ไม่มีเลขหลักนี้แน่นอน
        if v < 0.48:
            return None                                            # ก้ำกึ่ง: ไม่เดา (อ่าน 152 เป็น 2 จะหยิบของเกิน)
        dd, _, ox = np.unravel_index(int(w.argmax()), w.shape)
        x = x2 - 2 + int(ox)
        out = str(int(dd)) + out
    return int(out)


def find_box_label(fr, names=BOX_NAMES, scene=True):
    """ป้ายชื่อกล่องสีเขียว (ของเรา; ของคนอื่นเป็นสีแดง) -> (x, y, กว้าง, ชื่อ) พิกัดจอ หรือ None"""
    hsv = cv2.cvtColor(fr.img, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 0] >= 45) & (hsv[..., 0] <= 80) & (hsv[..., 1] > 150) & (hsv[..., 2] > 150)).astype(np.uint8) * 255
    m[int(620 * fr.sy):, :] = 0
    m[:int(90 * fr.sy), :int(150 * fr.sx)] = 0                    # HUD มุมซ้ายบน
    m[:int(130 * fr.sy), int(960 * fr.sx):] = 0                   # แผนที่มุมขวาบน
    if scene:
        a1, b1, a2, b2 = fr.box(TARGET_BAR)
        m[b1:b2, max(0, a1):a2] = 0
    k = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 15), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(k)
    best = None
    for i in range(1, n):
        x, y, w, h, a = [int(v) for v in st[i]]
        rw, rh = w / fr.sx, h / fr.sy
        if not (22 <= rw <= 300 and 9 <= rh <= 48 and a > 50 * fr.sx * fr.sy):
            continue
        txt = ""
        if pytesseract is not None and HAS_TESS:
            crop = fr.img[max(0, y - 4):y + h + 4, max(0, x - 4):x + w + 4]
            g = cv2.resize(crop, None, fx=3, fy=3)
            hh = cv2.cvtColor(g, cv2.COLOR_BGR2HSV)
            bw = 255 - (((hh[..., 1] > 120) & (hh[..., 2] > 120)) * 255).astype(np.uint8)
            try:
                txt = pytesseract.image_to_string(bw, config="--psm 7").strip().lower()
            except Exception:
                txt = ""
        for rank, nm in enumerate(names):
            if any(wd in txt for wd in BOX_WORDS[nm]):
                if best is None or (-rank, w) > best[0]:
                    best = ((-rank, w), (x + w // 2, y + h // 2, w, nm))
                break
    return best[1] if best else None


def find_sell_label(fr):
    """(ชื่อเดิม) ป้ายกล่อง sell เท่านั้น"""
    lab = find_box_label(fr, ("sell",))
    return lab[:3] if lab else None


class RockLoop:
    def __init__(self, dev, profiles, period_override=None):
        self.dev, self.profiles = dev, profiles
        self.clock = ClockReader()
        self.clock.override = period_override
        self.nav = Nav(dev)
        self.cam = Camera(dev)
        self.fr = None
        self.names, self.period, self._tstr, self._src = ["day"], "day", "--:--", "none"
        self.black = []
        self.search_pt = SEARCH_COORD
        self.box_pt = BOX_COORD
        self.wander_ang, self.wander_left = 0.0, 0
        self._tkey, self._tui = None, 0.0
        self._nosword = self._nocoord = 0
        self._tcoord = time.time()
        self._tcoord_ok = 0.0                       # fix85: เวลาที่อ่านพิกัดสำเร็จล่าสุด
        self._start_t = time.time()
        self.stats = {"ตีสำเร็จ": 0, "เก็บ": 0, "กลับบ้านสำเร็จ": 0, "รอบ": 0}

    # ---------------------------------------------------------------- พื้นฐาน
    def _watch_hunger(self, fr):
        """eat1: เช็กหิว/กระหายทุก ~8 วิ ไม่ว่าบอททำอะไรอยู่ (เดิมเช็กเฉพาะตอนตีแร่ เดิน/หาแร่นานๆ หลอดอาหารหมดจนเลือดลดเหลือ 27%)"""
        now = time.time()
        if getattr(self, "_fighting", False) or getattr(self, "_eating", False) or now - getattr(self, "_hung_t", 0.0) < 8.0:
            return
        self._hung_t = now
        self._eating = True
        try:
            self.eat_if_hungry(fr, force=True)
        except (Stop, AreaOut):
            raise
        except Exception as e:
            log(f"[กิน] เช็กหิวพลาด {e!r}")
        finally:
            self._eating = False

    def _eat_guarded(self, fr):
        self._fighting = True                                    # กันเรียกวนกลับเข้า _watch_fight ตอนกิน
        try:
            self.eat_if_hungry(fr, force=True)
        finally:
            self._fighting = False

    def press_home(self, why):
        """ปุ่มโฮมของเครื่อง (ออกจากหน้าเกม) เรียก su ตรง ไม่ผ่าน dev.sh() ที่จะโยน Stop ถ้ามีคำสั่งหยุดค้าง"""
        if getattr(self, "_homed", False) or getattr(self.dev, "dry", False):
            return
        self._homed = True
        ui(f"🆘 {why} → กดปุ่มโฮมออกจากเกม")
        try:
            subprocess.run(SHELL_PREFIX + ["input keyevent 3"], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
        except Exception as e:
            log(f"[โฮม] กดไม่สำเร็จ {e!r}")

    def stand_guard(self, max_h=8.0):
        """guard1: บอทหยุดเองแต่เกมยังเปิด (อยู่บ้าน/ฝากไม่ได้) -> ยืนเฝ้า กินเมื่อหิว ตีสวนเมื่อโดนตี เลือดใกล้หมดค่อยกดโฮม
        (26 ธ.ค. หยุดแล้วไม่มีใครกินให้ ตัวละครตาย 2 ครั้ง) จบเมื่อผู้ใช้สั่งหยุด / มองไม่เห็นเกมนาน 2 นาที"""
        ui("🛡 หยุดขุดแล้ว ยืนเฝ้าตัวละครไว้ (กินเอง ตีสวน เลือดใกล้หมดกดออก)")
        t0 = seen = time.time()
        esc = 0
        while time.time() - t0 < max_h * 3600:
            self._fighting = self._eating = False
            try:
                fr = self.frame(guard=False, fast=True)
                if sword_present(fr)[0]:
                    seen = time.time()
                elif time.time() - seen > 120:
                    ui("🛡 มองไม่เห็นหน้าเกมปกติ 2 นาที → เลิกเฝ้า")
                    return
            except Stop as e:
                if "กลับบ้านสำเร็จ" in str(e) and esc < 3:        # หนีมอนกลับบ้านได้ เฝ้าต่อ
                    esc += 1
                    continue
                raise
            nap(2.0)

    def false_alarm(self, reason):
        """home2: ก่อนกดโฮมเพราะบอทหยุด ดูภาพจริงซ้ำ 5 ภาพ ถ้าเกมปกติ เลือดดี และปัญหาที่ว่าไม่มีจริง -> True (ทำงานต่อได้)"""
        kind = ("pick" if "ซ่อมขวาน" in reason else "food" if "อาหารหมด" in reason
                else "sword" if ("ปุ่มดาบ" in reason or "ปุ่มตี" in reason) else None)
        if kind is None:
            return False
        good = 0
        try:
            for _ in range(5):
                time.sleep(0.7)
                g = self.dev.grab()
                if g is not None and climbing(g):
                    self.dev.tap(*g.A("sword"))                  # ปีนอยู่: กดลงก่อน แล้วดูต่อ (ภาพนี้นับว่าปกติ)
                    good += 1
                    continue
                if g is None or not sword_present(g)[0] or (player_hp(g) or 0.0) < FLEE_HP:
                    continue
                if kind == "pick" and pickaxe_state(g) != "ok":
                    continue
                if kind == "food" and (bar_fill(g, "food_bar") or 0.0) <= EAT_EMPTY_FILL:
                    continue
                good += 1
        except Stop:
            return False
        except Exception as e:
            log(f"[โฮม] ดูซ้ำพลาด {e!r}")
            return False
        log(f"[โฮม] ดูซ้ำก่อนออกจากเกม ({kind}): ปกติ {good}/5 ภาพ")
        return good >= 4

    def _panic(self, hp, fr=None):
        """เลือดใกล้หมด: กดโฮมก่อนอย่างอื่น แล้วค่อยเก็บภาพ/หยุด"""
        g = self.dev.grab()                                      # home2: ดูภาพใหม่อีกครั้ง (~0.2 วิ) ถ้าเลือดไม่ได้ต่ำจริง = อ่านพลาด ไม่ออกจากเกม
        h2 = player_hp(g) if g is not None and sword_present(g)[0] else None
        if h2 is not None and h2 >= PANIC_HP + 0.10:
            log(f"[โฮม] อ่านเลือด {hp:.0%} แต่ดูซ้ำได้ {h2:.0%} -> ไม่กดโฮม")
            return
        self.press_home(f"เลือดเหลือ {hp:.0%} ใกล้ตาย")
        save_event("panic", fr)
        raise Stop(f"ใกล้ตาย (เลือด {hp:.0%}) กดปุ่มโฮมแล้ว")

    def _flee_home(self, hp):
        """เลือดต่ำ: วิ่งหนีจนเลือดหยุดลด -> กดหินวาร์ป -> เฝ้าเลือดระหว่างร่าย ถ้าโดนตี (ร่ายถูกขัด) วิ่งต่อแล้วกดใหม่
        จบด้วย Stop เสมอ (ถึงบ้าน / ล้ม / หมดเวลา) ให้ผู้ใช้ตัดสินใจรันต่อ"""
        self._fighting = True                                    # กันเรียกวนกลับเข้า _watch_fight
        if hp < PANIC_HP:
            self._panic(hp, self.dev.last)
        ui(f"🏃 เลือดเหลือ {hp * 100:.0f}% → วิ่งหนีก่อน แล้วค่อยกดหินกลับบ้าน")
        self._pet(True)

        def look():
            f = self.dev.grab()
            if f is None:
                return None, hp
            if not sword_present(f)[0]:
                nap(0.8)                                         # ยืนยันซ้ำ กันภาพสะดุด/จอโหลด
                f = self.dev.grab()
                if f is None or not sword_present(f)[0]:
                    return None, 0.0
            return f, player_hp(f) or 0.0

        t0 = time.time()
        legs = (180, 180, 130, 230, 180, 90, 270)                # องศาเทียบทิศกล้อง: ถอยทางที่เดินมาก่อน แล้วค่อยเบี่ยง
        i = 0
        f, last = look()
        while time.time() - t0 < FLEE_MAX_SEC:
            a = math.radians(legs[i % len(legs)])
            i += 1
            for _ in range(2):                                   # panic2: ดูเลือดกลางทางด้วย ไม่รอจนวิ่งครบ 3.5 วิ
                self.dev.joystick(math.sin(a), -math.cos(a), 1750)
                f, cur = look()
                if f is None or cur < PANIC_HP:
                    break
            if f is None:
                raise Stop("หนีไม่ทัน: ปุ่มดาบหาย (ตัวละครอาจล้ม)")
            if cur < PANIC_HP:
                self._panic(cur, f)
            hit = cur < last - 0.02
            last = cur
            log(f"[หนี] วิ่ง {i}: เลือด {cur:.0%} {'ยังโดนตี' if hit else 'ไม่โดนตี'}")
            if hit or i < 2:
                continue
            ui("🪨 พ้นแล้ว → กดหินกลับบ้าน")
            self.dev.tap(*f.A("warp_slot"))
            t1, broken = time.time(), False
            while time.time() - t1 < FLEE_CAST_SEC:
                nap(0.7)
                g = self.dev.grab()
                if g is None or not sword_present(g)[0]:         # จอโหลดตอนวาร์ป = ปกติ
                    continue
                h2 = player_hp(g) or 0.0
                if h2 < PANIC_HP:
                    self._panic(h2, g)
                if h2 < last - 0.02:
                    last, broken = h2, True
                    log(f"[หนี] โดนตีตอนร่าย เลือด {h2:.0%} -> วิ่งต่อ")
                    break
                last = max(last, h2)
            if broken:
                continue
            f, cur = look()
            if f is None:
                nap(4.0)
                f, cur = look()
            if f is None:
                raise Stop("กดหินแล้วไม่เห็นปุ่มดาบ (ตัวละครอาจล้ม)")
            save_event("flee", f)
            set_coord_ref(HOME_WARP_PT)
            c = read_coords_once(f)
            if c and math.hypot(c[0] - HOME_WARP_PT[0], c[1] - HOME_WARP_PT[1]) <= 10:
                raise Stop(f"หนีมอนสเตอร์กลับบ้านสำเร็จ (เลือด {cur:.0%}) รอผู้ใช้")
            log(f"[หนี] ร่ายจบแต่ยังไม่ถึงบ้าน (พิกัด {c}) ลองใหม่")
            last = cur
        raise Stop("หนีมอนสเตอร์ไม่สำเร็จในเวลาที่กำหนด")

    def _pet(self, want, why=None, tries=2):
        """pet1: เรียก/เก็บสัตว์เลี้ยง กดเฉพาะตอนเห็นปุ่มชัด"""
        try:
            fr = self.dev.grab()
            st = pet_state(fr) if fr is not None else None
            if want and st == "ready":
                ui(f"🐿 {why or 'เรียกสัตว์เลี้ยงช่วยตีมอน'}")
            elif not want and st == "on":
                ui(f"🐿 {why or 'สู้จบแล้ว เก็บสัตว์เลี้ยง'}")
            else:
                if want:
                    log(f"[สัตว์เลี้ยง] สถานะ {st} ไม่กด")
                return
            x, y = int(PET_BTN[0] * fr.sx), int(PET_BTN[1] * fr.sy)
            save_event("pet_call" if want else "pet_off", fr)
            for k in range(tries):                               # pet2: กดแล้วดูว่าขึ้นวงฟ้าจริงไหม (26 ธ.ค. 08:26 แตะสั้นๆ แล้วฟันดาบทันที สัตว์เลี้ยงไม่ออก)
                if k == 0:
                    self.dev.hold(x, y, 150)
                else:
                    self.dev.joystick(random.choice((-1, 1)) * 0.6, 1, 600)      # pet3: เกมขึ้น "Summoning failed. Change locations" = ที่ตรงนั้นแคบ -> ขยับก่อนกดซ้ำ
                    self.dev.hold(x, y, 150)
                t0 = time.time()
                while time.time() - t0 < 2.2:
                    nap(0.35)
                    g = self.dev.grab()
                    s2 = pet_state(g) if g is not None else st
                    if (want and s2 == "on") or (not want and s2 != "on"):
                        ui(f"🐿 {'ออกมาแล้ว' if want else 'เก็บแล้ว'} (กด {k + 1} ครั้ง {time.time() - t0:.1f} วิ)")
                        save_event("pet_ok", g)
                        return
                    if want and (player_hp(g) or 1.0) < FLEE_HP:
                        return
                save_event("pet_fail", g)
                log(f"[สัตว์เลี้ยง] กดครั้งที่ {k + 1} แล้วสถานะยัง {s2}")
            ui("🐿 กดแล้วสัตว์เลี้ยงไม่ตอบสนอง" )
        except Stop:
            raise
        except Exception as e:
            log(f"[สัตว์เลี้ยง] พลาด {e!r}")

    def _pet_try(self):
        """pet2: ลองเรียกหนึ่งครั้งตอนเริ่มรัน (ไม่ได้สู้อยู่) ให้รู้ว่าปุ่มใช้ได้จริง แล้ว _pet_tidy เก็บให้เอง"""
        if getattr(self, "_pet_tested", False):
            return
        self._pet_tested = True
        self._pet_until = time.time() + 12.0
        self._pet(True)

    def _pet_keep(self, fr, now):
        """pet4: ไม่ได้สู้ก็เรียกไว้ข้างตัวตลอด หายไปก็เรียกใหม่ (ไม่ถี่กว่า 60 วิ ไม่ขยับตัวถ้าเรียกไม่ออก)"""
        if now < getattr(self, "_pet_rest", 0.0) or now < getattr(self, "_pet_next", 0.0) or self.stats.get("เก็บ", 0) < 1:
            return
        if pet_state(fr) == "ready" and sword_present(fr)[0]:
            self._pet_next = now + 60.0
            self._pet(True, "เรียกสัตว์เลี้ยงไว้ข้างตัว", tries=1)

    def _pet_trouble(self, why, sure=False):
        """pet4: มีอาการเกะกะตอนสัตว์เลี้ยงออกอยู่ (sure = เห็นชัด, ไม่งั้นต้อง 2 ครั้งใน 3 นาที) -> เก็บพัก PET_REST_SEC"""
        if not self._pet_always() or getattr(self, "_fighting", False):
            return
        try:
            fr = self.dev.grab()
            if fr is None or pet_state(fr) != "on" or not sword_present(fr)[0]:
                return
            now = time.time()
            self._pet_bad = [t for t in getattr(self, "_pet_bad", []) if now - t < 180] + [now]
            log(f"[สัตว์เลี้ยง] อาจเกะกะ: {why} ({len(self._pet_bad)})")
            if not sure and len(self._pet_bad) < 2:
                return
            save_event("pet_trouble", fr)
            self._pet_bad = []
            self._pet_n = getattr(self, "_pet_n", 0) + 1
            self._pet_rest = now + PET_REST_SEC
            self._pet(False, f"สัตว์เลี้ยงเกะกะ ({why}) → เก็บพัก {PET_REST_SEC / 60:.0f} นาที (หนที่ {self._pet_n})")
        except Stop:
            raise
        except Exception as e:
            log(f"[สัตว์เลี้ยง] พลาด {e!r}")

    def _pet_always(self):
        return PET_ALWAYS and getattr(self, "_pet_n", 0) < 3

    def _pet_tidy(self, fr):
        """ไม่ได้สู้แล้วเกิน PET_KEEP_SEC และวงแหวนฟ้ายังอยู่ -> เก็บ (เช็กทุก 5 วิ)"""
        now = time.time()
        if getattr(self, "_fighting", False) or now < getattr(self, "_pet_until", 0.0) or now < getattr(self, "_pet_chk", 0.0):
            return
        self._pet_chk = now + 5.0
        if self._pet_always() and now >= getattr(self, "_pet_rest", 0.0):
            return self._pet_keep(fr, now)
        if not self._pet_always() and len(getattr(self, "stats", {})) and self.stats.get("เก็บ", 0) >= 1:
            self._pet_try()
        if pet_state(fr) == "on" and sword_present(fr)[0]:
            self._pet(False)

    def _watch_fight(self, fr):
        """เลือดตัวละครลดฉับพลัน = มอนสเตอร์ตี -> กดดาบรัวสู้กลับจนเลือดหยุดลด"""
        if not FIGHT_ENABLED or getattr(self, "_fighting", False):
            return
        try:
            hp = player_hp(fr)
            prev = getattr(self, "_php", None)
            self._php = hp
            if hp is not None and hp < 0.30 and sword_present(fr)[0]:
                fo0, wa0 = bar_fill(fr, "food_bar"), bar_fill(fr, "water_bar")
                if (fo0 is not None and fo0 <= EAT_EMPTY_FILL) or (wa0 is not None and wa0 <= EAT_EMPTY_FILL):
                    self._eat_at = 0
                    self._eat_guarded(fr)
                    return
                fc0 = self.dev.grab()
                if fc0 is not None and (player_hp(fc0) or 0) < 0.30 and sword_present(fc0)[0]:
                    self._flee_home(hp)
            if hp is None or prev is None or prev - hp < FIGHT_DROP:
                return
            if not sword_present(fr)[0]:
                return
            fo, wa = bar_fill(fr, "food_bar"), bar_fill(fr, "water_bar")
            if (fo is not None and fo <= EAT_EMPTY_FILL) or (wa is not None and wa <= EAT_EMPTY_FILL):
                ui("🍲 เลือดลดเพราะหิว/กระหาย (ไม่ใช่มอนสเตอร์) → กินก่อน")   # หิวตายเคยโดนอ่านเป็นโดนมอนตี
                self._eat_at = 0
                self._eat_guarded(fr)
                return
            if hp < 0.30:
                fc0 = self.dev.grab()
                if fc0 is not None and (player_hp(fc0) or 0) < 0.30 and sword_present(fc0)[0]:
                    self._flee_home(hp)
            fc = self.dev.grab()                              # อ่านซ้ำยืนยัน กันภาพสะดุด/ค่าเด้ง
            hc = player_hp(fc) if fc is not None else None
            if hc is None or prev - hc < FIGHT_DROP:
                self._php = hc if hc is not None else hp
                return
            if hc < FLEE_HP:
                self._flee_home(hc)
            self._fighting = True
            ui(f"👹 โดนตี เลือด {prev * 100:.0f}%→{hp * 100:.0f}% → ตีสวน")
            self._pet(True)
            t0 = t_hit = time.time()
            last = hp
            miss, moves, tb0, side = 0, 0, None, random.choice((-1, 1))      # fight2: ตีอยู่แต่เลือดเป้าไม่ลดเลย = ดาบยังล็อกแร่ ไม่โดนมอน
            while time.time() - t0 < FIGHT_MAX_SEC:
                f2 = self.dev.grab()
                if f2 is None:
                    break
                if not sword_present(f2)[0]:
                    ui("👹 ไม่เห็นปุ่มดาบ (ล้ม/มีหน้าต่าง) หยุดสู้")
                    break
                cur = player_hp(f2)
                if cur is not None:
                    if cur < last - 0.01:
                        t_hit = time.time()
                        if cur < FLEE_HP:
                            self._flee_home(cur)
                    last = cur
                if time.time() - t_hit > FIGHT_QUIET_SEC:
                    break
                try:
                    tb = read_target_bar(f2)
                    th = tb["hp"] if tb["engaged"] else None
                except Exception:
                    th = None
                miss = miss + 1 if (th is None or tb0 is None or th >= tb0 - 0.02) else 0
                tb0 = th
                if miss >= 3 and moves < 5 and time.time() - t_hit < 2.5:
                    miss, moves = 0, moves + 1
                    ui("👹 ตีไม่โดนมอน (ดาบยังล็อกแร่) → ขยับออกจากแร่แล้วตีใหม่")
                    self.dev.joystick(side, 0.7, 800)
                    side = -side if moves % 2 == 0 else side
                    nap(0.15)
                self.dev.burst(*f2.A("sword"), 4)
                nap(0.25)
            self._pet_until = time.time() + PET_KEEP_SEC
            ui(f"👹 จบการสู้ (เลือดเหลือ {last * 100:.0f}%)")
            self._php = last
        except Stop:
            raise
        except Exception as e:
            log(f"[สู้] ผิดพลาด {e!r}")
        finally:
            self._fighting = False

    def frame(self, guard=True, fast=False):
        """fast=True: ไม่อ่านนาฬิกา/ไม่เช็กยาม (ใช้ตอนตี/เก็บของที่ต้องเร็ว)"""
        fr = self.dev.grab()
        if fr is None:
            raise Stop("จับภาพหน้าจอไม่ได้ (เช็คสิทธิ์รูท / su)")
        for _ in range(3):                                       # climb2: เดินตามพิกัด (fast) ไม่ผ่านยาม เลยค้างบนต้นไม้ให้มอนตี 40 วิ (26 ธ.ค. 00:20) -> ลงจากต้นก่อนเสมอ
            if getattr(self, "_fighting", False) or sword_present(fr)[0] or not climbing(fr):
                break
            hp0 = getattr(self, "_php", None)                    # จำเลือดก่อนปีนไว้ ลงมาแล้วเลือดลด = ตีสวนทันที
            if not self._climb_down(fr):
                break
            fr = self.dev.grab() or fr
            self._php = hp0
        if not sword_present(fr)[0] and time.time() - getattr(self, "_popup_t", 0.0) > 1.5:
            self._popup_t = time.time()                          # popup1: หน้าต่าง "New Item Unlocked ... Tap to Continue" บังปุ่มทั้งหมด (26 ธ.ค. 18:28 คิดว่าเกมผิดปกติแล้วกดออก)
            for _ in range(3):
                pt = tap_continue(fr)
                if not pt:
                    break
                ui("🎁 หน้าต่างได้ของใหม่ → แตะเพื่อไปต่อ")
                save_event("popup", fr)
                self.dev.tap(*pt)
                nap(1.0)
                fr = self.dev.grab() or fr
        self.fr = fr
        self._watch_fight(fr)
        self._watch_hunger(fr)
        self._pet_tidy(fr)
        if fast:
            return fr
        self.names, self.period, self._tstr, self._src = self.clock.current(fr)
        if self.period != getattr(self, "_per_shown", None):
            self._per_shown = self.period
            ui(f"🕐 {self._tstr} → {PERIOD_TH[self.period]}")
        if guard and GUARD:
            self.guard(fr)
        return fr

    def fail_stop(self, reason, fr):
        """หยุดทันที + เซฟภาพที่บอทเห็นไว้ดูว่าพังตรงไหน"""
        try:
            os.makedirs(DEBUG_DIR, exist_ok=True)
            cv2.imwrite(os.path.join(DEBUG_DIR, "fail_frame.png"), fr.img)
            for lay in ("A", "B"):
                for k in ("clock", "coords"):
                    roi = fr.crop(LAYOUT_ROI[lay][k])
                    if roi.size:
                        cv2.imwrite(os.path.join(DEBUG_DIR, f"fail_{k}_{lay}.png"), cv2.resize(roi, None, fx=4, fy=4))
        except Exception:
            pass
        ui(f"⛔ {reason} → หยุด")
        ui("📷 ภาพที่เห็น: debug/fail_*.png")
        raise Stop(reason)

    def _climb_down(self, fr):
        """climb1: เดินชนต้นไม้แล้วปีนขึ้นไป -> กดลง ถอยหลัง เบี่ยงข้าง (เกิน 8 ครั้งใน 2 นาที = เลิก ให้ยามจัดการ)"""
        now = time.time()
        self._climb_log = [t for t in getattr(self, "_climb_log", []) if now - t < 120] + [now]
        if len(self._climb_log) > 8:
            return False
        ui("🌳 ปีนต้นไม้อยู่ → กดลงแล้วถอยออก")
        low = 0
        for k in range(CLIMB_TRIES):                             # climb3: ผู้ใช้บอก กดค้างหรือย้ำๆ จนปุ่มกลับเป็นรูปดาบก่อน แล้วค่อยเดิน
            if k % 2 == 0:
                self.dev.hold(*fr.A("sword"), 1500)
            else:
                self.dev.burst(*fr.A("sword"), 4)
            nap(0.3)
            f2 = self.dev.grab()
            if f2 is None:
                continue
            if sword_present(f2)[0]:
                ui(f"🌳 ลงจากต้นไม้แล้ว (กด {k + 1} ครั้ง) → เดินถอยออก")
                self.dev.joystick(random.choice((-1, 1)) * 0.8, 1, 900)
                nap(0.3)
                return True
            if not climbing(f2):
                return False                                     # ไม่ใช่ปุ่มลง และไม่ใช่ดาบ: มีหน้าต่าง/จอโหลด ให้ยามจัดการ
            hp = player_hp(f2)
            low = low + 1 if hp is not None and hp < PANIC_HP else 0
            if low == 1:                                         # ใกล้ตายบนต้นไม้: ดูซ้ำอีกภาพทันที ถ้าต่ำจริงกดออก
                f3 = self.dev.grab()
                h3 = player_hp(f3) if f3 is not None else None
                if h3 is not None and h3 < PANIC_HP:
                    self._panic(h3, f3)
        ui("⚠️ กดลงจากต้นไม้หลายครั้งแล้วยังไม่ลง")
        return False

    def guard(self, fr):
        """ยามเฝ้า: ไม่เห็นปุ่มตี หรืออ่านพิกัดไม่ได้ติดกันหลายครั้ง = หยุดทันที (กันบอทกดมั่วตอนออกจากเกม/มีหน้าต่างบัง)"""
        ok, sc = sword_present(fr)
        if ok:
            self._nosword = 0
        elif find_pick_all(fr) or find_close_x(fr) or banner_present(fr):
            pass                                              # มีหน้าต่าง/แถบข้อความบังปุ่มตี: ปกติ ไม่นับ
        elif climbing(fr) and self._climb_down(fr):
            self._nosword = 0
        else:
            self._nosword += 1
            log(f"[ยาม] ไม่เห็นปุ่มตี {self._nosword}/{GUARD_SWORD_FAILS} (คะแนน {sc:.2f})")
            if self._nosword >= GUARD_SWORD_FAILS:
                if time.time() - getattr(self, "_start_t", time.time()) < 150 and not self.stats.get("ตีสำเร็จ"):
                    if self._nosword % 4 == 0:
                        ui("⏳ ยังไม่เห็นปุ่มตี (เกมกำลังโหลด?) รอต่อ...")
                    nap(3.0)
                    return                                    # ช่วงเริ่มรัน: เกมอาจกำลังโหลด/รีสตาร์ต รอได้ถึง 2.5 นาที
                self.fail_stop("ไม่เห็นปุ่มตี", fr)
        now = time.time()
        # fix85: ไม่ได้เดินเลยตั้งแต่อ่านพิกัดสำเร็จครั้งล่าสุด (แค่หมุนกล้อง/ตี) พิกัดไม่เปลี่ยน -> ตรวจห่างขึ้น
        _idle = self._tcoord_ok > 0 and getattr(self.dev, "moved_t", 0.0) <= self._tcoord_ok
        if now - self._tcoord >= (GUARD_COORD_IDLE_EVERY if _idle else GUARD_COORD_EVERY):
            self._tcoord = now
            _c = read_coords_once(fr)
            if _c:
                self._nocoord = 0
                self._tcoord_ok = time.time()
                self._area_check(_c)
            else:
                self._nocoord += 1
                log(f"[ยาม] อ่านพิกัดไม่ได้ {self._nocoord}/{GUARD_COORD_FAILS}")
                if self._nocoord >= GUARD_COORD_FAILS:
                    self.fail_stop("อ่านพิกัดไม่ได้", fr)

    def _area_check(self, c):
        """fix79: ยามตรวจว่ายังอยู่ในพื้นที่ขุด (อ่านเจอนอกเขต -> ยืนยันด้วยโหวต 3 ภาพก่อน)
        เข้าเขตต้องห้าม (เมือง/ป่า) = หยุดทันที / ห่างเกิน AREA_RADIUS = AreaOut (ถ้ากำลังตีแร่ -> run() เดินกลับจุดตั้งต้น)"""
        if not self.search_pt:
            return
        lv, why = area_state(c, self.search_pt)
        d0 = math.hypot(c[0] - self.search_pt[0], c[1] - self.search_pt[1])
        log(f"[ยาม] พิกัด {c[0]},{c[1]} ห่างจุดตั้งต้น {d0:.0f}")
        if AREA_WARN < d0 <= 150 and time.time() - getattr(self, "_area_warn_t", 0) > 30:
            self._area_warn_t = time.time()
            ui(f"📍 ห่างจุดตั้งต้น {d0:.0f} ({c[0]},{c[1]})")
        if lv < 2:
            return
        c2 = self.nav.read_stable(timeout=6.0)
        if not c2:
            return
        lv, why = area_state(c2, self.search_pt)
        if lv < 2:
            return
        log(f"[ยาม] หลุดพื้นที่ขุด ระดับ {lv}: {why} พิกัด {c2}")
        if getattr(self, "_area_armed", False):
            raise AreaOut(why)

    def _return_home(self, why, count=True):
        """fix79: หลุดพื้นที่ขุด -> เดินกลับจุดตั้งต้นตามพิกัด (จำกัดก้าว) แล้วเริ่มรอบใหม่
        กลับไม่ได้ / ยังหลุดอยู่ / หลุดซ้ำเกิน AREA_MAX_RETURNS ครั้งใน 10 นาที = หยุดแล้วเตือน (ให้ผู้ใช้ย้ายตัวละครกลับ)"""
        if not self.search_pt:
            return
        if count:
            now = time.time()
            self._area_log = [t for t in getattr(self, "_area_log", []) if now - t < 600] + [now]
            if len(self._area_log) > AREA_MAX_RETURNS:
                self.fail_stop(f"หลุดพื้นที่ขุดซ้ำ {len(self._area_log)} ครั้งใน 10 นาที ({why})", self.frame(guard=False))
        ui(f"📍 หลุดพื้นที่ขุด ({why}) → เดินกลับจุดตั้งต้น {self.search_pt[0]},{self.search_pt[1]}")
        try:
            self._restore_tilt()
        except Stop:
            raise
        except Exception as e:
            log(f"[พื้นที่] คืนกล้องพลาด {e!r}")
        try:                                                   # walk3: เดินแบบหันจอก่อน (~4 ก้าว) แบบเดิมก้าวละ 10 วิ ใช้เป็นตัวสำรอง
            if self.fast_walk(self.return_pt(self.search_pt), 9, 10):
                ui("✅ กลับถึงจุดตั้งต้นแล้ว")
                return
        except Exception as e:
            log(f"[พื้นที่] เดินเร็วกลับพลาด {e!r}")
        self.nav.M = None                                      # กล้องหมุนมาแล้ว ทิศจอย<->พิกัดเปลี่ยน ให้เรียนรู้ใหม่
        if POS_TRUST[0] is not None:
            self.nav.last = POS_TRUST[0]                       # ค่าอ้างอิงตอนเริ่มเดิน: อ่านกระโดดไกลเกิน COORD_MAX_JUMP จะไม่เชื่อ
        try:
            self.nav.goto(self.search_pt, AREA_HOME_TOL, "จุดตั้งต้น", max_steps=AREA_RETURN_STEPS)
        except Stop:
            raise
        except Exception as e:
            log(f"[พื้นที่] เดินกลับผิดพลาด {e!r}")
        c = self.nav.read_stable()
        if not c or area_state(c, self.search_pt)[0] >= 2:
            self.fail_stop(f"หลุดพื้นที่ขุดและเดินกลับไม่สำเร็จ ({why})", self.frame(guard=False))
        ui(f"✅ กลับเข้าพื้นที่แล้ว {c[0]},{c[1]}")

    def _no_ore_check(self):
        """fix79: ไม่ได้ตีแร่สำเร็จเลยนานเกิน NO_ORE_STOP_SEC (แร่หมด/ยืนผิดที่) -> หยุดเตือน ไม่หมุนหา-เดินสุ่มไปเรื่อยๆ"""
        t0 = getattr(self, "_last_prog_t", None)
        if t0 is None:
            self._last_prog_t = time.time()
            return
        if NO_ORE_STOP_SEC and time.time() - t0 > NO_ORE_STOP_SEC:
            self.fail_stop(f"ไม่เจอ/ตีแร่ไม่ได้เกิน {NO_ORE_STOP_SEC // 60} นาที (แร่หมดบริเวณนี้?) ให้ย้ายตัวละครไปจุดที่มีแร่", self.frame(guard=False))

    def startup_check(self):
        """ก่อนเริ่ม: ต้องเห็นปุ่มตีและอ่านพิกัดได้ ไม่งั้นหยุดทันที"""
        if not GUARD:
            return
        if pytesseract is None or not HAS_TESS:
            ui("⛔ ยังไม่ได้ลง pytesseract → รัน: pip install pytesseract")
            raise Stop("ไม่มี pytesseract (อ่านนาฬิกา/พิกัดไม่ได้)")
        why, fr = "", None
        for k in range(4):
            fr = self.frame(guard=False)
            s_ok, _ = sword_present(fr)
            c = vote_coords([read_coords_once(fr)] + [read_coords_once(self.frame(guard=False)) for _ in range(2)]) if s_ok else None
            if s_ok and c:
                ui(f"✅ เห็นปุ่มตี + พิกัด {c[0]},{c[1]}")
                if not COORD_REFS:
                    ui("💡 อ่านเลขพิกัดเพี้ยน? ใส่พิกัดจริง: run --pos X,Y (จำไว้ใช้ครั้งต่อไป)")
                self._tcoord = time.time()
                return
            why = "ไม่เห็นปุ่มตี (ไม่ได้อยู่ในเกม?)" if not s_ok else "อ่านพิกัดไม่ได้ (ถ้าใส่ --pos ตรวจว่าตรงกับพิกัดจริงบนจอตอนเริ่ม)"
            if not s_ok and fr.raw_shape[1] > fr.raw_shape[0]:   # start1: จอแนวนอน = อยู่ในเกมแต่มีหน้าต่างค้าง (กล่อง/กระเป๋า/เมนู) ปิดให้ก่อน (27 ธ.ค. 03:45 ค้างหน้ากล่องแล้วออกจากเกมเอง)
                ui("🪟 มีหน้าต่างเปิดค้าง → ปิดก่อนเริ่ม")
                if k % 2:
                    self.dev.tap(*fr.A("hand_guess"))            # เมนูของใกล้ตัว: กดปุ่มมือซ้ำ = ปิด
                else:
                    self._close_bag()
            nap(1.0)
        save_event("startfail", fr)
        raise Stop("เริ่มไม่ได้: " + why)

    def rocks_in(self, fr):
        """หินในเฟรม (ตามโปรไฟล์ของนาฬิกา ถ้าไม่เจอลองตามแสงฉากจริง) -> (หิน, มาสก์) จำโปรไฟล์ที่ได้ผลล่าสุดไว้แสดง/ดีบัก"""
        rocks, m, grp = find_rocks_adaptive(fr, self.names, self.profiles)
        if rocks and grp != self.names:
            self._alt_names = (grp, time.time())
            if grp != getattr(self, "_alt_shown", None):
                self._alt_shown = grp
                ui(f"🎨 นาฬิกาบอก {self.names} แต่ไม่เจอหิน → ใช้สีตามแสงฉาก {grp}")
        elif rocks:
            self._alt_shown = None
            self._alt_names = None
        return rocks, m

    def _eff_names(self):
        """fix83: โปรไฟล์สีที่ใช้ตัดสินแร่จริงตอนนี้ = ตามแสงฉากถ้าเพิ่ง (45 วิ) ต้องสลับเพราะนาฬิกาไม่ตรงแสง ไม่งั้นตามนาฬิกา"""
        a = getattr(self, "_alt_names", None)
        if a and time.time() - a[1] < 45.0:
            return a[0]
        return self.names

    def blacklisted(self, rock):
        now = time.time()
        self.black = [(p, e) for p, e in self.black if e > now]
        return any(math.hypot(rock["base"][0] - p[0], rock["base"][1] - p[1]) < 60 * self.fr.sx for p, _ in self.black)

    def report_time(self, event):
        """บันทึกเวลาเกมที่อ่านได้/โปรไฟล์ที่ใช้/หินที่แต่ละโปรไฟล์เห็น ลงไฟล์ + หน้าจอแสดงบรรทัดเดียวเมื่อเปลี่ยน"""
        fr = self.fr
        counts = {p: len(find_rocks(fr, [p], self.profiles)[0]) for p in PERIODS}
        vis = visual_period(fr.img)
        best = max(counts, key=counts.get) if any(counts.values()) else "-"
        msg = (f"เวลาเกม {self._tstr} ช่วง={self.period} (แหล่ง {self._src}) ใช้โปรไฟล์ {self.names} | แสงฉาก={vis} | "
               f"หินที่เห็น dawn={counts['dawn']} day={counts['day']} night={counts['night']}")
        log("[เวลา] " + msg)
        key = (self._tstr, self.period, self._src)
        if key != self._tkey and (time.time() - self._tui > 40 or self._tkey is None or key[1:] != self._tkey[1:]):
            self._tkey, self._tui = key, time.time()
            if self._tstr == "--:--":
                ui(f"⚠️ อ่านเวลาไม่ได้ ใช้แสงฉาก={PERIOD_TH.get(vis, vis)}")
            else:
                ui(f"🕐 {self._tstr} {PERIOD_TH[self.period]}")
        if best != "-" and best not in self.names and counts[best] >= 2 and counts[best] > 2 * max(
                [counts[n] for n in self.names if n in counts] + [0]):
            ui(f"⚠️ รูปหินไม่ตรงเวลา ({PERIOD_TH[best]}เจอมากกว่า)")
        log_time_row([time.strftime("%Y-%m-%d %H:%M:%S"), self._tstr, self.period, self._src, "+".join(self.names), vis,
                      f"{counts['dawn']}/{counts['day']}/{counts['night']}", self.nav.last or "", event])

    # ---------------------------------------------------------------- ไปจุดต่างๆ
    def go_search(self):
        if not self.search_pt:
            return True
        if not GO_SEARCH:
            ui("🔎 ไม่เดินกลับจุดมองหา → หมุนกล้องหาหินตรงนี้เลย")
            return True
        ui("📍 ไปจุดมองหา")
        ok = self.nav.goto(self.search_pt, GOTO_TOL, "จุดมองหา")
        if not ok:
            ui("⚠️ ไปจุดมองหาไม่ถึง (อ่านพิกัดไม่ได้?)")
        return ok

    def _bag_full_confirm(self):
        """วงแหวนกระเป๋า 'เหลือง' ต้องเห็นติดกัน 4 ครั้ง (ห่าง 0.5 วิ) ถึงถือว่าเต็มจริง (แสงเย็น/วงแหวนกระพริบเคยอ่านผิด)"""
        for _ in range(3):
            nap(0.5)
            if bag_state(self.frame(guard=False, fast=True)) != "full":
                log("[กระเป๋า] อ่านว่าเต็มครั้งเดียว ไม่ใช่เต็มจริง -> ข้าม")
                return False
        return True

    def _pull_back(self):
        """ต้นรอบ: ห่างจุดขุดเกิน PULL_BACK หน่วย (หรือหลุดพื้นที่) -> เดินกลับจุดตั้งต้นก่อนหาแร่ (fix79 ใช้ area_state)"""
        if not self.search_pt:
            return
        try:
            c = read_coords_once(self.dev.grab())
            if not c or area_state(c, self.search_pt)[0] == 0:
                return
            c = self.nav.read_stable()                         # อ่านเดี่ยวๆ เพี้ยนบ่อย (13422 -> 13122) ยืนยันด้วยค่าที่อ่านซ้ำตรงกัน + ซ่อมเลข
            if not c:
                return
            lv, why = area_state(c, self.search_pt)
            if lv == 0:
                return
            d = math.hypot(c[0] - self.search_pt[0], c[1] - self.search_pt[1])
            if d > 150:
                log(f"[จุดมองหา] พิกัด {c} ห่าง {d:.0f} มากผิดปกติ (อ่านเพี้ยน?) -> ไม่เดินกลับ")
                return
            self._return_home(why, count=(lv >= 2))
        except Stop:
            raise
        except Exception as e:
            log(f"[จุดมองหา] ดึงกลับผิดพลาด {e!r}")

    def _start_hungry(self):
        """foodhome1: เริ่มรันตอนหิวและช่อง 2 ว่าง -> กลับบ้านหยิบอาหารเลย ไม่ต้องรอกดพลาดครบ 2 ครั้งกลางทุ่ง"""
        if not (FOOD_HOME and HOME_DEPOSIT and EAT_ENABLED):
            return
        self.eat_if_hungry(force=True)
        if getattr(self, "_eat_fail", 0) >= 1:
            self._food_home_t, self._need_food, self._eat_fail = time.time(), True, 0
            self._eat_at = time.time() + 150

    def go_food_home(self):
        """foodhome1: วาร์ปกลับบ้าน ฝากแร่ หยิบอาหารจากกล่อง กิน แล้วกลับไปขุดต่อ (ไม่มีอาหารจริง = deposit_home หยุดบอทเอง)"""
        self._food_trip = True
        try:
            RockLoopBase.go_bag_box(self, "🍲 อาหารหมด → กดหินวาร์ปกลับบ้านไปหยิบจากกล่อง", "อาหารหมด — กลับบ้านแล้วแต่หยิบจากกล่องไม่สำเร็จ")
        finally:
            self._food_trip = self._need_food = False

    def go_bag_box(self, msg="🎒 กระเป๋าเต็ม → กดหินวาร์ปกลับบ้าน", stop_msg="กระเป๋าเต็ม — กดหินวาร์ปกลับบ้านแล้ว รอเคลียร์ของ"):
        """กระเป๋าเต็ม (วงแหวนเหลือง) -> กดหินวาร์ปกลับบ้าน แล้วหยุดรอผู้ใช้เคลียร์ของ"""
        ui(msg)
        try:
            fr = self.frame(guard=False, fast=True)
            log(f"[กระเป๋า] วัดวงแหวน: เส้นสีอุ่น {BAG_LAST.get('warm', 0):.0%} รางมืด {BAG_LAST.get('track', 0):.0%} เขียว {BAG_LAST.get('cool', 0):.0%} วงเหลือง {BAG_LAST.get('yellow', 0):.0%} ({BAG_LAST.get('n', 0)} มุม)")
            save_event("bagfull", fr)
            if PET_ALWAYS:                                         # pet4: กันปุ่มมือไปโดนสัตว์เลี้ยงแทนกล่อง ออกจากบ้านแล้วเรียกใหม่เอง
                self._pet_rest = max(getattr(self, "_pet_rest", 0.0), time.time() + 100.0)
                self._pet(False, "กลับบ้าน เก็บสัตว์เลี้ยงก่อน")
            self._pitch_t = 0.0                                    # fast1: กลับจากบ้านแล้วตั้งมุมกล้องใหม่
            self.dev.tap(*fr.A("warp_slot"))
            nap(14.0)                                              # รอร่ายวาร์ป
        except Stop:
            raise
        except Exception as e:
            log(f"[วาร์ป] กดผิดพลาด {e!r}")
        if HOME_DEPOSIT:
            ok = False
            try:
                self.dev.cam_start = HOME_CAM_START
                try:
                    ok = self.deposit_home()
                finally:
                    self.dev.cam_start = None
            except Stop:
                raise
            except Exception as e:
                import traceback
                log("[บ้าน] ฝากแร่พัง " + traceback.format_exc()[-800:].replace("\n", " / "))
            if ok:
                return
        raise Stop(stop_msg)

    def _close_bag(self):
        """กด X ขวาบนจนกลับหน้าเกม -> True | False"""
        for k in range(9):
            fr = self.frame(guard=False, fast=True)
            if sword_present(fr)[0]:
                return True
            # bagx1: X ของกระเป๋าอยู่มุมขวาสุดที่เดิมเสมอ หาเฉพาะตรงนั้น (27 ธ.ค. 08:23 แถบบนโปร่งใส เห็นหลังคาบ้านข้างหลังคล้าย X
            # กดผิดจุดซ้ำ 5 ครั้งแล้วออกจากเกมเอง) และสลับกดจุดตายตัวเสมอ ไม่พึ่งรูปอย่างเดียว
            c = find_tpl(fr, "close_x", (1140, 0, 1210, 75), 0.6) if k % 3 == 0 else None
            if k % 3 == 1:                                          # หน้ายืนยันค้างบังอยู่ -> ปิดหน้านั้นก่อน
                c = find_tpl(fr, "close_x", (680, 110, 900, 230), 0.6)
            self.dev.tap(*((c[1], c[2]) if c else (int(BAG_X[0] * fr.sx), int(BAG_X[1] * fr.sy))))
            nap(1.0)
        return sword_present(self.frame(guard=False, fast=True))[0]

    def trash_stone(self, why):
        """trash1: เปิดกระเป๋า -> กดหิน -> Destroy -> ยืนยัน -> ปิด -> จำนวนที่ลบ (0 = ไม่ได้ลบ)"""
        fr = self.frame(guard=False, fast=True)
        hp = player_hp(fr)
        if not sword_present(fr)[0] or (hp is not None and hp < 0.5):
            return 0
        ui(f"🗑 {why} → เปิดกระเป๋าลบหิน")
        t0, total, step = time.time(), 0, "เปิดกระเป๋า"
        try:
            self.dev.tap(int(BAG_BTN[0] * fr.sx), int(BAG_BTN[1] * fr.sy))
            ok = False
            for _ in range(5):
                nap(TRASH_WAIT)
                fr = self.frame(guard=False, fast=True)
                if bag_page_open(fr):
                    ok = True
                    break
            save_event("trash1_bag", fr)
            for _ in range(4 if ok else 0):                          # หินเกิน 999 = หลายช่อง
                step = "หาช่องหิน"
                m = find_bag_stone(fr)
                if not m:
                    break
                self.dev.tap(m[1], m[2])
                nap(TRASH_WAIT)
                fr = self.frame(guard=False, fast=True)
                save_event("trash2_item", fr)
                step = "อ่านชื่อ Stone"
                n = stone_title(fr.img[int(80 * fr.sy):int(190 * fr.sy), int(0.55 * fr.w):int(0.96 * fr.w)])
                b = find_destroy(fr) if n else None
                log(f"[ลบหิน] ช่อง {m} ชื่ออ่านได้ Stone X {n} ปุ่ม Destroy {b}")
                if not n or not b:
                    break
                self.dev.tap(*b)
                nap(TRASH_WAIT)
                fr = self.frame(guard=False, fast=True)
                save_event("trash3_ask", fr)
                step = "หน้ายืนยัน"
                n2 = stone_title(fr.img[int(190 * fr.sy):int(262 * fr.sy), int(0.425 * fr.w):int(0.66 * fr.w)], 0.74)
                c = find_destroy(fr, confirm=True)
                log(f"[ลบหิน] หน้ายืนยัน Stone X {n2} ปุ่ม {c}")
                if n2 != n or not c:
                    x = find_tpl(fr, "close_x", (700, 120, 860, 220), 0.6)
                    if x:
                        self.dev.tap(x[1], x[2])
                        nap(0.8)
                    break
                self.dev.tap(*c)
                total += n
                nap(TRASH_WAIT + 0.4)
                fr = self.frame(guard=False, fast=True)
                step = "ครบ"
            if ok:
                save_event("trash4_after", fr)
        except Stop:
            raise
        except Exception as e:
            log(f"[ลบหิน] พลาดตอน{step} {e!r}")
        if not self._close_bag():
            save_event("trash_noclose", self.frame(guard=False, fast=True))
            raise Stop("เปิดกระเป๋าแล้วปิดไม่ได้")
        self._php = None
        if total:
            ui(f"🗑 ลบหินแล้ว {total} ก้อน ({time.time() - t0:.0f} วิ) → ขุดต่อ")
        else:
            ui(f"⚠️ ลบหินไม่สำเร็จ (ติดตอน{step})")
        return total

    def trash_when_full(self):
        """กระเป๋าเต็ม -> ลบหินก่อน -> True = ขุดต่อได้ | False = กลับบ้านฝากแร่"""
        if getattr(self, "_trash_off", False):
            return False
        ores = self.stats.get("เก็บ", 0)
        if ores - getattr(self, "_trash_at", -999) < TRASH_MIN_ORES:
            ui("🗑 ลบหินแล้วกระเป๋ายังเต็ม → กลับบ้านฝากแร่")
            self._trash_at = -999
            return False
        if not self.trash_stone("กระเป๋าเต็ม"):
            return False
        self._trash_at = ores
        nap(0.5)
        self.bag_full = bool(bag_state(self.frame(guard=False, fast=True)) == "full" and self._bag_full_confirm())
        return not self.bag_full

    def trash_test(self):
        """ลองจริงครั้งเดียวต่อการรัน ตอนหินยังน้อย: ใช้ไม่ได้ -> ปิดระบบ กลับบ้านแบบเดิม"""
        if getattr(self, "_trash_tested", False) or self.stats.get("เก็บ", 0) < TRASH_TEST_ORES:
            return
        if not sword_present(self.frame(guard=False, fast=True))[0]:      # มีหน้าต่างบังอยู่ ลองใหม่ก้อนหน้า
            return
        self._trash_tested = True
        if not self.trash_stone("ลองระบบลบหิน"):
            self._trash_off = True
            ui("🗑 ปิดระบบลบหินรอบนี้ ใช้กลับบ้านฝากแร่แบบเดิม")

    @staticmethod
    def _menu_box_name(fr):
        """แถบชื่อบนสุดกลางจอ (0-32px) ของเมนู -> "locker" | "sell" | None"""
        import copy
        t = copy.copy(fr)
        t.img = fr.img.copy()
        t.img[int(36 * fr.sy):] = 0
        t.img[:, :int(480 * fr.sx)] = 0
        t.img[:, int(740 * fr.sx):] = 0
        lab = find_box_label(t, scene=False)
        log(f"[บ้าน] ชื่อบนสุดของเมนู: {lab[3] if lab else 'ไม่ใช่กล่องเรา'}")
        return lab[3] if lab else None

    def _find_box_menu(self):
        """เมนูของใกล้ตัวเปิดอยู่: กดลูกศรเลือกชิ้นถัดไปจนเจอกล่องของเราที่มีปุ่ม Open the box -> ตำแหน่งปุ่ม | None
        เอา Crystal Locker ก่อน วนครบแล้วไม่มีถึงใช้ sell"""
        for want in BOX_NAMES:
            seen = set()
            for k in range(10):
                fr = self.frame(guard=False, fast=True)
                if sword_present(fr)[0]:                         # เมนูปิดไปแล้ว
                    return None
                ob = find_tpl(fr, "open_box", (700, 180, 1210, 420), OPEN_TPL_THR)
                nm = self._menu_box_name(fr) if ob else None
                if ob and nm is None:                            # box2: เห็นปุ่ม Open the box แต่อ่านชื่อไม่ออก (ตัวหนังสือเขียวบนพื้นหญ้าเขียว)
                    self._name_unread = True
                    if k == 0:
                        save_event("home_noname", fr)
                seen.add(nm)
                if ob and nm == want:
                    return ob
                self.dev.tap(int(MENU_NEXT[0] * fr.sx), int(MENU_NEXT[1] * fr.sy))
                nap(1.2)
            if not seen & set(BOX_NAMES):                        # วนครบแล้วไม่มีกล่องเราเลย
                return None
        return None

    def _tap_hand_menu(self, pt):
        """กดรูปมือที่ pt -> รอเมนู -> ปุ่ม Open the box ของกล่องเรา | None (ปิดเมนูที่ไม่ใช่ให้แล้ว)"""
        self.dev.tap(*pt)
        for _ in range(4):
            nap(0.9)
            fr = self.frame(guard=False, fast=True)
            if not sword_present(fr)[0]:                         # ปุ่มดาบหาย = เมนูขึ้น
                ob = self._find_box_menu()
                if ob:
                    return ob
                if not sword_present(self.frame(guard=False, fast=True))[0]:
                    self.dev.tap(*fr.A("hand_guess"))            # ไม่ใช่กล่องเรา: กดซ้ำเพื่อปิด
                    nap(1.0)
                return None
        return None

    def _refill(self):
        """refill1: หน้าต่างกล่องเปิดอยู่ ฝากแร่แล้ว -> ของใช้ชิ้นไหนใกล้หมด กดหยิบจากกล่อง (ฝั่งขวา) 1 ช่อง"""
        fr = self.frame(guard=False, fast=True)
        for zn, z in (("bag", BAG_ZONE), ("box", BOX_ZONE)):      # ภาพขนาดจริงไว้ตรวจเลข
            x1, y1, x2, y2 = fr.box(z)
            save_event("count_" + zn, type("Crop", (), {"img": fr.img[max(0, y1):y2, max(0, x1):x2]})())
        for icon, name, low in REFILL:
            if icon != "use_food":                               # fixbag1: ของซ่อมอยู่ในกระเป๋าช่าง ไม่ต้องหยิบมาถือให้หนัก เว้นแต่หน้าต่างซ่อมบอกว่าใกล้หมดจริง
                left = (getattr(self, "_mat", None) or {}).get(icon)
                if left is None or left >= low:
                    log(f"[หยิบของ] {name} อยู่ในกระเป๋าช่าง เหลือ {left if left is not None else 'ยังไม่รู้'} ไม่หยิบ")
                    continue
                b = find_ore_slot(self.frame(guard=False, fast=True), icon, BOX_ZONE, ORE_TPL_THR)
                if b:
                    self.dev.tap(b[1], b[2])
                    nap(1.2)
                    ui(f"📥 {name}ใกล้หมด (เหลือ {left}) → หยิบจากกล่อง")
                    self._mat[icon] = None
                else:
                    ui(f"⚠️ {name}ใกล้หมด (เหลือ {left}) และในกล่องไม่มี")
                continue
            have = None
            for _ in range(2):                                   # อ่านซ้ำ กันข้อความลอยบัง
                fr = self.frame(guard=False, fast=True)
                m = find_ore_slot(fr, icon, BAG_ZONE, ORE_TPL_THR)
                have = read_count(fr, m) if m else 0
                if have is not None and have >= low:
                    break
                nap(0.8)
            always = icon in REFILL_ALWAYS
            seen = self.__dict__.setdefault("_cnt_seen", {})
            if have is not None and have < low and seen.get(icon, 0) >= 3 * low:
                log(f"[หยิบของ] {name} อ่านได้ {have} แต่รอบก่อน {seen[icon]} -> น่าจะอ่านเลขตก รอบนี้ยังไม่หยิบ")
                have, seen[icon] = None, 0                       # cnt4: อ่าน 219 เป็น 9 แล้วหยิบมาหมด; ถ้ารอบหน้ายังอ่านได้น้อยอยู่ค่อยเชื่อ
            elif have is not None:
                seen[icon] = have
            log(f"[หยิบของ] {name} ในกระเป๋า {have} ({'หยิบทุกครั้งที่กล่องมี' if always else f'หยิบเมื่อน้อยกว่า {low}'})")
            if not always and (have is None or have >= low or (have > 0 and not REFILL_BY_COUNT)):
                continue
            b = find_ore_slot(fr, icon, BOX_ZONE, ORE_TPL_THR)
            if not b and always and (have is None or have >= low):
                continue                                         # กล่องไม่มี และของในกระเป๋ายังพอ
            if not b:
                ui(f"⚠️ {name}ใกล้หมด (เหลือ {have}) และในกล่องไม่มี")
                save_event("refill_none", fr)
                continue
            self.dev.tap(b[1], b[2])
            nap(1.2)
            fr = self.frame(guard=False, fast=True)
            m = find_ore_slot(fr, icon, BAG_ZONE, ORE_TPL_THR)
            now = read_count(fr, m) if m else 0
            ui(f"📥 หยิบ{name}จากกล่อง (เดิม {have} → {now if now is not None else '?'})")
            save_event("refill", fr)

    def deposit_home(self):
        """ถึงบ้านแล้ว: กดรูปมือ (กล่องอยู่ใกล้จุดวาร์ป) -> ถ้าไม่ขึ้นค่อยหมุนหาป้ายกล่องแล้วเดินเข้าไป -> Open the box
        -> กดแร่ทีละช่อง (ภาพเปลี่ยนทุกครั้งที่กด) -> กด X -> กลับไปจุดขุด -> True | False = ทำไม่สำเร็จ (บอทหยุด แจ้งผู้ใช้)"""
        d = self.dev
        ui("🏠 ถึงบ้าน → หากล่อง")
        nap(2.0)
        set_coord_ref(HOME_WARP_PT)                              # วาร์ปมาแล้ว ตำแหน่งกระโดด: ตั้งค่าอ้างอิงพิกัดใหม่
        self.nav.last = HOME_WARP_PT
        self._name_unread = False
        for _ in range(8):                                       # รอฉากโหลดเสร็จ
            if sword_present(self.frame(guard=False, fast=True))[0]:
                break
            nap(1.0)
        ob = None
        for k in range(8):                                       # กล่องย้ายมาใกล้จุดวาร์ปแล้ว: กดมือได้เลยไม่ต้องเดิน
            if k >= 1 and not getattr(self, "_name_unread", False):
                break                                            # box3: กดมือแล้วเมนูไม่ขึ้น = อยู่ห่างกล่อง -> ไปเดินเข้าใกล้ข้างล่าง (ผู้ใช้บอก)
            if getattr(self, "_name_unread", False):             # box2: หันกล้องให้พื้นหลังชื่อเปลี่ยน แล้วกดมือใหม่ (26 ธ.ค. 04:02 อ่านชื่อไม่ออก เลยไม่ฝาก)
                ui("🔄 อ่านชื่อกล่องไม่ออก (หญ้าบังสี) → หันกล้องแล้วลองใหม่")
                self.cam.turn_left_blind(CAM_SCAN_SHIFT)
                nap(0.6)
            fr = self.frame(guard=False, fast=True)
            h = find_hand(fr)
            pt = h or fr.A("hand_guess")
            ui(f"✋ กด{'รูปมือ' if h else 'ตำแหน่งมือ'} ({k + 1})")
            ob = self._tap_hand_menu(pt)
            if ob:
                break
        turns = 0
        self._name_unread = False
        for step in range(24 if not ob else 0):                  # box3: เห็นป้ายกล่อง -> เดินเข้าหากล่องทีละนิด แล้วกดมือ จนเมนูขึ้น
            fr = self.frame(guard=False, fast=True)
            lab = None if self._name_unread else find_box_label(fr)
            if lab is None:
                if turns >= 14:
                    break
                turns += 1
                ui(f"🔄 {'อ่านชื่อกล่องไม่ออก' if self._name_unread else 'ยังไม่เห็นกล่อง'} หมุนหา {turns}/14")
                self.cam.turn_left_blind(CAM_SCAN_SHIFT)
                nap(0.6)
                if not self._name_unread:
                    continue
                self._name_unread = False
            else:
                dx = (lab[0] - fr.w / 2.0) / fr.sx               # ตัวกล่องอยู่ใต้ป้าย ~200px, ตัวละครอยู่กลางจอสูง ~420
                dy = lab[1] / fr.sy + 200 - 420
                ms = int(max(300, min(700, 2.0 * math.hypot(dx, dy))))
                log(f"[บ้าน] เห็นป้าย {lab[3]} ที่ {lab[0]},{lab[1]} -> เดินเข้าหา ({dx:+.0f},{dy:+.0f}) {ms}ms")
                ui("🚶 ยังห่างกล่อง → เดินเข้าไปใกล้แล้วกดมือ")
                d.joystick(dx, dy, ms)
                nap(0.6)
                fr = self.frame(guard=False, fast=True)
            ob = self._tap_hand_menu(find_hand(fr) or fr.A("hand_guess"))
            if ob:
                break
        if not ob:
            ui("⚠️ หากล่อง / ปุ่ม Open the box ไม่เจอ")
            save_event("home_nobox", self.frame(guard=False, fast=True))
            return False
        ui("📦 กด Open the box")
        d.tap(ob[1], ob[2])
        bag_ok = False
        for _ in range(8):
            nap(0.8)
            fr = self.frame(guard=False, fast=True)
            if find_tpl(fr, "my_bag", (20, 30, 300, 130), MYBAG_TPL_THR):
                bag_ok = True
                break
        if not bag_ok:
            ui("⚠️ หน้าต่างกล่องไม่ขึ้น")
            save_event("home_nobag", fr)
            return False
        moved = 0
        for _ in range(40):
            fr = self.frame(guard=False, fast=True)
            hits = [m for m in (find_ore_slot(fr, n, BAG_ZONE, ORE_TPL_THR) for n in DEPOSIT_ORES) if m]
            if not hits:
                break
            m = max(hits)
            d.tap(m[1], m[2])                                    # ช่องนี้ย้ายเข้ากล่อง ช่องอื่นเลื่อน -> อ่านภาพใหม่ทุกครั้ง
            moved += 1
            nap(0.8)
        ui(f"📦 ย้ายแร่เข้ากล่อง {moved} ช่อง")
        save_event("home_deposit", self.frame(guard=False, fast=True))
        try:
            self._refill()
        except Stop:
            raise
        except Exception as e:
            log(f"[หยิบของ] พลาด {e!r}")
        for _ in range(3):
            fr = self.frame(guard=False, fast=True)
            d.tap(int(CLOSE_X[0] * fr.sx), int(CLOSE_X[1] * fr.sy))
            nap(1.5)
            if sword_present(self.frame(guard=False, fast=True))[0]:
                break
        fr = self.frame(guard=False, fast=True)
        if not sword_present(fr)[0]:
            ui("⚠️ ปิดหน้าต่างกล่องแล้วไม่เห็นปุ่มดาบ")
            save_event("home_noclose", fr)
            return False
        self.bag_full = False
        self.stats["กลับบ้านสำเร็จ"] += 1
        trip = getattr(self, "_food_trip", False)
        if (moved == 0 and not trip) or (bag_state(fr) == "full" and self._bag_full_confirm()):
            ui("⚠️ ฝากแร่แล้วกระเป๋ายังเต็ม (มีของอื่นเต็มกระเป๋า)")
            return False
        ui("✅ ฝากแร่เสร็จ → กลับไปขุดต่อ")
        if trip:
            self._eat_at = self._eat_fail = 0
        self.eat_if_hungry(force=True)
        if trip and self._eat_fail:                              # ยืนอยู่บ้าน: ลองอีกครั้งเดียว ไม่ได้ก็หยุดตรงนี้ ไม่ออกไปกลางทุ่งทั้งที่ไม่มีอาหาร
            nap(2.0)
            self._eat_at = 0
            self.eat_if_hungry(force=True)
        if not self.search_pt or math.hypot(self.search_pt[0] - HOME_WARP_PT[0], self.search_pt[1] - HOME_WARP_PT[1]) < 20:
            self.search_pt = MINE_PT
        self._reload_if_new()
        self._last_prog_t = time.time()
        self.fast_walk(HOME_EXIT_PT, 4, 7, first_ms=1200)        # exit1: ลงบันไดก่อน (ก้าวทดสอบสั้น กันเดินเข้าบ้าน)
        if not self.fast_walk(self.next_ore_pt(self.search_pt), 10, 16):
            self._return_home("ฝากแร่เสร็จ กลับจุดขุด", count=False)
        self._last_prog_t = time.time()
        return True

    def _reload_if_new(self):
        """reload1: ฝากของเสร็จ ยืนอยู่บ้านปลอดภัย -> ถ้ามีโค้ดใหม่ลงเครื่องแล้ว เริ่มตัวเองใหม่ด้วยโค้ดนั้น (ไม่ต้องหยุดบอทกลางทุ่ง)"""
        try:
            cmd = reload_cmd(sys.argv, HOME_WARP_PT, _T_LOAD)
        except Exception as e:
            log(f"[โค้ดใหม่] ใช้ชุดเดิมต่อ: {type(e).__name__}: {e}")
            return
        if not cmd:
            return
        ui("🔄 มีโค้ดใหม่ → เริ่มบอทใหม่จากที่บ้าน")
        try:
            sys.stdout.flush()
            os.execv(cmd[0], cmd)
        except OSError as e:
            log(f"[โค้ดใหม่] เริ่มใหม่ไม่ได้ {e}")

    def go_box(self):
        if not self.box_pt:
            log("[กล่อง] ยังไม่ได้ตั้ง BOX_COORD -> ข้ามขั้นไปกล่อง")
            ui("⏭ ข้ามกล่อง (ยังไม่ตั้ง BOX_COORD)")
            return None
        ui("🏠 ไปกล่อง")
        ok = self.nav.goto(self.box_pt, BOX_TOL, "กล่อง")
        for k in range(6):                     # ใกล้กล่องแล้วรูปมือจะขึ้น ถ้ายังไม่ขึ้นขยับเข้าใกล้อีกนิด
            fr = self.frame()
            seen, score = hand_present(fr)
            log(f"[กล่อง] ตรวจรูปมือ คะแนน {score:.2f} (เกณฑ์ {HAND_THRESHOLD}) {'เห็น' if seen else 'ยังไม่เห็น'}")
            if seen:
                self.stats["กลับบ้านสำเร็จ"] += 1
                ui("🏠 ✅ กลับบ้านสำเร็จ")
                self.report_time("กลับบ้านสำเร็จ")
                return True
            self.dev.joystick(random.uniform(-1, 1), random.uniform(-1, 1), 450)
            nap(0.8)
        ui("⚠️ ถึงกล่องแล้วไม่เห็นรูปมือ")
        self.report_time("กลับบ้านไม่สำเร็จ")
        return False

    # ---------------------------------------------------------------- มองหา / เดินเข้าหา / ตี
    def explore(self):
        if self.wander_left <= 0:
            self.wander_ang = random.uniform(-math.pi * 0.8, math.pi * 0.8)
            self.wander_left = random.randint(2, 3)
        self.wander_left -= 1
        self.dev.joystick(math.sin(self.wander_ang), -math.cos(self.wander_ang), EXPLORE_MS)
        nap(0.3)

    # ---- iron1: เดินไปพิกัดแบบ "อ่านพิกัด -> หันจอไปทางเป้า -> เดิน -> รอเลขตามทัน -> เช็กซ้ำ"
    def _wait_coord_still(self, still=0.8, cap=4.0):
        """เลขพิกัดบนจอตามตัวจริงช้า: รอจนรูปตัวเลขไม่เปลี่ยนนาน still วินาที (เทียบภาพ ไม่ต้อง OCR) ไม่เกิน cap วินาที"""
        def digits():
            c = self.frame(guard=False, fast=True).crop(LAYOUT_ROI[_LAST_LAYOUT[0] or "C"]["coords"])
            if c is None or not c.size:
                return None
            g = c.min(axis=2).astype(np.float32)             # ตัวเลขขาวบนพื้นเข้ม: ตัดเกณฑ์ตามความต่างของภาพเอง (ใช้ได้ทั้งกลางวัน/กลางคืน)
            lo, hi = float(np.median(g)), float(np.percentile(g, 98))
            return g > lo + 0.5 * (hi - lo)
        t0 = time.time()
        try:
            prev, t_same = digits(), time.time()
            while time.time() - t0 < cap:
                nap(0.3)
                cur = digits()
                if prev is None or cur is None or cur.shape != prev.shape:
                    return False
                if float((cur ^ prev).sum()) > 0.10 * max(20.0, float(prev.sum())):     # เลขเปลี่ยน = ยังตามไม่ทัน
                    t_same = time.time()
                prev = cur
                if time.time() - t_same >= still:
                    return True
        except Stop:
            raise
        except AreaOut:
            raise
        except Exception as e:
            log(f"[เดิน] รอเลขพิกัดนิ่งพลาด {e!r}")
        return False

    def _turn_k(self, new=None):
        """ตัวคูณระยะหมุนกล้อง (1.0 = CAM_SCAN_SHIFT ต่อ 60°) เรียนรู้จากทิศที่เดินได้จริง เก็บข้ามรอบรัน"""
        if new is not None:
            self._tk = max(0.65, min(1.05, new))
            try:
                with open(TURN_K_FILE, "w") as f:
                    json.dump({"k": round(self._tk, 3)}, f)
            except Exception:
                pass
        elif getattr(self, "_tk", None) is None:
            try:
                with open(TURN_K_FILE) as f:
                    self._tk = max(0.65, min(1.05, float(json.load(f)["k"])))      # cam2: ค่าจริงเครื่องนี้ 0.78-0.86 กันค่าที่เรียนเพี้ยนตอนเดินวน (27 ธ.ค.)
            except Exception:
                self._tk = 1.0
        return self._tk

    def _face(self, d, f):
        """หันจอไปทาง d (จำนวนเชิงซ้อนในพิกัดเกม) จากทิศหน้าจอปัจจุบัน f -> (ทิศหน้าจอใหม่โดยประมาณ, องศาที่หมุน: บวก=ซ้าย)"""
        deg = math.degrees(cmath.phase(d / f))
        if not self.cam.ok or abs(deg) < FACE_MIN_DEG:
            return f, 0.0
        ui(f"🎥 หันจอไปทางเป้า {'ซ้าย' if deg > 0 else 'ขวา'} {abs(deg):.0f}°")
        px = abs(deg) / 60.0 * CAM_SCAN_SHIFT * self._turn_k()
        (self.cam.turn_left_blind if deg > 0 else self.cam.turn_right_blind)(px)
        nap(0.4)
        return d / abs(d), deg

    def _sidestep(self, side, n):
        """ติดของ: ถอย -> เลี่ยงข้าง -> เดินผ่านไปข้างหน้า (เช็กเลือดทุกช่วง)"""
        for dx, dy, ms in ((0, 1, 900), (side, 0, 1600 + 400 * n), (0, -1, 1800)):
            self.dev.joystick(dx, dy, ms)
            self.frame(guard=False, fast=True)

    def _no_turn(self, pos):
        """crystal22: แถวบ้าน เดินด้วยจอยอย่างเดียว ไม่หมุนกล้อง (ชนกำแพงแล้วทิศที่คำนวณเพี้ยน หมุนกลับไปกลับมาจนหลงในบ้าน)"""
        return False

    def _walk_abort(self):
        """crystal27: เช็กก่อนทุกก้าวของการเดินไกล -> True = จัดการเรื่องด่วนให้แล้ว เลิกเดินรอบนี้"""
        return False

    def fast_walk(self, target, tol=7, max_steps=6, first_ms=2200):
        """เดินไปพิกัด (อ่านพิกัด 1 ครั้งต่อก้าว)  -> True ถึงแล้ว | False ไม่ถึง
        1) รอเลขพิกัดนิ่งแล้วอ่าน  2) ยังไม่รู้ทิศจอ: เดินหน้าสั้นๆ ดูว่าเลขเปลี่ยนไปทางไหน  3) หันจอไปทางเป้า
        4) เดินตรงไป  5) หยุดรอเลขตามทัน เช็กซ้ำ แก้ทิศ/อัตราหมุนจากผลจริง  6) เลขแทบไม่ขยับ = ติดของ -> ถอย เลี่ยงข้าง
        เลขเชิงซ้อน: f = ทิศที่หน้าจอหัน (พิกัดเกม), ซ้าย = f*i, ขวา = -f*i"""
        def rd():
            self._wait_coord_still()
            for _ in range(3):
                fr = self.frame(guard=False, fast=True)          # ผ่าน frame() = เช็กเลือด/ตีสวนระหว่างเดิน
                c = read_coords_once(fr)
                self.frame(guard=False, fast=True)               # อ่านพิกัดนาน ~10 วิ: เช็กเลือดซ้ำทันทีหลังอ่าน
                if c:
                    return complex(*c)
                nap(0.4)
            return None
        tgt = complex(*target)
        pos = rd()
        f, speed, known_speed, stuck, side = None, 0.003, False, 0, random.choice((-1, 1))
        acc, acc_ms = 0j, 0                                  # exit3: ก้าวทดสอบสั้นๆ ได้ทีละ 2 หน่วย รวมหลายก้าวจนรู้ทิศจอ
        odd_n = 0
        for step in range(max_steps):
            if self._walk_abort():
                return True
            if pos is None:
                log("[เดินเร็ว] อ่านพิกัดไม่ได้")
                return False
            d = tgt - pos
            log(f"[เดินเร็ว] ก้าว {step + 1}: ({pos.real:.0f},{pos.imag:.0f}) -> ({tgt.real:.0f},{tgt.imag:.0f}) ห่าง {abs(d):.0f}")
            hb = HOUSE_BACK
            if hb[0] <= pos.real <= hb[2] and hb[1] <= pos.imag <= hb[3] and not getattr(self, "_via", False) \
                    and tuple(target) != HOUSE_BACK_VIA and tgt.imag < hb[1] + 5:
                ui("🏠 อยู่หลังบ้าน → อ้อมไปทางตะวันออกก่อน")
                self._via = True
                try:
                    self.fast_walk(HOUSE_BACK_VIA, 7, 9, first_ms=1500)
                    return self.fast_walk(target if target[0] > 6352 else MINE_PT, max(tol, 7), 9)
                finally:
                    self._via = False
            if abs(d) <= tol:
                return True
            turned = 0.0
            if f is None:
                cmd, ms = complex(1, 0), first_ms                    # เดินหน้าสั้นๆ เพื่อรู้ทิศจอ
            else:
                if not self._no_turn((pos.real, pos.imag)):
                    f, turned = self._face(d, f)
                cmd = d / f                                      # เศษมุมที่เหลือ (หรือกล้องหมุนไม่ได้) ชดเชยด้วยจอย
                cmd /= abs(cmd)
                ms = int(min(4000, max(500, 0.9 * abs(d) / speed)))
            self.dev.joystick(-cmd.imag, -cmd.real, ms)
            nap(0.8)                                             # ให้เลขเริ่มตามก่อน แล้ว rd() รอจนนิ่ง
            new = rd()
            if new is None:
                return False
            mv = new - pos
            pos = new
            if abs(mv) < 2 or (known_speed and abs(mv) < 0.35 * speed * ms):
                stuck += 1
                if stuck >= 4:
                    log("[เดินเร็ว] ติดสิ่งกีดขวาง เลิกเดิน")
                    return False
                if abs(tgt - pos) <= tol:
                    continue
                if f is None and self.cam.ok and stuck <= 3:     # exit4: ยังไม่รู้ทิศจอแล้วเดินชนกำแพง -> หันกล้อง ~120° แล้วทดสอบใหม่ (เดิมดันกำแพงเดิมซ้ำ เสีย ~1 นาที 25 ธ.ค. 20:04)
                    ui("🔄 เดินชนกำแพงตั้งแต่ก้าวแรก → หันไปทางอื่น")
                    for _ in range(2):
                        self.cam.turn_left_blind(CAM_SCAN_SHIFT)
                        nap(0.3)
                    acc, acc_ms = 0j, 0
                    pos = rd()
                    continue
                ui(f"🧱 เลขแทบไม่ขยับ ({abs(mv):.0f} หน่วย) = ติดของ → ถอยแล้วเลี่ยง{'ขวา' if side > 0 else 'ซ้าย'}")
                self._sidestep(side, stuck - 1)
                if stuck >= 2:
                    side = -side                                 # เลี่ยงข้างเดิม 2 ครั้งไม่พ้น ลองอีกข้าง
                nap(0.8)
                pos = rd()
                continue
            stuck = 0
            if f is None and abs(mv) < 3:                        # exit3: เดิมไม่เรียนทิศเลยถ้าขยับ <3 หน่วย เดินผิดทางตรงไปเรื่อยๆ จนหลุดไปหลังบ้าน
                acc, acc_ms = acc + mv, acc_ms + ms
                if abs(acc) >= 3:
                    f = acc / abs(acc)
                    speed = min(0.006, max(0.0012, abs(acc) / acc_ms))
                continue
            if abs(mv) >= 3:                                     # ปรับทิศ/ความเร็ว/อัตราหมุนจากที่เดินได้จริง
                fm = (mv / cmd) / abs(mv)
                if turned and abs(turned) >= 40 and abs(mv) >= 6:
                    err = math.degrees(cmath.phase(fm / f))
                    real = turned + err                          # องศาที่จอหมุนไปจริง
                    if abs(err) <= 60 and real * turned > 0:
                        self._turn_k(self._turn_k() * (0.5 + 0.5 * max(0.6, min(1.7, turned / real))))
                    log(f"[เดินเร็ว] สั่งหัน {turned:+.0f}° ได้จริง ~{real:+.0f}° (ตัวคูณ {self._turn_k():.2f})")
                odd = f is not None and not turned and self._no_turn((pos.real, pos.imag)) and abs(math.degrees(cmath.phase(fm / f))) > 35
                odd_n = odd_n + 1 if odd else 0
                if not odd or odd_n >= 2 or abs(mv) >= 0.7 * speed * ms:      # crystal23: เพี้ยน 2 ก้าวติด/เดินได้เต็มก้าว = ทิศเดิมผิดเอง
                    odd_n = 0
                    f = fm                                       # ไม่ได้หมุนกล้อง แต่ทิศเพี้ยนมาก = ไถลตามกำแพง ไม่ใช่จอหัน
                speed = min(0.006, max(0.0012, abs(mv) / ms))
                known_speed = True
        return pos is not None and abs(tgt - pos) <= tol * 1.5

    def return_pt(self, default):
        """จุดที่จะเดินกลับเมื่อหลุดพื้นที่ (บอทที่จำจุดแร่ได้จะเลือกจุดที่ลึกเข้าไปในดงแร่)"""
        return default

    def next_ore_pt(self, default):
        """จุดที่จะเดินไปขุดต่อ (หลังฝากแร่/เริ่มจากบ้าน) บอทที่จำจุดแร่ได้จะเลือกจุดที่ยังมีแร่เหลือแทน"""
        return default

    def _rocks_now(self):
        fr = self.frame()
        rocks, _ = self.rocks_in(fr)
        if GATE_LAST:
            log("[กรอง] ตัดก้อนที่ไม่ใช่แร่: " + ", ".join(f"{k}={v}" for k, v in GATE_LAST.items()))
        return sorted((r for r in rocks if not self.blacklisted(r) and float(r.get("gref", r["dist"])) <= getattr(self, "rock_limit", MAX_ROCK_GREF)), key=rock_rank)

    def scan360(self):
        """หมุนรอบตัวแบ่ง CAM_SCAN_SLICES ช่วง: เช็กภาพ -> หมุนซ้าย -> เช็กภาพ ...
        เจอหิน (ยืนยันซ้ำ 2 เฟรม): ถ้าใกล้พอ (<= SCAN_STOP_NEAR) ล็อกเลย
        ถ้ายังไกล และ SCAN_FULL_NEAREST เปิดอยู่ -> หมุนต่อให้ครบรอบ จำช่วงที่เจอหินใกล้สุด แล้วหมุนย้อนกลับไปล็อกก้อนนั้น"""
        n = CAM_SCAN_SLICES if self.cam.ok else 1
        n_done = n
        best = None                                           # (gref, ช่วงที่เจอ k, หิน)
        for k in range(n):
            rocks = self._rocks_now()
            if rocks:
                again = self._rocks_now()                    # กันเห็นผิดเฟรมเดียว
                hit = [r for r in again if math.hypot(r["base"][0] - rocks[0]["base"][0], r["base"][1] - rocks[0]["base"][1]) < 120]
                if hit:
                    r0 = hit[0]
                    g = float(r0.get("gref", r0["dist"]))
                    ui(f"🪨 เจอหิน {len(again)} ก้อน (ช่วง {k + 1}/{n}) ใกล้สุดห่าง {g:.0f}")
                    log(f"[หา] ใกล้สุดฐาน={r0['base']} gref={g:.0f}")
                    if best is None or g < best[0]:
                        best = (g, k, r0)
                    if not SCAN_FULL_NEAREST or n == 1 or g <= SCAN_STOP_NEAR:
                        return r0                              # ใกล้พออยู่แล้ว (หรือปิดโหมดหมุนครบรอบ)
                else:
                    log("[หา] เห็นหินเฟรมเดียว ไม่ยืนยัน -> ข้าม")
            n_done = k + 1
            if SCAN_HALF_SLICES and best is not None and n_done >= SCAN_HALF_SLICES and n_done < n:
                break                                         # ครึ่งรอบแล้วเจอหิน: พอ เลือกก้อนใกล้สุดในนี้
            if k < n - 1:
                ui(f"🔄 {'หมุนต่อหาก้อนที่ใกล้กว่า' if best else 'ไม่เจอ หมุนซ้าย'} {k + 1}/{n}  (ช่วงละ {360 // n}°)")
                self.cam.turn_left_blind(CAM_SCAN_SHIFT)
                nap(0.3)
        if best is None:
            return None
        g, bk, r0 = best
        if n_done < n:                                       # หมุนมาแค่ครึ่งรอบ: หมุนกลับขวาไปหาก้อนใกล้สุดแทนการหมุนซ้ายครบรอบ
            back = n_done - 1 - bk
            if back > 0:
                ui(f"↩️ ก้อนใกล้สุดอยู่ช่วง {bk + 1}/{n_done} (ห่าง {g:.0f}) → หมุนกลับขวา {back} ช่วง")
                for _ in range(back):
                    self.cam.turn_right_blind(CAM_SCAN_SHIFT)
                    nap(0.3)
                for _ in range(2):
                    rocks = self._rocks_now()
                    if rocks:
                        return rocks[0]
                    nap(0.3)
                log("[หา] หมุนกลับมาแล้วไม่เห็นหิน (กล้องคลาด) -> หาใหม่")
                return None
            return r0
        if bk == n - 1:
            return r0                                        # ก้อนที่ใกล้สุดอยู่ช่วงสุดท้าย = หันอยู่ทางนั้นแล้ว
        turns = bk + 1                                       # จากช่วงสุดท้ายหมุนซ้ายต่อให้ครบรอบ แล้วไปอีก bk ช่วง
        ui(f"↩️ ก้อนใกล้สุดอยู่ช่วง {bk + 1}/{n} (ห่าง {g:.0f}) → หมุนกลับไปหา")
        for _ in range(turns):
            self.cam.turn_left_blind(CAM_SCAN_SHIFT)
            nap(0.3)
        for _ in range(2):                                   # ยืนยันว่าเห็นก้อนนั้นจริง (เดดเร็กโคนิงอาจคลาดเล็กน้อย)
            rocks = self._rocks_now()
            if rocks:
                log(f"[หา] หมุนกลับมาแล้ว เห็น {len(rocks)} ก้อน ใกล้สุด gref={rocks[0].get('gref', 0):.0f}")
                return rocks[0]
            nap(0.3)
        log("[หา] หมุนกลับมาแล้วไม่เห็นหิน (กล้องคลาด) -> หาใหม่")
        return None

    def nearby_target(self):
        """หลังตี+เก็บเสร็จ: มีหินอยู่ใกล้ตัวไหม -> คืนก้อนที่ใกล้สุด (ล็อกแล้วหันตรงตามขั้นตอน) ไม่มี = None"""
        fr = self.frame()
        feet = fr.A("char_feet")
        rocks, _ = self.rocks_in(fr)
        rocks = [r for r in rocks if not self.blacklisted(r) and math.hypot(r["base"][0] - feet[0], r["base"][1] - feet[1]) <= NEARBY_DIST * fr.sy]
        if not rocks:
            return None
        rocks.sort(key=rock_rank)
        ui("🔒 เห็นหินใกล้ตัว → ล็อกก้อนนี้ก่อน")
        return rocks[0]

    def probe_pan(self, toward):
        """ตีไม่โดน: หันกล้องยาวๆ ไปทางข้าง (toward=+1 ฉากเลื่อนขวา/-1 ซ้าย) วัดหินทุกก้อนระหว่างหัน
        แล้วหมุนกลับเส้นตรงเดิม -> หินที่ใกล้ตัวที่สุด (ตำแหน่งหลังกลับมาแล้ว) หรือ None"""
        seen, total = [], 0.0
        ui("🎥 ตีไม่โดน → หันกล้องยาวๆ วัดหิน")
        for _ in range(int(PROBE_SPAN // PROBE_STEP) + 1):
            sh = self.cam.turn_by(toward * PROBE_STEP, ms=SMOOTH_DRAG_MS) or 0.0
            total += sh
            fr = self.frame()
            feet = fr.A("char_feet")
            rr, _ = self.rocks_in(fr)
            for r in rr:
                if not self.blacklisted(r):
                    seen.append((float(r.get("gdist", math.hypot(r["base"][0] - feet[0], r["base"][1] - feet[1]))), r["base"][0] - total, r["base"][1]))
            if abs(sh) < 3:
                break
        for _ in range(8):                                       # หมุนกลับเส้นตรงเดิม
            if abs(total) < 25:
                break
            sh = self.cam.turn_by(max(-PROBE_STEP * 1.5, min(PROBE_STEP * 1.5, -total)), ms=SMOOTH_DRAG_MS) or 0.0
            total += sh
        log(f"[วัด] หันไป {len(seen)} จุดหิน กลับมาคลาด {total:+.0f}px")
        if not seen:
            return None
        seen.sort(key=lambda t: t[0])
        dist, ex, ey = seen[0]
        fr = self.frame()
        rr, _ = self.rocks_in(fr)
        cand = sorted((r for r in rr if not self.blacklisted(r) and math.hypot(r["base"][0] - ex, r["base"][1] - ey) < 2.0 * LOCK_RADIUS * fr.sx),
                      key=lambda r: math.hypot(r["base"][0] - ex, r["base"][1] - ey))
        return cand[0] if cand else None

    def _restore_tilt(self):
        t = getattr(self, "_tilt_pending", 0)
        self._tilt_pending = 0
        if t:
            try:
                self.cam.tilt_restore(t)
                ui("🎥 คืนกล้องกลับแล้ว")
            except Exception as e:
                log(f"[กล้อง] คืนกล้องพลาด {e}")

    def find_target(self):
        """หมุนรอบตัว 360° (แบ่งเป็นช่วง) หาหิน เจอแล้วคืนก้อนที่ใกล้สุด ไม่เจอเดินสุ่มสั้นๆ แล้วหมุนหาใหม่"""
        for rnd in range(ROCKS_PER_VISIT):
            self._no_ore_check()
            if self.cam.ok:                                      # fix84: ตีเสร็จแล้ว (เริ่มรอบหาใหม่) คืนกล้องที่ค้างไว้ แล้วเช็กมุมก้ม/เงยก่อนหมุนหาแร่
                _k0 = getattr(self, "_tilt_keep", 0)
                if _k0:
                    self._tilt_keep = 0
                    self._pitch_t = 0.0                          # fast1: เคยเงย/ก้มไว้ -> ตั้งมุมใหม่ให้แน่นอน
                    try:
                        self.cam.tilt_restore(_k0)
                    except Exception as e:
                        log(f"[กล้อง] คืนกล้องค้างพลาด {e}")
                try:
                    # pitch2: ยิ่งหาไม่เจอติดกัน ยิ่งเงยขึ้นอีก (นับใหม่เมื่อตีแร่สำเร็จ)
                    if getattr(self, "_pk", None) != self._last_prog_t:
                        self._pk, self._pn = self._last_prog_t, 0
                    fresh = self._pn == 0 and time.time() - getattr(self, "_pitch_t", 0.0) < PITCH_KEEP_SEC
                    if not fresh:
                        self.cam.reset_pitch(min(PITCH_UP_EXTRA, PITCH_UP_STEP * self._pn))
                        self._pitch_t = time.time() if self._pn == 0 else 0.0     # เงยเพิ่มพิเศษ: รอบหน้าตั้งกลับมุมมาตรฐาน
                    self._pn += 1
                    if fresh or self._pn > 1:
                        raise_only = True                      # หาไม่เจอมาแล้ว: ตั้งใจเงยขึ้น อย่าก้มกลับ
                    else:
                        raise_only = False
                    if not raise_only:
                        self.cam.level_pitch()                 # pitch3: ขอบฟ้าอยู่ริมบน (แบบที่ผู้ใช้ส่งมา) เห็นระยะแร่ชัด ไม่จับต้นไม้/ฟ้าผิด
                except Exception as e:
                    log(f"[กล้อง] ปรับมุมพลาด {e}")
            ui("🔎 หมุนมองหาหิน 360°" if self.cam.ok else "🔎 มองหาหิน")
            rock = self.scan360()
            if k_report(self, rnd, rock):
                return rock
            if self.cam.ok:                                      # ไม่เจอ: ก้มกล้องแล้วหมุนหา -> ยังไม่เจอ เงยกล้องแล้วหมุนหา -> เจอแล้วคืนกล้อง เดินเข้าไปก่อน
                _keep = getattr(self, "_tilt_keep", 0)
                if _keep:                                             # คืนกล้องที่ค้างจากรอบก่อน ก่อนก้มใหม่ (กันก้มสะสม)
                    self._tilt_keep = 0
                    try:
                        self.cam.tilt_restore(_keep)
                    except Exception as e:
                        log(f"[กล้อง] คืนกล้องค้างพลาด {e}")
                for mode, tpx in SCAN_TILTS:
                    try:
                        tilt = self.cam.tilt_down(tpx) if mode == "down" else self.cam.tilt_up(tpx)
                    except Exception as e:
                        log(f"[กล้อง] {mode} พลาด {e}")
                        tilt = 0
                    if not tilt:
                        continue
                    ui("🎥 ไม่เจอแร่ → ก้มกล้องหมุนหา" if mode == "down" else "🎥 ยังไม่เจอ → เงยกล้องมองไกลหมุนหา")
                    far = None
                    try:
                        far = self.scan360()
                    finally:
                        if not far:
                            self.cam.tilt_restore(tilt)                   # ไม่เจอ: คืนกล้องทันที
                    if far:
                        ui("🔭 เห็นแร่ → เดินไปตีเลย (ไม่คืนกล้อง)")
                        self._tilt_keep = tilt                            # ผู้ใช้สั่ง: เจอแล้วไม่ต้องคืนกล้อง (จะคืนก่อนก้มรอบหน้า กันก้มสะสม)
                        return far
            self.rock_limit = MAX_ROCK_GREF_FAR
            ui(f"🔎 ไม่เจอ เดินสุ่ม ({rnd + 1}/{ROCKS_PER_VISIT})")
            self.explore()
            if self.search_pt:                        # กันเดินไกลจากจุดมองหาเกินไป / กันเข้าเขตเมือง
                c = read_coords_once(self.dev.grab())
                if c and (math.hypot(c[0] - self.search_pt[0], c[1] - self.search_pt[1]) > LEASH or c[0] < TOWN_X_MIN):
                    ui(f"📍 ไกล/เข้าเขตเมือง ({c[0]},{c[1]}) เดินกลับจุดมองหา")
                    try:
                        self.nav.goto(self.search_pt, GOTO_TOL, "จุดมองหา", max_steps=8)   # go_search() ถูกปิดด้วย GO_SEARCH=False จึงเรียกเดินตรงๆ
                    except Stop:
                        raise
                    except Exception as e:
                        log(f"[จุดมองหา] เดินกลับผิดพลาด {e!r}")
        return None

    def near_pixels(self, fr):
        """พื้นที่สีหินรอบตัวละคร (px อ้างอิง) ใช้ดูว่าหินใหญ่จนชิด/บังตัวละครแล้วไหม"""
        eff = self._eff_names()
        m = rock_mask(fr.img, eff, self.profiles)
        cx1, cy1, cx2, cy2 = fr.box(CHAR_EXCLUDE)             # ผม/ผิว/กระโปรงตัวละครไม่ใช่หิน
        m[max(0, cy1):cy2, max(0, cx1):cx2] = 0
        x1, y1, x2, y2 = fr.box(NEAR_BOX)
        sub = cv2.morphologyEx(m[y1:y2, x1:x2], cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        if not ORE_GATE:
            return float((sub > 0).sum()) / (fr.sx * fr.sy)
        # fix79: นับเฉพาะก้อนที่สีแกนเหมือนแร่จริง (เดิมนับพิกเซลสีหินแบบหลวมทุกอย่าง -> หญ้า/ใบไม้/ลำต้นในกรอบก็ครบ 9000 แล้วขึ้น "ชิดหินแล้ว" ทั้งที่ยังไม่ถึง)
        hsv = cv2.cvtColor(fr.img[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
        n, lab, st, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
        tot = 0
        for i in range(1, n):
            a = int(st[i, cv2.CC_STAT_AREA])
            if a < 60:
                continue
            if ore_color_ok(eff, ore_stats(hsv[lab == i])):
                tot += a
        return float(tot) / (fr.sx * fr.sy)

    def probe_hit(self):
        """กดตี 1 ครั้งแล้วรอแถบเป้า -> True ถ้าตีโดนแร่ (หรือชื่อยังไม่ชัด) / False ถ้าไม่ขึ้นแถบหรือไม่ใช่แร่"""
        fr = self.frame(fast=True)
        self.dev.hold(*fr.A("sword"), 1000)
        nap(0.4)
        t0 = time.time()
        while True:
            fr = self.frame(fast=True)
            bar = read_target_bar(fr)
            if bar["engaged"] or time.time() - t0 > min(HIT_BAR_WAIT, 1.6):
                break
            nap(0.3)
        if not bar["engaged"]:
            return False
        v = name_verdict(read_target_name(fr, bar), self.period)
        log(f"[ข้างตัว] ตีโดน -> {v}")
        return v != "bad"

    def _arrived(self, fr):
        feet = fr.A("char_feet")
        return {"base": feet, "bbox": (feet[0] - 40, feet[1] - 80, 80, 80), "area": 0, "dist": 0.0, "near": True}

    def sweep_near(self):
        """เดินไม่ขยับ: หมุนกล้องไปทางขวาทีละนิด ดูว่ามีหินชิดตัวละครไหม (บางทีหินอยู่ข้างตัว/ถูกบัง) แล้วหมุนกลับจุดเดิม
        คืน frame ที่ชิดหิน หรือ None ถ้าไม่ชิดหินเลย (คือติดสิ่งกีดขวางจริง)"""
        if not self.cam.ok:
            return None
        ui("👀 เดินไม่ขยับ → ส่ายกล้องขวาดูว่าชิดหินไหม")
        total, hit = 0.0, None
        for i in range(SWEEP_STEPS):
            sh = self.cam.turn_by(-SWEEP_STEP_PX)
            total += sh or 0.0
            fr = self.frame()
            feet = fr.A("char_feet")
            rr, _ = self.rocks_in(fr)
            close = [r for r in rr if math.hypot(r["base"][0] - feet[0], r["base"][1] - feet[1]) <= NEAR_TRUST_DIST * fr.sy]
            np_ = self.near_pixels(fr)
            log(f"[ส่าย] ก้าว {i + 1}: หินใกล้ {len(close)} พิกเซลหิน {np_:.0f}")
            if close and np_ >= NEAR_PIX:
                hit = fr
                break
        if abs(total) > 8:
            self.cam.turn_by(-total)                            # หมุนกลับที่เดิม
            nap(0.2)
        if hit is not None:
            ui("📍 ชิดหินแล้ว (เจอตอนส่ายกล้อง)")
            return self.frame()
        ui("🧱 ไม่ชิดหิน = มีของขวางจริง")
        return None

    def _turn_back(self, total):
        """หมุนกล้องกลับที่เดิม (ฉากต้องขยับ -total)"""
        rem = -total
        for _ in range(4):
            if abs(rem) < 20:
                break
            got = self.cam.turn_by(max(-CAM_MAX_SHIFT, min(CAM_MAX_SHIFT, rem))) or 0.0
            if abs(got) < 1:
                break
            rem -= got

    def peek_sides(self, fr, rocks, tgt, dist):
        """เดินไปหาเป้าแล้ว ส่องหินซ้าย/ขวา: หันกล้องให้หินข้างๆ มาอยู่ตรงหน้า (ตอนมองตรงจะเห็นระยะจริง) ถ้าใกล้กว่าเป้า = เปลี่ยนเป้า
        ไม่ใกล้กว่า = หมุนกลับที่เดิม -> คืนหินก้อนใหม่ (กล้องหันตรงอยู่แล้ว) หรือ None"""
        feet = fr.A("char_feet")
        band = CAM_CENTER_BAND * fr.sx
        tb = tgt["base"]
        cands = []
        for sgn in (-1, 1):
            c = [r for r in rocks if r is not tgt and not self.blacklisted(r)
                 and sgn * (r["bbox"][0] + r["bbox"][2] / 2.0 - feet[0]) > band * ALIGN_OUT
                 and math.hypot(r["base"][0] - tb[0], r["base"][1] - tb[1]) > 60 * fr.sx
                 and r["dist"] < 2.5 * max(dist, 150 * fr.sy)]
            if c:
                cands.append(min(c, key=lambda r: abs(r["bbox"][0] + r["bbox"][2] / 2.0 - feet[0])))
        for cand in cands:
            side = "ซ้าย" if cand["bbox"][0] + cand["bbox"][2] / 2.0 < feet[0] else "ขวา"
            ui(f"👀 ส่องหินด้าน{side}ว่าใกล้กว่าไหม")
            total, last, found = 0.0, cand["base"], cand
            off = cand["bbox"][0] + cand["bbox"][2] / 2.0 - feet[0]
            for _ in range(4):
                sh = self.cam.turn_by(max(-CAM_MAX_SHIFT, min(CAM_MAX_SHIFT, -off * ALIGN_GAIN))) or 0.0
                total += sh
                last = (last[0] + sh, last[1])
                f2 = self.frame()
                rr, _ = self.rocks_in(f2)
                near = sorted((r for r in rr if not self.blacklisted(r) and math.hypot(r["base"][0] - last[0], r["base"][1] - last[1]) < 1.3 * LOCK_RADIUS * f2.sx),
                              key=lambda r: math.hypot(r["base"][0] - last[0], r["base"][1] - last[1]))
                if not near:
                    found = None
                    break
                found, last = near[0], near[0]["base"]
                off = found["bbox"][0] + found["bbox"][2] / 2.0 - f2.A("char_feet")[0]
                if abs(off) <= band * ALIGN_IN:
                    break
            if found is not None:
                fd = math.hypot(found["base"][0] - f2.A("char_feet")[0], found["base"][1] - f2.A("char_feet")[1])
                save_live(draw_track(f2, rr, found, off, abs(off) <= band, fd))
                if fd < PEEK_NEARER * dist and abs(off) <= band * ALIGN_OUT:
                    ui(f"🔄 หินด้าน{side}ใกล้กว่า ({fd:.0f} < {dist:.0f}) เปลี่ยนเป้า")
                    return found
                ui(f"↩ หินด้าน{side}ไม่ใกล้กว่า ({fd:.0f} vs {dist:.0f}) หมุนกลับ")
            self._turn_back(total)
            fr = self.frame()
            rocks, _ = self.rocks_in(fr)
        return None

    def unstick(self, n, off):
        """ติดต้นไม้/หิน/พุ่มไม้: เบี่ยงข้างสลับซ้ายขวา เดินอ้อม ถ้ายังติดถอยหลังก่อน ติดเกิน UNSTICK_MAX = ยอมแพ้ก้อนนี้"""
        if n >= UNSTICK_MAX:
            ui("🧱 ติดไม่หลุด ข้ามก้อนนี้")
            return False
        sgn = (1 if off >= 0 else -1) * (1 if n % 2 == 1 else -1)
        ui(f"🧱 ติดสิ่งกีดขวาง เบี่ยง{'ขวา' if sgn > 0 else 'ซ้าย'} {n}/{UNSTICK_MAX}")
        if n >= 3:
            self.dev.joystick(0, 1, 500)                       # ถอยออกมาก่อน
            nap(0.15)
        self.dev.joystick(sgn, 0, 600 + 250 * n)
        nap(0.15)
        self.dev.joystick(0, -1, 700)                          # เดินหน้าผ่านสิ่งกีดขวาง
        nap(0.15)
        return True

    def turn_to_lane(self, fr, tgt):
        """หมุนกล้องให้หินที่ล็อกเข้ามาอยู่ในเส้น (กลางจอ ±LANE_IN) หมุนเต็มระยะที่เยื้อง ไม่หมุนสั้น
        -> (frame, หินก้อนที่ล็อก หรือ None ถ้าเสียเป้า, อยู่ในเส้นแล้วไหม)"""
        prev, flips = None, 0
        boost, stuck = 1.0, 0                                       # fix84: เร่งแรงหมุนเมื่อสั่งแล้วหินไม่คืบเข้าเส้น
        eff = getattr(self, "lane_eff", 1.0)                        # หินใกล้ขยับในภาพมากกว่าฉากไกล (parallax): เรียนรู้ว่าหินขยับกี่เท่าของที่สั่ง
        for i in range(ALIGN_MAX_TURNS):
            feet = fr.A("char_feet")
            off = tgt["bbox"][0] + tgt["bbox"][2] / 2.0 - feet[0]
            if abs(off) <= LANE_IN * fr.sx:
                return fr, tgt, True
            if prev is not None and prev * off < 0:               # หมุนเลยเส้นไปอีกฝั่ง: ลดแรงลงเรื่อยๆ ทุกครั้งที่ข้ามเส้น กันแกว่งซ้ายขวา
                flips += 1
                boost, stuck = 1.0, 0
            elif prev is not None:
                if abs(off) > abs(prev) - ALIGN_STALL_PX * fr.sx:    # fix84: สั่งหมุนแล้วหินแทบไม่ขยับเข้าหาเส้น
                    stuck += 1
                    if stuck >= 2:
                        boost = min(ALIGN_BOOST_MAX, boost * 2.0)
                        log(f"[หมุน] ไม่คืบ {stuck} ครั้งติด -> เร่งแรงหมุน x{boost:.1f}")
                else:
                    stuck = 0
            gain = ALIGN_GAIN * (0.6 ** flips)
            if i >= 4 and abs(off) <= LANE_HALF * fr.sx:          # หมุนมาหลายรอบแล้ว ใกล้เส้นพอ ไม่ต้องแก้ละเอียดต่อ (ปล่อยให้เดินแก้ระหว่างทาง)
                return fr, tgt, True
            prev = off
            log(f"[หมุน] หินอยู่ห่าง {abs(off) / (STRIP_W * fr.sx):.1f} ช่อง ({'ซ้าย' if off < 0 else 'ขวา'})")
            cmd = -off * gain * boost / eff
            if abs(cmd) < ALIGN_MIN_CMD:                            # fix84: สั่งสั้นเกินไป กล้องไม่ขยับ (ต่ำกว่าระยะเริ่มลากของจอ) -> สั่งอย่างน้อยค่านี้
                cmd = math.copysign(ALIGN_MIN_CMD, cmd if cmd else -off)
            cmd = max(-ALIGN_STEP_CAP, min(ALIGN_STEP_CAP, cmd))
            try:
                sh = self.cam.turn_by(cmd, ms=SMOOTH_DRAG_MS) or 0.0
            except Exception as e:                                 # วัดฉากพลาด (จับภาพ/คำนวณไม่ได้) อย่าให้บอทล้ม
                log(f"[หมุน] วัดฉากพลาด {type(e).__name__}: {e} -> สมมติขยับตามสั่ง")
                sh = 0.0
            fake_sh = abs(sh) < 4
            if fake_sh:                                          # วัดฉากขยับไม่ได้ (พื้นเรียบ) สมมติว่าขยับตามสั่ง
                sh = cmd * 0.8
            exp = (tgt["base"][0] + sh, tgt["base"][1])
            fr = self.frame()
            rr, _ = self.rocks_in(fr)
            cand = sorted((r for r in rr if not self.blacklisted(r) and math.hypot(r["base"][0] - exp[0], r["base"][1] - exp[1]) < 2.0 * LOCK_RADIUS * fr.sx),
                          key=lambda r: math.hypot(r["base"][0] - exp[0], r["base"][1] - exp[1]))
            if not cand:
                return fr, None, False
            tgt = cand[0]
            off2 = tgt["bbox"][0] + tgt["bbox"][2] / 2.0 - fr.A("char_feet")[0]
            log(f"[หมุน] ครั้ง {i + 1}: สั่ง {cmd:+.0f} ฉากขยับ {sh:+.0f} เยื้องเหลือ {off2:+.0f}")
            if abs(cmd) >= 25 and not fake_sh:                         # fix84: เรียนรู้เฉพาะตอนวัดฉากขยับได้จริง (ไม่ใช่ค่าสมมติ)
                e_obs = (off2 - off) / cmd                             # หินขยับกี่ px ต่อที่สั่ง 1 px (ถ้ากลับทิศ/เลย = ค่าใหญ่)
                if e_obs > 0.3:
                    eff = max(0.6, min(4.0, 0.5 * eff + 0.5 * e_obs))
                    self.lane_eff = eff
            save_live(draw_track(fr, rr, tgt, off2, abs(off2) <= LANE_IN * fr.sx, math.hypot(*(np.array(tgt["base"]) - np.array(fr.A("char_feet"))))))
        feet = fr.A("char_feet")
        off = tgt["bbox"][0] + tgt["bbox"][2] / 2.0 - feet[0]
        return fr, tgt, abs(off) <= LANE_HALF * fr.sx

    def rock_color(self, fr, rock):
        """สีจริงของหิน (H, S มัธยฐานเฉพาะพิกเซลที่เป็นหิน) ใช้แยกแร่ (น้ำเงินอิ่มตัว) ออกจากหินก้อนใหญ่สีเทาที่ไม่ใช่แร่"""
        try:
            x, y, w, h = [int(v) for v in rock["bbox"]]
            x, y = max(0, x), max(0, y)
            mk = rock_mask(fr.img, self._eff_names(), self.profiles)[y:y + h, x:x + w] > 0
            if mk.sum() < 60:
                return None
            hsv = cv2.cvtColor(fr.img[y:y + h, x:x + w], cv2.COLOR_BGR2HSV)[mk]
            return float(np.median(hsv[:, 0])), float(np.median(hsv[:, 1]))
        except Exception:
            return None

    def same_ore_color(self, fr, rock):
        """สีใกล้เคียงแร่ที่เพิ่งตีโดนจริง (ภายใน 10 นาที) ไหม ถ้ายังไม่เคยตีโดน = ไม่รู้ -> False"""
        oc = getattr(self, "ore_col", None)
        if not oc or time.time() - oc[2] > 600 or oc[1] < 60:      # สีเทาจัด (ตอนกลางวัน) แยกแร่จากหินเทาด้วยสีไม่ได้ -> ไม่สลับเป้า
            return False
        c = self.rock_color(fr, rock)
        return bool(c) and abs(c[0] - oc[0]) <= 5 and abs(c[1] - oc[1]) <= 35

    def _long_walk(self, fr, base, feet, slow):
        """long2: แร่อยู่ไกล -> ลากเดินยาวครั้งเดียวไปตามทิศบนพื้นจริง -> จุดที่คาดว่าจะเห็นก้อนเดิม | None = ใกล้แล้ว/ลากไม่ได้ ให้เดินแบบเดิม"""
        if not LONG_WALK or slow:
            return None
        k = fr.sy
        gx, gz = to_ground((base[0] - feet[0]) / k, (base[1] - feet[1]) / k)
        g = math.hypot(gx, gz)
        if g <= LONG_STOP or gz <= 0:
            return None
        ms = min(LONG_MAX, LONG_FRAC * (g - LONG_STOP))
        if POS_TRUST[0]:
            left = (POS_TRUST[0][0] - LONG_TOWN[0]) / LONG_TOWN[1] - (MOVE_ACC[0] - POS_TRUST[2])
            ms = min(ms, 1000.0 * left)
        if ms < 1400:
            return None
        ui(f"🏃 แร่ไกล → ลากเดินยาว {ms / 1000:.1f} วิ")
        log(f"[เดิน] ลากยาว ภาพ {base[0] - feet[0]:+.0f},{base[1] - feet[1]:+.0f} พื้น {gx:+.0f},{gz:+.0f} นาน {ms:.0f}ms")
        self.dev.joystick(gx, -gz, int(ms))
        nap(0.05)
        ex, ey = from_ground(gx * (1 - ms / g), gz * (1 - ms / g))
        return feet[0] + ex * k, feet[1] + ey * k

    def approach(self, rock):
        """เดินเข้าหาหิน: หินซ้าย/ขวา -> หมุนกล้อง, อยู่กลาง -> เดินตรง, ติดของขวาง -> เบี่ยง, ชิดแล้ว (หินใหญ่บังตัว/หายตอนชิด) -> ตี"""
        d, lost, last = self.dev, 0, rock["base"]
        blocked = no_prog = stalls = walks = peeks = 0
        last_dist = last_seg = None
        last_inlane, last_t = False, None
        diag_still, still_ref = 0, None
        t_app, turn_used = time.time(), 0.0                       # turn2: เวลาที่ใช้กับแร่ก้อนนี้ / เวลาหมุนกล้องเข้าเส้น
        prev_seen = None                                          # ระยะของก้อนที่ล็อกในก้าวที่แล้ว (ไม่รีเซ็ตหลังเดินเฉียง/หมุนกล้อง)
        walked_last, last_y = False, None
        side_tries = diag_n = diag_bad = 0
        switch_n = long_n = 0
        long_ref = None                                           # long2: ระยะก่อนลากยาวครั้งล่าสุด (ลากแล้วไม่ใกล้ขึ้น = เลิกลาก)
        diag_walked, diag_prev = False, None
        near_tried = 0
        town_p0 = None
        for step in range(APPROACH_MAX_STEPS):
            fr = self.frame()
            feet = fr.A("char_feet")
            if step == 0 and AREA_FORBID and getattr(self, "search_pt", None):
                town_p0 = read_coords_fast(fr)
            walked_now, walked_last = walked_last, False
            if step >= 1 and self.near_pixels(fr) >= NEAR_PIX and (no_prog >= 2 or stalls >= 1 or (last_dist is not None and last_dist <= NEAR_TRUST_DIST * fr.sy)):
                ui("📍 ชิดหินแล้ว (หินบังตัว/เดินไม่ไป) → กดตี")      # ตัวละครชิดหินก้อนหน้า (อาจไม่ใช่ก้อนที่ล็อก) ก็ตีก้อนนั้นเลย
                return self._arrived(fr)
            rocks, _ = self.rocks_in(fr)
            rocks = [r for r in rocks if not self.blacklisted(r)]
            rad = LOCK_RADIUS * fr.sx * (1.7 if (walked_now or diag_walked) else 1.0)      # เพิ่งเดิน: หินขยับในภาพมาก ขยายรัศมีหา กันเสียเป้า
            moved_prev = walked_now or diag_walked                # ก้าวที่แล้วเดินเข้าหาหิน (ตรงหรือเฉียง)
            diag_walked = False
            same = sorted((r for r in rocks if math.hypot(r["base"][0] - last[0], r["base"][1] - last[1]) < rad),
                          key=lambda r: math.hypot(r["base"][0] - last[0], r["base"][1] - last[1]))
            if walked_now and last_y is not None:                # เพิ่งเดินหน้า: หินก้อนเดิมต้องเลื่อนลงมาหาตัว (y ไม่น้อยลง) ถ้าหายไปอยู่ไกลกว่าเดิม = เห็นก้อนอื่น ไม่ใช่ก้อนเดิม
                same = [r for r in same if r["base"][1] >= last_y - 20 * fr.sy]
            tgt = same[0] if same else None                      # ล็อกก้อนเดิมเท่านั้น ไม่สลับไปก้อนอื่น
            if tgt is None:
                lost += 1
                save_live(draw_track(fr, rocks, None, 0, False, 0, lost=True))
                ui(f"🔴 เสียเป้า ({lost}/3)")
                if diag_prev is not None and diag_prev <= DIAG_NEAR_TRY * fr.sy:
                    # near1: เดินเฉียงจากระยะใกล้แล้วแร่หาย = ตัวละครชิดแร่จนบัง (เดิมหมุนหาใหม่วนทั้งที่ยืนติดแร่) -> ลองตี 1 ครั้ง ดูชื่อเป้า
                    log(f"[เดิน] แร่หายหลังเดินเฉียงจากระยะ {diag_prev:.0f} -> น่าจะชิดแล้ว ลองตี")
                    diag_prev = None
                    if self.probe_hit():
                        ui("📍 ชิดแร่แล้ว (ตัวบังแร่) → ตี")
                        return self._arrived(self.frame(fast=True))
                if last_seg is not None and ATTACK_TRY_DIST > 0 and last_seg <= 1.8 * ATTACK_TRY_DIST * fr.sy and last_inlane:
                    ui("📍 หินหายตอนชิดตัว (ตัวละครบังหิน) → ลองกดตี")
                    return self._arrived(fr)
                if last_inlane and last_t is not None and last_t <= LOST_BLIND_T and float(fr.img.mean()) > 15:   # จอดำ = ภาพผิดปกติ ไม่ใช่ตัวละครบัง (fix79: ก่อนหายต้องอยู่ใกล้พอ เดิม 1.3 = ไกลเกินจนเดินสุ่มสี่สุ่มห้าตามของหลอก)
                    # หินอยู่หน้าตัวละครแต่ถูกตัวละครบัง/หายตอนใกล้: ยังไม่ถึงระดับชิดเท้า -> เดินตรงเข้าตามระยะที่วัดไว้ก่อนหายแล้วค่อยกดตี
                    span_l = max(1.0, feet[1] - fr.A("char_head")[1])
                    if last_t > ARRIVE_T:
                        ms_l = int(min(LOST_BLIND_MS, max(250, (last_t - REACH_LEVELS[0]) * span_l * WALK_MS_PER_PX * 0.5)))   # เดินสั้นลง (เดิมเลยหินไปไกล) ขาดนิดดีกว่าเลย ตีไม่โดนจะขยับเข้าเอง
                        ui(f"📍 หินถูกตัวละครบัง ยังไม่ชิดเท้า → เดินตรงเข้าอีก {ms_l}ms แล้วกดตี")
                        log(f"[เดิน] หายตอน t={last_t:.2f} เดินตรง {ms_l}ms")
                        d.joystick(0, -1, ms_l)
                    else:
                        ui("📍 หินหายตอนชิดเท้า → ลองกดตี")
                    return self._arrived(fr)
                if last_dist is not None and last_dist <= LOST_NEAR_DIST * fr.sy and self.near_pixels(fr) >= LOST_NEAR_PIX:
                    ui("📍 ชิดหินแล้ว (หินบังกล้อง)")
                    return self._arrived(fr)
                if lost >= 2:
                    ui("⚠️ มองไม่เห็นหิน → หมุนมองหา 360°")
                    return None                                  # mine_one -> find_target -> scan360 แล้วหันตรงตามขั้นตอนใหม่
                continue
            dx, dy = tgt["base"][0] - feet[0], tgt["base"][1] - feet[1]
            dist = math.hypot(dx, dy)
            if moved_prev and prev_seen is not None and prev_seen <= RELOCK_NEAR * fr.sy and dist > prev_seen + RELOCK_JUMP * fr.sy \
                    and (prev_seen <= 190 * fr.sy or self.near_pixels(fr) >= NEAR_PIX / 3):
                # เดินเข้าใกล้จนก้อนเดิมหายจากภาพ (เข้าเขตตัวละคร/UI) แล้วระบบเห็นก้อนอื่นที่ไกลกว่ามาก: ไม่เดินหนีไปก้อนอื่น ตีก้อนที่ชิดตัวเลย
                log(f"[เดิน] ระยะกระโดด {prev_seen:.0f}->{dist:.0f} หลังเดินเข้าหา = ก้อนเดิมหายตอนใกล้")
                ui("📍 ก้อนเดิมหายตอนชิดตัว → ถือว่าถึงแล้ว ลองกดตี")
                save_event("arrived", fr)
                return self._arrived(fr)
            if diag_prev is not None and dist > diag_prev + DIAG_JUMP * fr.sy:
                # jump1: เดินเฉียงเข้าหาแล้วระยะกลับไกลขึ้นมาก = ก้อนเดิมหาย ระบบไปเล็งก้อนอื่นที่ไกล (27 ธ.ค. 06:38, 06:55 เดินยาวตามจนเข้าเขตเมือง เสีย 3 นาที)
                log(f"[เดิน] ระยะกระโดด {diag_prev:.0f}->{dist:.0f} หลังเดินเฉียง = คนละก้อน เลิกตาม")
                ui("🔁 ก้อนที่เล็งหายไป ไม่ตามก้อนไกล → หาใหม่รอบตัว")
                return None
            # hud1: เดินเฉียงหลายก้าวแล้วยังไกล ก็นับ (27 ธ.ค. 15:03 เดินเฉียง 10 ก้าวตามแร่ฝั่งเมือง ระยะลดแค่ 323->295)
            if town_p0 and (long_n >= 1 or step >= 3) and dist > TOWN_FAR * fr.sy and getattr(self, "_area_armed", False):
                p_ = read_coords_fast(fr)
                # town2: มองไปแค่ระยะที่แร่อยู่จริง (27 ธ.ค. 20:17 แร่ห่าง ~8 หน่วย ที่ x 6366 ยังตีได้ แต่เลิกตามเพราะเผื่อ 25 หน่วย เสีย 35 วิ)
                ahead = min(TOWN_AHEAD, 4 + math.hypot(*to_ground(dx / fr.sy, dy / fr.sy)) / 1000.0 * LONG_TOWN[1])
                if heads_to_forbid(town_p0, p_, ahead):               # town1: เดินตามแร่ฝั่งเมืองจนถูกเรียกกลับ เสียครั้งละ 2-3 นาที -> เลิกตั้งแต่ต้นทาง กลับกลางทุ่ง
                    log(f"[เดิน] แร่ไกล {dist:.0f} ทางเมือง {town_p0} -> {p_} เลิกตาม")
                    raise AreaOut("แร่ที่เห็นอยู่ฝั่งเมือง")
            if switch_n < 3 and dist > 150 * fr.sy:                # เดินไปหาก้อนไกล แต่มีก้อนอื่นใกล้ตัวกว่าชัดเจน (เดินผ่านข้างๆ) -> เปลี่ยนมาตีก้อนนั้น
                cl = [r for r in rocks if r is not tgt and math.hypot(r["base"][0] - tgt["base"][0], r["base"][1] - tgt["base"][1]) > 60 * fr.sx
                      and math.hypot(r["base"][0] - feet[0], r["base"][1] - feet[1]) < min(0.6 * dist, 230 * fr.sy)
                      and self.same_ore_color(fr, r)]
                if cl:
                    nr = min(cl, key=lambda r: math.hypot(r["base"][0] - feet[0], r["base"][1] - feet[1]))
                    nd = math.hypot(nr["base"][0] - feet[0], nr["base"][1] - feet[1])
                    switch_n += 1
                    ui(f"🔀 เจอหินใกล้กว่า (ห่าง {nd:.0f} แทน {dist:.0f}) → เปลี่ยนเป้า")
                    tgt, dist = nr, nd
                    dx, dy = tgt["base"][0] - feet[0], tgt["base"][1] - feet[1]
                    prev_seen = last_dist = last_seg = None
                    no_prog = stalls = diag_n = diag_bad = 0
                    diag_prev = None
            prev_seen = dist
            lost, last = 0, tgt["base"]
            last_y = tgt["base"][1]
            if step % 2 == 0:
                c_ = self.rock_color(fr, tgt)
                if c_:
                    self._cur_col = c_
            seg = seg_dist(fr, tgt["base"])
            last_seg = seg
            span = max(1.0, feet[1] - fr.A("char_head")[1])
            tt = (feet[1] - tgt["base"][1]) / span              # ฐานหินตามแนวตัวละคร 0=เท้า 1=หัว >1=เลยหัว
            last_t = tt
            ms = int(min(STEP_MS_MAX, max(STEP_MS_MIN, dist * (3.0 if dist > 200 * fr.sy else 1.6))))
            if tt >= 1.6:                                        # ไกล: เดินก้าวยาว ~60% ของระยะที่เหลือ แล้วคำนวณใหม่ทุกก้าว
                ms = int(min(STEP_MS_MAX, max(ms, (tt - 0.6) * span * WALK_MS_PER_PX * 0.45)))
            if dist > 275 * fr.sy:                               # fast1: ไกลมาก ก้าวยาวขึ้น (หยุดดูภาพน้อยลง)
                ms = max(ms, far_step_ms(dist / fr.sy))
            if tt < 1.6:                                         # ใกล้แล้ว เดินสั้นๆ ให้ชิดเท้าพอดี ไม่เลยหิน
                ms = int(min(ms, max(250, (tt - REACH_LEVELS[0]) * span * WALK_MS_PER_PX)))
            cx = tgt["bbox"][0] + tgt["bbox"][2] / 2.0
            off = cx - feet[0]                                   # + = หินอยู่ขวาของกลางจอ
            band = CAM_CENTER_BAND * fr.sx
            side = "ซ้าย" if off < -LANE_HALF * fr.sx else ("ขวา" if off > LANE_HALF * fr.sx else "กลาง")
            inlane = (not self.cam.ok) or abs(off) <= LANE_HALF * fr.sx
            last_inlane = inlane
            if self.cam.ok and tt > 0.6 and abs(off) > LANE_IN * 1.3 * fr.sx:   # ยังไกล: เยื้องเกิน ~58px ค่อยหมุนใหม่ (หมุนเข้าเส้นแคบ ±45 แล้วเดินได้ กันหมุนซ้ายขวาถี่)
                inlane = False
            if inlane and (tt <= ARRIVE_T or (ATTACK_TRY_DIST > 0 and seg <= ATTACK_TRY_DIST * fr.sy)):        # ชิดตัว + อยู่หน้าตัวละคร (ในเส้น) ถึงกดตีได้
                save_live(draw_track(fr, rocks, tgt, off, True, dist))
                ui("📍 ชิดตัวแล้ว อยู่ในเส้น → ลองกดตี")
                return tgt
            if inlane and self.cam.ok and side_tries < SIDE_TRY_MAX and tt > SIDE_TRY_MIN_T:     # เห็นหินก้อนอื่นชิดข้างตัว: ลองตี 1 ครั้ง ไม่มีชื่อแร่ก็เดินต่อ
                nb = [r for r in rocks if r is not tgt and math.hypot(r["base"][0] - feet[0], r["base"][1] - feet[1]) <= SIDE_TRY_DIST * fr.sy]
                if nb:
                    side_tries += 1
                    ui("🤏 เห็นหินข้างตัว → ลองกดตี 1 ครั้ง")
                    if self.probe_hit():
                        ui("📍 ข้างตัวเป็นแร่ → ตีต่อ")
                        return self._arrived(self.frame(fast=True))
                    ui("↪️ ไม่มีชื่อแร่ → เดินต่อ")
                    continue
            if self.cam.ok and long_n < 4:
                exp = self._long_walk(fr, tgt["base"], feet, long_ref is not None and dist > long_ref - 6 * fr.sy)
                if exp is not None:
                    log(f"[เดิน] ก้าว {step + 1}: ไกล (เยื้อง {off:+.0f}px) ห่าง {dist:.0f}px คาดว่าจะเห็นที่ {exp[0] - feet[0]:+.0f},{exp[1] - feet[1]:+.0f}")
                    long_n, long_ref = long_n + 1, dist
                    last, last_dist, last_y, prev_seen, diag_prev = exp, None, None, None, None
                    diag_walked = True
                    continue
            if self.cam.ok:
                log(f"[เดิน] ก้าว {step + 1}: หินอยู่ด้าน{side} (เยื้อง {off:+.0f}px) ห่าง {dist:.0f}px")
                if diag_prev is not None:                                  # อ่านผลหลังเดินเฉียงทุกก้าว: ระยะเพิ่มขึ้นติดกัน 2 ก้าว = ไปผิดทาง/เลยหิน เลิกเดินเฉียง ไปหมุนกล้องแทน
                    diag_bad = diag_bad + 1 if dist > diag_prev + 8 * fr.sy else 0
                    if still_ref is None or abs(dist - still_ref) >= 6 * fr.sy:      # turn2: แร่ไกลระยะในภาพลดทีละ 2-4px ต่อก้าว ไม่ใช่ติดของ ให้ดูสะสม
                        still_ref, diag_still = dist, 0
                    diag_still = diag_still + 1 if abs(dist - diag_prev) < 5 * fr.sy else 0      # เดินแล้วระยะไม่เปลี่ยน = ติดสิ่งกีดขวาง
                    if diag_still >= 3:
                        ui("🚧 เดินเฉียงแล้วไม่ขยับ (ติดหิน/ต้นไม้) → เปลี่ยนวิธี หมุนกล้อง")
                        diag_n, diag_still = DIAG_MAX, 0
                    log(f"[เดิน] หลังเดินเฉียง ระยะ {diag_prev:.0f}->{dist:.0f} เยื้อง {off:+.0f}")
                    if diag_bad >= 2:
                        diag_n = DIAG_MAX
                    diag_prev = None
                if not inlane and tt < DIAG_T and abs(off) <= DIAG_OFF * fr.sx and diag_n < DIAG_MAX:
                    # เดินเฉียงเข้าหาหินเลย (ไม่ต้องหมุนกล้องให้ตรง) ทุกทิศ เลี่ยงต้นไม้บังทางตรงได้ คำนวณใหม่ทุกก้าว
                    diag_n += 1
                    ddx, ddy = tgt["base"][0] - feet[0], tgt["base"][1] - feet[1]
                    ms_d = int(min(far_step_ms(dist / fr.sy), max(220, math.hypot(ddx, ddy) * WALK_MS_PER_PX * 0.5)))   # ก้าวไม่ยาวเกินจนหินหลุดรัศมีล็อก
                    save_live(draw_track(fr, rocks, tgt, off, False, dist))
                    ui(f"↗️ เดินเฉียงเข้าหาหิน (เยื้อง {off:+.0f}px ห่าง {dist:.0f})")
                    log(f"[เดิน] เฉียง dx={ddx:+.0f} dy={ddy:+.0f} นาน {ms_d}ms")
                    d.joystick(ddx, ddy, ms_d)
                    nap(0.05)
                    last, last_dist = tgt["base"], None
                    diag_prev, diag_walked = dist, True
                    continue
                if not inlane and NEAR_TURN and near_tried < 3 and self.near_pixels(fr) >= NEAR_TURN:
                    near_tried += 1                             # crystal17: ตัวละครยืนชิดแร่ แต่เห็นเป็นหลายชิ้นซ้าย/ขวา หมุนตามไปมา 35 วิ
                    if self.probe_hit():
                        ui("📍 ชิดแร่อยู่แล้ว → ตีเลย ไม่ต้องหมุน")
                        return self._arrived(self.frame(fast=True))
                if not inlane:
                    save_live(draw_track(fr, rocks, tgt, off, False, dist))
                    ui(f"🔴 หินอยู่{side} {abs(off):.0f}px นอกเส้น → หมุนกล้องให้เข้าเส้น")
                    t_turn = time.time()
                    fr, nt, ok = self.turn_to_lane(fr, tgt)
                    turn_used += time.time() - t_turn
                    if ok:
                        diag_n = diag_bad = 0                    # turn2: เข้าเส้นแล้ว กลับไปเดินเฉียงได้อีก (เดิมต้องหมุนกล้องทุกครั้งจนจบก้อน)
                    if turn_used > TURN_BUDGET or time.time() - t_app > APPROACH_BUDGET:
                        ui("⏱ ใช้เวลากับแร่ก้อนนี้นานเกินไป → หาก้อนอื่น")
                        self.black.append(((nt or tgt)["base"], time.time() + BLACKLIST_SEC))
                        return None
                    if nt is None:
                        lost += 1
                        ui(f"🔴 เสียเป้าตอนหมุน ({lost}/3)")
                        if lost >= 3:
                            return None
                        last_dist = None
                        continue
                    last, last_dist = nt["base"], None
                    continue
                walks += 1
                if peeks < PEEK_MAX and walks % PEEK_EVERY == 1 and seg > ATTACK_TRY_DIST * 1.5 * fr.sy:
                    peeks += 1
                    new = self.peek_sides(fr, rocks, tgt, dist)
                    if new is not None:                          # เจอหินข้างๆ ที่ใกล้กว่า = เปลี่ยนเป้า (หันตรงอยู่แล้ว)
                        last, last_dist = new["base"], None
                        continue
                save_live(draw_track(fr, rocks, tgt, off, True, dist))
                ui(f"🟢 อยู่ในเส้นแล้ว → เดินตรง ห่าง {dist:.0f}")
                dx, dy = 0.0, -1.0
            else:
                ui(f"🚶 เดิน ห่าง {dist:.0f}")
                log(f"[เดิน] dx={dx:+.0f} dy={dy:+.0f} นาน {ms}ms (กล้องไม่หมุน ใช้จอยทิศตรง)")
            before = fr.img
            walked_last = abs(dx) < 1e-6 and dy < 0 or not self.cam.ok     # เดินตรงหน้า (หินต้องเลื่อนลงมาหาตัว)
            d.joystick(dx, dy, ms)
            nap(0.05)
            fr2 = d.grab()
            moved = fr2 is not None and frame_diff(before, fr2.img) >= STUCK_FRAME_DIFF
            if last_dist is not None and dist > last_dist - max(2.5, 0.015 * dist) * fr.sy:    # หินไกล: ระยะในภาพลดช้าตามธรรมชาติ
                no_prog += 1
            else:
                no_prog = 0
            last_dist = dist
            stalls = 0 if moved else stalls + 1
            if stalls >= STALL_NEED or no_prog >= 5:
                blocked += 1
                no_prog = stalls = 0
                fr_n = self.sweep_near()
                if fr_n is not None:
                    return self._arrived(fr_n)
                if not self.unstick(blocked, off):
                    return None
                last_dist = None
        return None

    def hit_once(self, rock):
        """ตีแล้วดูแถบชื่อ -> 'ore' (ตีสำเร็จ) | 'unknown' (ตีโดนแต่ชื่อไม่ชัด) | 'bad' (ไม่ใช่แร่) | 'miss'"""
        d = self.dev
        ref = rock
        probed = False
        for t in range(ENGAGE_TRIES):
            fr = self.frame()
            d.hold(*fr.A("sword"), 1000)
            nap(0.4)
            fr = self.frame()
            bar = read_target_bar(fr)
            t_w = time.time()
            while not bar["engaged"] and time.time() - t_w < HIT_BAR_WAIT:   # เกมหน่วง: แถบเลือดขึ้นช้า รออ่านซ้ำก่อนสรุปว่าตีไม่โดน
                nap(0.35)
                fr = self.frame()
                bar = read_target_bar(fr)
            if bar["engaged"] and bar["hp"] <= 0.02:             # ตีโดนแต่เลือดอ่านได้ 0 = ภาพยังไหล/ถูกเลขดาเมจบัง รอแล้วอ่านใหม่
                nap(0.35)
                fr = self.frame()
                bar = read_target_bar(fr)
            if bar["engaged"]:
                name = read_target_name(fr, bar)
                v = name_verdict(name, self.period)
                if v == "ore" and bar["hp"] <= 0.02 and not name_clear(name, self.period):
                    log(f"[ตี] เลือด 0% และชื่อเป็นตัวอักษรมั่ว '{name[:60]}' -> ไม่นับว่าโดน")
                    v = "unknown"                                # name0: 28 ธ.ค. 00:31 ไม่มีแถบเป้าเลย แต่นับว่าโดน แล้วกดเก็บของเปล่า 25 วิ
                elif v == "bad" and bar["hp"] <= 0.02 and name_verdict(name, self.period, strict=False) != "bad":
                    log(f"[ตี] เลือด 0% และอ่านได้แต่ตัวอักษรมั่ว '{name[:60]}' -> ไม่นับว่าไม่ใช่หิน")
                    v = "unknown"                                # name1: 28 ธ.ค. 08:27/08:31 ไม่มีแถบเป้า แร่อยู่ข้างตัว แต่เดินหนีไปหาใหม่ ~40 วิ
                false_bar = v == "unknown" and bar["hp"] <= 0.02      # fix79: แถบ "ติด" แต่ชื่ออ่านไม่ออกและเลือด 0% = อ่านผิด (กรอบ UI/เลขดาเมจ) ไม่ใช่ตีโดน
                if NAME_TILT and self.cam.ok and not false_bar and (v == "unknown" or (v == "bad" and self.period != "night")):
                    v, name = self.reread_name_tilted(name, v)   # ตีโดนแล้ว (แถบเลือดขึ้น) แต่ชื่อไม่ชัด/อ่านว่าไม่ใช่แร่ตอนกลางวัน -> ก้มกล้องอ่านซ้ำก่อนตัดสิน
                if not false_bar:
                    short = (name.split("|")[0].strip() or "?")[:14]
                    ui(f"⚔️ ตี: {short.title()} เลือด {bar['hp'] * 100:.0f}%")
                    log(f"[ตี] ชื่อที่อ่านได้ '{name}' -> {v}")
                    self._last_name = name
                    if v != "ore" and pet_name(name):
                        self._pet_trouble("ดาบล็อกสัตว์เลี้ยง", sure=True)
                        return "miss"
                    return v
                log(f"[ตี] แถบติดแต่ชื่ออ่านไม่ได้และเลือด 0% -> ถือว่ายังไม่โดน ({t + 1}/{ENGAGE_TRIES})")
            log(f"[ตี] ยังไม่โดนเป้า ({t + 1}/{ENGAGE_TRIES}) -> ขยับเข้าใกล้อีกนิด")
            save_event(f"miss{t + 1}", fr)
            rocks, _ = self.rocks_in(fr)
            rocks = [r for r in rocks if not self.blacklisted(r)]
            if t >= 2:                                            # ตีอากาศ: ไม่มีหินชิดตัวเลย (ใกล้สุดไกลเกิน) -> เลิกตี ไปหมุนหาใหม่
                _fe = fr.A("char_feet")
                _dn = min([math.hypot(r["base"][0] - _fe[0], r["base"][1] - _fe[1]) for r in rocks] or [1e9])
                if _dn > 200 * fr.sy and self.near_pixels(fr) < NEAR_PIX / 3:
                    ui("🌬️ ตีอากาศ (ไม่มีหินชิดตัว) → เลิกตี หมุนหาใหม่")
                    return "miss"
            if t == 4 and not probed and self.cam.ok:               # ตีไม่โดนมา 4 ครั้ง (เดิน 2 ครั้ง ดันเข้าอีกหลายรอบก่อน): หันกล้องยาวๆ วัดหิน แล้วกลับเส้นตรง
                probed = True
                side = 1.0
                if ref is not None and not ref.get("near"):
                    side = -1.0 if ref["bbox"][0] + ref["bbox"][2] / 2.0 > fr.A("char_feet")[0] else 1.0
                cand = self.probe_pan(side)
                if cand is not None:
                    fr2 = self.frame()
                    if rocks:
                        d0 = math.hypot(rocks[0]["base"][0] - fr2.A("char_feet")[0], rocks[0]["base"][1] - fr2.A("char_feet")[1])
                    else:
                        d0 = 1e9
                    dc = math.hypot(cand["base"][0] - fr2.A("char_feet")[0], cand["base"][1] - fr2.A("char_feet")[1])
                    if dc < d0 * 0.9:                                 # เจอหินใกล้ตัวกว่าจริง -> ล็อกก้อนนั้น หันตรง แล้วตีใหม่
                        ui("🔒 วัดแล้วมีหินใกล้กว่า → ล็อกแล้วหันตรง")
                        self.turn_to_lane(fr2, cand)
                        ref = cand
                continue
            if rocks and ref is not None and not ref.get("near"):    # ติดตามก้อนที่ล็อกไว้ ไม่หันไปหาก้อนอื่น
                rocks.sort(key=lambda r: math.hypot(r["base"][0] - ref["base"][0], r["base"][1] - ref["base"][1]))
                ref = rocks[0]
            if rocks and self.cam.ok and not (rock or {}).get("near"):
                offr = rocks[0]["bbox"][0] + rocks[0]["bbox"][2] / 2.0 - fr.A("char_feet")[0]
                if abs(offr) > 1.6 * LANE_HALF * fr.sx:                # หินไม่อยู่หน้าตัวละคร: หมุนกล้องให้เข้าเส้นก่อนตีใหม่
                    ui(f"🔴 ตียังไม่โดน หินอยู่ข้าง {abs(offr):.0f}px → หมุนกล้องให้เข้าเส้น")
                    self.turn_to_lane(fr, rocks[0])
                    nap(0.2)
                    continue
            if rocks:
                feet, head = fr.A("char_feet"), fr.A("char_head")
                span = max(1.0, feet[1] - head[1])
                tt = (feet[1] - rocks[0]["base"][1]) / span       # ตำแหน่งฐานหินตามตัวละคร 0=เท้า 1=หัว >1=เลยหัว
                nxt = [lv for lv in REACH_LEVELS if lv < tt - 0.08]
                if nxt:                                           # เดินตรงเข้าไปทีละระดับ หัว -> กลาง -> ชิด แล้วลองตีใหม่
                    goal = nxt[0]
                    ms = int(min(1500, max(250, (tt - goal) * span * WALK_MS_PER_PX)))
                    ui(f"⚔️ ตียังไม่โดน ({t + 1}/{ENGAGE_TRIES}) เดินเข้าให้ชิดเท้า")
                    log(f"[ตี] ฐานหิน t={tt:.2f} -> เป้า {goal:.2f} เดิน {ms}ms")
                    d.joystick(0, -1, ms)
                else:
                    ui(f"⚔️ ตียังไม่โดน ({t + 1}/{ENGAGE_TRIES}) หินชิดสุดแล้ว ดันตรงอีกนิด")
                    d.joystick(0, -1, 250)
            else:
                ui(f"⚔️ ตียังไม่โดน ({t + 1}/{ENGAGE_TRIES}) ดันตรง")
                d.joystick(0, -1, 350)                       # หินชิด/บังตัว: ดันไปข้างหน้าอีกนิดแล้วตีใหม่
            nap(0.2)
        ui("⚠️ ตีไม่โดนเป้า")
        self._pet_trouble("ตีไม่โดนแร่")
        return "miss"

    def reread_name_tilted(self, name, v):
        """อ่านชื่อไม่ออก: ก้มกล้องลง 1 ระยะ (พื้นหลังหลังแถบชื่อเปลี่ยนจากท้องฟ้าเป็นพื้นหญ้า) อ่านใหม่ แล้วเงยกลับที่เดิม"""
        ui("🎥 อ่านชื่อไม่ออก → ก้มกล้องลงอ่านใหม่")
        done = self.cam.tilt_down()
        if not done:
            ui("🎥 ก้มกล้องไม่ได้ ข้าม")
            return v, name
        try:
            nap(0.3)
            for _ in range(3):
                fr = self.frame(fast=True)
                bar = read_target_bar(fr)
                if not bar["engaged"]:
                    continue
                n2 = read_target_name(fr, bar)
                v2 = name_verdict(n2, self.period)
                log(f"[ชื่อ] หลังก้มกล้อง '{n2}' -> {v2}")
                if v2 != "unknown":
                    ui("🎥 อ่านชื่อได้แล้ว")
                    return v2, n2
        finally:
            self.cam.tilt_restore(done)
            ui("🎥 เงยกล้องกลับที่เดิม")
        return v, name

    def chop_until_empty(self):
        """ตีรัวจนเลือดเป้าหมดหมด -> 'empty' | 'gone' (แถบหาย) | 'stuck' (เลือดไม่ลด) | 'timeout'
        แตะดาบรัว BURST_TAPS ครั้งแล้วค่อยอ่านเลือด (ไม่ใช้นาฬิกา/ยามในลูปนี้ให้เร็ว) เหนื่อย = พักแล้วตีต่อ"""
        d, t0, last_hp, stale, nudges, lost = self.dev, time.time(), None, 0, 0, 0
        slot_done = False
        unread = 0
        rise_n = 0
        switches = 0
        while time.time() - t0 < HIT_TIMEOUT:
            fr = self.frame(fast=True)
            if banner_present(fr):
                if TIRED_REST_SEC > 0:
                    ui(f"😮‍💨 เหนื่อย พัก {TIRED_REST_SEC}วิ")
                    nap(TIRED_REST_SEC)
                    continue
                nap(0.4)                                          # ไม่พัก: รอแถบข้อความหายแล้วตีต่อเลย
                continue
            self.eat_if_hungry(fr)
            if pickaxe_state(fr) == "empty":
                self._empty_n = getattr(self, "_empty_n", 0) + 1
                if self._empty_n >= 3:                           # ไม่มีแถบความทนทานติดกัน 3 ครั้ง = ขวานพัง (0) -> ซ่อม
                    self._empty_n = 0
                    ui("🔧 ไม่เห็นแถบความทนทาน (ขวานพัง/มือเปล่า?) → ซ่อมแล้วตีต่อ")
                    self.repair_pickaxe()
                    continue
            else:
                self._empty_n = 0
            _ps = pickaxe_state(fr)
            if _ps != getattr(self, "_last_ps", None):                # บันทึกเมื่อสถานะแถบขวานเปลี่ยน (ไว้ดูย้อนหลัง)
                self._last_ps = _ps
                log(f"[ขวาน] สถานะแถบความทนทาน={_ps} เขียว/ส้ม/แดง={_PICK_DBG[0]}")
                if _ps != "ok":
                    try:
                        os.makedirs(DEBUG_DIR, exist_ok=True)
                        cv2.imwrite(os.path.join(DEBUG_DIR, "dur_%s.png" % _ps), cv2.resize(fr.crop("durability"), None, fx=6, fy=6))
                    except Exception:
                        pass
            if pickaxe_state(fr) in ("broken", "low"):                     # ขวานแดง/ส้มระหว่างตี: ยืนยันอีกรอบ แล้วซ่อมทันที (ซ่อมเสร็จตีต่อได้เลย ไม่ต้องกดช่องขวานอีก)
                nap(0.3)
                fr = self.frame(fast=True)
                if pickaxe_state(fr) in ("broken", "low"):
                    ui("🔧 ขวานแดงระหว่างตี → ซ่อมแล้วตีต่อ")
                    if self.repair_pickaxe():
                        continue
                    # ซ่อมไม่ได้/ข้ามเพราะแค่ส้ม -> ตีต่อ (เดิมวน continue ไม่ตี จนเสียเวลาเป็นสิบวินาที)
            bar = read_target_bar(fr)
            if last_hp is not None and last_hp <= SINGLE_TAP_HP + 0.05 and find_hand(fr):
                ui("🖐 เห็นรูปมือ = แร่แตกแล้ว หยุดตี")
                return "empty"
            if bar["engaged"] and last_hp is not None and bar["hp"] >= last_hp + JUMP_UP:
                if find_hand(fr):
                    ui("⛏ เลือดพุ่งกลับ + เห็นรูปมือ = ก้อนเดิมแตก หยุดตีไปเก็บของก่อน")
                    return "empty"
                try:
                    nm_sw = read_target_name(fr, bar)
                    vd_sw = name_verdict(nm_sw, self.period)
                except Exception:
                    nm_sw, vd_sw = "", "unknown"
                if vd_sw == "bad":
                    ui(f"⛏ แร่แตกแล้ว เกมล็อกเป้าใหม่ไม่ใช่แร่ ({nm_sw[:20]}) → หยุดตี กดรูปมือ/Pick All แล้วหาก้อนใหม่")
                    return "empty"
                switches += 1
                if switches >= 4:
                    ui("⛏ เป้าสลับก้อนบ่อย หยุดตี")
                    return "empty"
                last_hp, stale = bar["hp"], 0                # เกมสลับไปล็อกก้อนใหม่เอง (ไม่มีรูปมือ) ตีก้อนใหม่ต่อเลย ไม่รวน
                ui(f"🔁 เกมสลับเป้าเป็นก้อนใหม่ (เลือด {bar['hp'] * 100:.0f}%) ตีต่อ")
                continue
            if not bar["engaged"]:
                if find_hand(fr):
                    ui("🖐 แถบเป้าหาย + เห็นรูปมือ = หินแตกแล้ว ไปเก็บของ")
                    return "empty"
                if last_hp is not None and last_hp <= 0.35:
                    ui("⛏ แถบเป้าหาย (เลือดใกล้หมด) = หินแตกแล้ว กดตำแหน่งรูปมือเก็บเลย")
                    return "gone"
                lost += 1                                    # เลือดยังเหลือเยอะแต่แถบหาย: น่าจะอ่านพลาด ตีต่อก่อน
                log(f"[ตี] แถบเป้าหายตอนเลือดเหลือ {0 if last_hp is None else last_hp * 100:.0f}% ({lost}/{BAR_LOST_RETRY})")
                if lost >= BAR_LOST_RETRY:
                    ui("⚠️ แถบเป้าหาย ทั้งที่เลือดยังเหลือ")
                    return "lost"
                d.burst(*fr.A("sword"), BURST_TAPS)                  # เลือดยังเหลือ: ตีต่อ แล้วรอแถบขึ้น (เกมหน่วง)
                t_w = time.time()
                while time.time() - t_w < HIT_BAR_WAIT:
                    nap(0.35)
                    fr = self.frame(fast=True)
                    if read_target_bar(fr)["engaged"]:
                        break
                continue
            lost = 0
            if bar["hp"] <= 0.02:
                # เลือด 0: อาจอ่านพลาด (ภาพไหล/เลขดาเมจบัง) ดูซ้ำสูงสุด 3 ครั้งก่อนเชื่อ
                for _ in range(3):
                    nap(0.25)
                    fr = self.frame(fast=True)
                    bar = read_target_bar(fr)
                    if not bar["engaged"] or bar["hp"] > 0.02:
                        break
                if not bar["engaged"]:
                    continue
            if bar["hp"] <= 0.02:
                if find_hand(fr) or (last_hp is not None and last_hp <= 0.25):
                    ui("⛏ เลือดหมดแล้ว")
                    return "empty"
                if last_hp is not None and unread >= 1:      # เคยอ่านเลือดได้ แล้วอ่านได้ 0 ติดกันหลายรอบ (แถบว่างเปล่า) = แร่แตกแล้ว ไปเก็บ ไม่เดินหนี
                    ui("⛏ แถบเลือดว่าง (0%) ติดกัน = แร่แตกแล้ว ไปเก็บของ")
                    return "empty"
                if last_hp is None and unread >= 1:          # empty0: เห็นเป้าครั้งแรกเลือดก็ 0 ติดกัน 2 รอบ (แร่แตกตั้งแต่ตีครั้งแรก) = ไปเก็บ ไม่ตีลมต่อ ~30 วิ
                    ui("⛏ เลือด 0% ตั้งแต่แรก = แร่แตกแล้ว ไปเก็บของ")
                    return "empty"
                unread += 1                                  # เลือดเหลือเยอะ (หรือยังไม่เคยอ่านได้) แต่อ่านได้ 0 = อ่านเลือดไม่ได้ ตีต่อ ไม่เหมาว่าหมด
                log(f"[ตี] อ่านเลือดได้ 0 แต่ยังไม่เห็นรูปมือ/เลือดก่อนหน้า {0 if last_hp is None else last_hp * 100:.0f}% ({unread}/{3 if last_hp is None else 8})")
                if unread >= (10 if time.time() - getattr(self, "_hit_ok_t", 0) < 90 else (3 if last_hp is None else 8)):      # ไม่เคยอ่านเลือดได้เลย (มักไม่ใช่เป้าที่ตีได้ เช่น Stone Mine) เลิกเร็ว
                    ui("⚠️ อ่านเลือดไม่ได้")
                    return "lost"
                ui("⛏ อ่านเลือดไม่ได้ → ตีต่อ")
                d.burst(*fr.A("sword"), BURST_TAPS)
                continue
            unread = 0
            if last_hp is not None and last_hp <= 0.60 and bar["hp"] >= last_hp + 0.12:
                rise_n += 1       # เลือดพุ่งขึ้นเองตอนที่กำลังตี = อ่านแถบผิด (แร่น่าจะแตกแล้ว เหลือแต่กรอบขาว)
                if rise_n >= 2 or find_hand(fr):
                    ui("⛏ เลือดพุ่งขึ้นผิดปกติ = แร่น่าจะแตกแล้ว → ไปเก็บ")
                    save_event("hp_rise", fr)
                    return "empty"
            else:
                rise_n = 0
            ui(f"⛏ ตีรัว เลือด {bar['hp'] * 100:.0f}%")
            if last_hp is not None and bar["hp"] > 0.05:            # equip1: ตีครบชุดแล้วเลือดลดนิดเดียวติดกัน = ไม่ได้ถือขวาน (ปกติชุดละ ~25% มือเปล่า ~2%)
                dr = last_hp - bar["hp"]
                if dr >= WEAK_DROP:
                    self._weak_n = 0
                elif dr >= -0.01:
                    self._weak_n = getattr(self, "_weak_n", 0) + 1
                    if self._weak_n >= WEAK_CYCLES and slot1_frame(fr) < 0.45 and time.time() - getattr(self, "_equip_t", 0.0) > 12:
                        self._weak_n, self._equip_t, stale = 0, time.time(), 0
                        ui("⛏ ตีเบามาก = ไม่ได้ถือขวาน → กดช่องขวาน")
                        save_event("equip", fr)
                        d.tap(*fr.A("pickaxe_slot"))
                        nap(1.2)
                        if repair_dialog_open(self.frame(guard=False, fast=True)):      # ขวานพังพอดี: ให้ขั้นตอนซ่อมทำต่อ
                            self.repair_pickaxe(force=True)      # axe3: หน้าต่างซ่อมขึ้นเอง = พังจริงแน่ ไม่สนช่วงพักซ่อม
                        last_hp = bar["hp"]
                        continue
            if last_hp is not None and bar["hp"] >= last_hp - 0.01:
                stale += 1
            else:
                stale = 0
            last_hp = bar["hp"]
            if stale >= STALE_CYCLES:
                nudges += 1
                stale = 0
                if nudges > 3:
                    ui("⚠️ ตีแล้วเลือดไม่ลด")
                    save_event("hp_stuck", fr)
                    return "stuck"
                if pickaxe_state(fr) in ("broken", "low", "empty"):
                    self.repair_pickaxe()
                    continue
                if bar["hp"] >= 0.9 and self._full_not_ore():
                    return "lost"
                ui("⛏ เลือดไม่ลด ขยับเข้าไปอีกนิด")
                d.joystick(0, -1, 300)
            if SLOT1_AT_HP and not slot_done and bar["hp"] <= SLOT1_AT_HP:
                slot_done = True                                 # เลือดเหลือน้อย: กดช่อง 1 ครั้งเดียว ช้าๆ แล้วตีปกติต่อ
                ui(f"🔢 เลือดเหลือ ≤{SLOT1_AT_HP * 100:.0f}% → กดช่อง 1 (ช้าๆ 1 ครั้ง)")
                d.hold(*fr.A("pickaxe_slot"), SLOT1_PRESS_MS)
                nap(0.3)
            if bar["hp"] <= SINGLE_TAP_HP:                       # เลือดต่ำ: ตีช้าลง ทีละครั้ง กันตีเลยไปโดนก้อนข้างๆ
                d.hold(*fr.A("sword"), SLOW_HOLD_MS)
                nap(SLOW_GAP)
            else:
                d.burst(*fr.A("sword"), BURST_TAPS)
        ui("⚠️ ตีนานเกินกำหนด")
        return "timeout"

    def _full_not_ore(self):
        """pet9: ตีแล้วเลือดเป้าเต็มไม่ลด และอ่านชื่อ 2 ภาพไม่ใช่แร่ทั้งคู่ = ดาบไปล็อกสัตว์เลี้ยงของเรา (28 ธ.ค. 07:17 ตีกระรอก ~40 วิ)"""
        for i in range(2):
            fr = self.frame(fast=True)
            b = read_target_bar(fr)
            if not b["engaged"] or b["hp"] < 0.9 or name_verdict(read_target_name(fr, b), self.period) == "ore":
                return False
            if i == 0:
                nap(0.4)
        ui("🐿 เป้าเลือดเต็มและไม่ใช่ชื่อแร่ (น่าจะกระรอก) → เลิกตี หาแร่ใหม่")
        self._pet_trouble("ดาบล็อกสัตว์เลี้ยง", sure=True)
        return True

    def _still_alive(self):
        """pick5: เห็นแถบเป้ามีเลือด > 5% ตรงกัน 2 ภาพ และไม่เห็นรูปมือ -> แร่ยังไม่แตก"""
        for i in range(2):
            fr = self.frame(fast=True)
            b = read_target_bar(fr)
            if not b["engaged"] or b["hp"] <= 0.05 or (b["hp"] > 0.6 and find_hand(fr)):     # pick6: เลือดเหลือน้อย = ก้อนที่ตีอยู่ แม้เห็นรูปมือของก้อนข้างๆ (28 ธ.ค. 05:10)
                return False
            if i == 0:
                nap(0.4)
        return True

    def collect(self):
        """เลือดหมด/มือขึ้น -> กดบริเวณรูปมือรัวๆ (วนจุดกดรอบๆ ตำแหน่งที่ตรวจเจอ/ตำแหน่งเดา) จนหน้าต่าง Pick All ขึ้น แล้วกด Pick All
        (ตัวตรวจมือเคยพลาดจุดไปราว 30-50px และมือเดิมหายเองได้ ไม่ใช้ 'มือหาย' เป็นหลักฐานว่าเก็บแล้ว)"""
        d = self.dev
        if COLLECT_DELAY > 0:
            nap(COLLECT_DELAY)
        offs = [(0, 0), (-30, 0), (-55, -5), (-30, -16), (0, -16), (-15, 12)]
        got = False
        for k in range(PICK_TRIES):
            t_end = time.time() + PICK_WAIT + PICK_WAIT_MAX
            i, pa, h = 0, None, None
            while time.time() < t_end:
                fr = self.frame(fast=True)
                pa = find_pick_all(fr)
                if pa:
                    break
                h = find_hand(fr)
                # pick4: สลับกดปุ่มมือด้านขวาเสมอ (เดิมถ้าเห็นมือลอยข้างแร่จะกดแต่ตรงนั้น บางมุมกดไม่ติดเลย เสีย 24 วิ + ของทั้งก้อน 25 ธ.ค. 15:30, 15:35)
                base = (h or (int(565 * fr.sx), int(376 * fr.sy))) if i % 2 == 0 else fr.A("hand_guess")   # ไม่เจอมือ: สลับกดข้างตัวละคร(มือลอย)/ปุ่มมือขวา
                o = offs[i % len(offs)]
                i += 1
                d.tap(int(base[0] + o[0] * fr.sx), int(base[1] + o[1] * fr.sy))
                if k == 0 and i == 1:
                    ui("🖐 กดรูปมือรัวๆ" if h else "🖐 กดตำแหน่งรูปมือรัวๆ (ตรวจไม่เจอ)")
                nap(COLLECT_TAP_GAP)
            if pa:
                d.tap(*pa)
                nap(AFTER_PICK_WAIT)
                self.stats["เก็บ"] += 1
                got = True
                ui("🎒 เก็บของแล้ว (Pick All)")
                fr = self.frame(fast=True)
                if bag_state(fr) == "full" and self._bag_full_confirm():
                    self.bag_full = True                         # วงแหวนกระเป๋าเหลือง = เต็ม: จบรอบนี้แล้วเดินไปกล่อง
                if find_hand(fr) and k < PICK_TRIES - 1 and not getattr(self, "_extra_pick", False):
                    nap(0.8)                                     # รูปมือค่อยๆ จางหลังเก็บ: เช็กซ้ำก่อนกดต่อ (กันเสียเวลา 20 วิ)
                    if find_hand(self.frame(fast=True)):
                        self._extra_pick = True                  # ของอีกกอง: กดต่อได้แค่ 1 ครั้งเพิ่ม
                        continue
                self._extra_pick = False
                return True
            log(f"[เก็บ] รอบ {k + 1}: กดรัว {i} ครั้ง ไม่เจอ Pick All")
            if got:                                              # pick2: เก็บกองแรกไปแล้ว กดต่อรอบเดียวไม่มีอีก = จบ (เดิมกดต่ออีก 2 รอบ เสีย ~15 วิ)
                self._extra_pick = False
                break
            if self._still_alive():                               # pick5: แถบเลือดแร่ยังอยู่ = ยังไม่แตก ไม่ต้องกดเก็บต่ออีก 3 รอบ (28 ธ.ค. 01:54 เสีย 18 วิ)
                log("[เก็บ] แถบเลือดแร่ยังอยู่ -> เลิกกดเก็บ")
                return False
        if not got:
            ui("⚠️ กดรัวแล้วไม่เจอ Pick All (เซฟภาพ debug/nopick.png)")
            self._pet_trouble("กดมือแล้วไม่เจอ Pick All")
            try:
                os.makedirs(DEBUG_DIR, exist_ok=True)
                cv2.imwrite(os.path.join(DEBUG_DIR, "nopick.png"), self.fr.img)
            except Exception:
                pass
        return got

    def eat_if_hungry(self, fr=None, force=False):
        """หลอดอาหารหรือน้ำเหลือ 0 -> กดช่องอาหาร 1 ครั้ง (ไม่ถี่เกินไป)"""
        if not EAT_ENABLED:
            return False
        now = time.time()
        if not force and now - getattr(self, "_eat_chk", 0) < EAT_CHECK_EVERY:
            return False
        self._eat_chk = now
        if now - getattr(self, "_eat_at", 0) < EAT_COOLDOWN:
            return False
        fr = fr or self.frame(guard=False, fast=True)
        f, w = bar_fill(fr, "food_bar"), bar_fill(fr, "water_bar")
        if f is None or w is None:
            return False
        if f > EAT_EMPTY_FILL and w > EAT_EMPTY_FILL:
            return False
        if not sword_present(fr)[0]:                       # ไม่เห็นปุ่มตี = ไม่ได้อยู่ในหน้าเกม (ออกเกม/เมนู) ห้ามกดช่องอาหาร
            return False
        self._eat_at = now
        ui(f"🍲 {'หิว' if f <= EAT_EMPTY_FILL else ''}{'/' if f <= EAT_EMPTY_FILL and w <= EAT_EMPTY_FILL else ''}{'กระหาย' if w <= EAT_EMPTY_FILL else ''} (อาหาร {f * 100:.0f}% น้ำ {w * 100:.0f}%) → กดช่องอาหาร 1 ครั้ง")
        self.dev.tap(*fr.A("food_slot"))
        nap(1.2)
        fr2 = self.frame(guard=False, fast=True)
        f2, w2 = bar_fill(fr2, "food_bar"), bar_fill(fr2, "water_bar")
        if f2 is not None and f2 <= EAT_EMPTY_FILL and f <= EAT_EMPTY_FILL:
            self._eat_fail = getattr(self, "_eat_fail", 0) + 1
            ui(f"⚠️ กดช่องอาหารแล้วหลอดอาหารยังหมด ({self._eat_fail}/2) อาหารหมด/ผิดช่อง?")
            self._eat_at = time.time() + 20
            if self._eat_fail >= 2:
                if FOOD_HOME and HOME_DEPOSIT and now - getattr(self, "_food_home_t", -1e9) > FOOD_HOME_AGAIN:
                    self._food_home_t, self._need_food, self._eat_fail = now, True, 0
                    self._eat_at = time.time() + 150                 # ระหว่างทางกลับบ้านไม่ต้องกดช่องว่างซ้ำ
                    ui("🍲 อาหารในช่อง 2 หมด → จบก้อนนี้แล้วกลับบ้านหยิบจากกล่อง")
                    return False
                raise Stop("อาหารหมด (กินแล้วหลอดอาหารไม่ขึ้น 2 ครั้ง)")
        else:
            self._eat_fail = 0
            ui(f"🍲 กินแล้ว (อาหาร {f2 * 100:.0f}% น้ำ {w2 * 100:.0f}%)" if f2 is not None else "🍲 กินแล้ว")
        return True

    def repair_pickaxe(self, force=False):
        """ขวานแดง: กดช่องขวาน -> รอหน้าต่างซ่อมขึ้น -> กด Fix -> รอ -> กด Equip Now (ตำแหน่งปุ่มเดียวกัน) -> ปิดถ้ายังค้าง"""
        d = self.dev
        if force:                                                # axe3: 27 ธ.ค. 20:00 อ่านแดงผิด -> พักซ่อม 5 นาที แล้วขวานพังจริงใน 1 นาที หน้าต่างซ่อมขึ้นแล้วแต่ไม่กด ตีมือเปล่า 4 นาที
            self._low_skip_until = 0
        if time.time() < getattr(self, "_low_skip_until", 0):
            return False
        opened_any = False
        for attempt in range(REPAIR_MAX_FAILS):
            ui(f"🔧 ขวานแดง ซ่อม ({attempt + 1}/{REPAIR_MAX_FAILS})")
            fr = self.frame(guard=False, fast=True)
            opened = bool(repair_dialog_open(fr))                # axe3: ขึ้นอยู่แล้ว ไม่ต้องกดช่องขวานซ้ำ
            if opened:
                opened_any, self._noopen_n = True, 0
            for tap_n in range(0 if opened else 2):                               # กดช่องขวานแดง 1 หรือ 2 ครั้ง หน้าต่างซ่อมถึงจะขึ้น
                d.tap(*fr.A("pickaxe_slot"))
                for _ in range(3):
                    nap(REPAIR_WAIT / 2)
                    fr = self.frame(guard=False, fast=True)
                    if repair_dialog_open(fr):
                        opened = opened_any = True
                        self._noopen_n = 0
                        break
                if opened:
                    break
                log(f"[ซ่อม] กดช่องขวานครั้งที่ {tap_n + 1} หน้าต่างยังไม่ขึ้น")
            if not opened:
                ui("⚠️ หน้าต่างซ่อมไม่ขึ้น ลองใหม่")
                continue
            nap(REPAIR_WAIT)                                     # หน้าต่างขึ้นแล้วรอก่อนกด Fix
            fr = self.frame(guard=False, fast=True)
            save_event("repair", fr)
            c, o = repair_left(fr)                               # fixbag1: ผู้ใช้ใส่ของซ่อมไว้ในกระเป๋าช่าง -> ดูจำนวนจากหน้าต่างนี้
            self._mat = {"use_crystal": None if c is None else c - 7, "use_orb": None if o is None else o - 10}
            ui(f"🔧 ของซ่อมที่มี: คริสตัล {c if c is not None else '?'} หินเขียว {o if o is not None else '?'}")
            if (c is not None and c < 28) or (o is not None and o < 40):
                ui("⚠️ ของซ่อมใกล้หมด")
            d.tap(*fr.A("repair_btn"))                           # Fix
            nap(REPAIR_WAIT)
            fr = self.frame(guard=False, fast=True)
            if repair_dialog_open(fr):
                d.tap(*fr.A("repair_btn"))                       # Equip Now
                nap(REPAIR_WAIT)
                fr = self.frame(guard=False, fast=True)
            if repair_dialog_open(fr):
                d.tap(*fr.A("repair_close"))                     # ยังค้างอยู่ ปิดหน้าต่าง
                nap(REPAIR_WAIT)
                fr = self.frame(guard=False, fast=True)
            if pickaxe_state(fr) not in ("broken", "low", "empty"):
                ui("🔧 ซ่อมขวานแล้ว")
                self._low_skip_until = time.time() + 2400        # axe4: ซ่อมครั้งหนึ่งใช้ได้ 55-73 นาที แดงภายใน 40 นาที = อ่านสีผิด (27 ธ.ค. 07:32 ซ่อม 07:39 อ่านแดงอีก)
                return True
        if not opened_any:                                       # pick3: หน้าต่างซ่อมไม่ขึ้นเลย = เกมถือว่าขวานยังไม่พัง (อ่านสีผิด) -> ตีต่อ ไม่หยุดบอท
            got = self.stats["เก็บ"]
            if got != getattr(self, "_noopen_got", None):        # ขุดได้แร่หลังครั้งก่อน = ขวานดีอยู่ เริ่มนับใหม่ (27 ธ.ค. 01:33 หมวกแดงของกระรอกทับแถบขวาน สะสม 3 ครั้งใน 2 ชม. แล้วออกจากเกมเอง)
                self._noopen_n, self._noopen_got = 0, got
            self._noopen_n = getattr(self, "_noopen_n", 0) + 1
            if pickaxe_state(self.frame(guard=False, fast=True)) == "ok" or self._noopen_n < 3:
                ui("🔧 หน้าต่างซ่อมไม่ขึ้น = ขวานยังไม่พัง → ตีต่อ")
                self._low_skip_until = time.time() + 300         # axe1: เดิม 60 กดช่องขวานซ้ำเสียครั้งละ 20 วิ
                return False
        raise Stop("ซ่อมขวานไม่สำเร็จ (ไม้ไม่พอ?)")

    def leave(self, rock, why):
        """ไม่ใช่หิน/ตีไม่โดน: ถอยออกจากเป้า เบี่ยงข้าง และจำตำแหน่งไว้ ไม่กลับมาตีอีก"""
        ui(f"🚪 {why} ออกจากเป้า")
        self.dev.joystick(0, 1, 1000)
        nap(0.2)
        self.dev.joystick(random.choice([-1, 1]), 0, 700)
        nap(0.2)
        self.black.append((rock["base"], time.time() + BLACKLIST_SEC))

    def _smash_stone(self):
        """stone1: ดาบล็อกหินธรรมดา (Stone Mine) ที่บังแร่ซ้ำเป็นครั้งที่ 2 ใน 2 นาที -> ทุบให้แตกเลย ไม่ถอยวนหาใหม่
        (26 ธ.ค. 05:28 และ 11:21 วน 5 ครั้ง เสียครั้งละ ~3 นาที) -> True = จัดการแล้ว"""
        name = getattr(self, "_last_name", "") or ""
        words = [w for w in name.replace("|", " ").replace("_", " ").lower().split()]
        if sum(1 for w in words if difflib.SequenceMatcher(None, "stone", w).ratio() >= 0.8) < 2:
            return False
        now = time.time()
        self._stone_t = [t for t in getattr(self, "_stone_t", []) if now - t < 120] + [now]
        if len(self._stone_t) < 2:
            return False
        ui("🪨 หินธรรมดาบังแร่ซ้ำ → ทุบให้แตกก่อน")
        t0, off = time.time(), 0
        while time.time() - t0 < 16.0:
            self.dev.burst(*self.frame(guard=False, fast=True).A("sword"), 4)
            nap(0.25)
            tb = read_target_bar(self.frame(guard=False, fast=True))
            off = off + 1 if not tb["engaged"] or tb["hp"] <= 0.02 else 0
            if off >= 2:
                ui(f"🪨 หินธรรมดาแตกแล้ว ({time.time() - t0:.0f} วิ)")
                self._stone_t = [time.time()]                    # ก้อนถัดไปที่บังอยู่ข้างๆ ทุบได้เลย
                return True
        ui("🪨 ทุบไม่แตกใน 16 วิ → ถอยไปหาที่อื่น")
        self._stone_t = []
        return False

    def mine_one(self):
        self.eat_if_hungry(force=True)
        if pickaxe_state(self.frame(guard=False, fast=True)) in ("broken", "low", "empty"):
            self.repair_pickaxe()
        for k in range(ROCK_TRIES_PER_ROUND):
            rock = self.nearby_target() if (NEARBY_FIRST and k == 0 and self.stats["ตีสำเร็จ"] > 0 and self.cam.ok) else None
            rock = rock or self.find_target()
            if rock is None:
                return False
            rock = self.approach(rock)
            if rock is None:
                continue
            res = self.hit_once(rock)
            if res in ("ore", "unknown"):
                self.stats["ตีสำเร็จ"] += 1
                self._last_prog_t = time.time()                    # fix79: นาฬิกา "ตีแร่สำเร็จล่าสุด" (ไว้หยุดเมื่อไม่เจอแร่นานเกิน NO_ORE_STOP_SEC)
                if res == "ore" and getattr(self, "_cur_col", None):
                    self.ore_col = (self._cur_col[0], self._cur_col[1], time.time())     # จำสีแร่ที่ตีโดนจริงไว้เทียบ
                    log(f"[สีแร่] จำ H={self._cur_col[0]:.0f} S={self._cur_col[1]:.0f}")
                if res == "ore":                                   # fix79: เฉพาะชื่อยืนยันว่าเป็นแร่ (เดิมนับ "ชื่อไม่ชัด" ด้วย -> อ่านเลือดไม่ได้แล้วตีต่อ 10 รอบ ตีอากาศ)
                    self._hit_ok_t = time.time()                   # ตีโดนแล้ว (แถบเลือดขึ้น) -> ถ้าอ่านเลือดไม่ได้ช่วงสั้นๆ ให้ตีต่อ ไม่ทิ้ง
                else:
                    self._hit_ok_t = 0
                ui("✅ ตีโดน ชื่อตรงแร่" if res == "ore" else "✅ ตีโดน (อ่านชื่อไม่ชัด)")
                self.report_time("ตีสำเร็จ" if res == "ore" else "ตีสำเร็จ(ชื่อไม่ยืนยัน)")
                tilt_done = 0
                if DAY_TILT and self.cam.ok and self.period != "night":
                    ui("🎥 กลางวัน: ก้มกล้องลง ให้พื้นหลังแถบชื่อไม่จางไปกับท้องฟ้า")
                    try:
                        tilt_done = self.cam.tilt_down()
                    except Exception as e:
                        log(f"[กล้อง] ก้มกล้องพลาด {e}")
                try:
                    end = self.chop_until_empty()
                finally:
                    if tilt_done:
                        try:
                            self.cam.tilt_restore(tilt_done)
                        except Exception as e:
                            log(f"[กล้อง] เงยกลับพลาด {e}")
                if end in ("empty", "gone"):
                    got = self.collect()
                    for _re in range(3):                              # กดรูปมือแล้วไม่มี Pick All + แร่ยังมีเลือด = รูปมือหลอก (แร่ยังไม่แตก) -> กลับไปตีต่อ
                        if got:
                            break
                        frx = self.frame(fast=True)
                        bx = read_target_bar(frx)
                        if not (bx["engaged"] and bx["hp"] > 0.05):
                            break
                        try:                                          # chick1: เป้าที่ค้างอยู่ต้องเป็นแร่ (เดิมตีไก่ที่เดินมาข้างแร่วน 2 นาที 25 ธ.ค. 19:43)
                            nmx = read_target_name(frx, bx)
                            if name_verdict(nmx, self.period) == "bad":
                                ui(f"🐔 เป้าไม่ใช่แร่ ({nmx[:18]}) → ไปหาแร่ก้อนอื่น")
                                self._equip_t = time.time()
                                break
                            if bx["hp"] >= 0.9 and self._full_not_ore():
                                break
                        except (Stop, AreaOut):
                            raise
                        except Exception as e:
                            log(f"[ตี] อ่านชื่อเป้าพลาด {e!r}")
                        ui(f"⛏ ยังไม่แตก (แร่ยังมีเลือด {bx['hp'] * 100:.0f}%) → ตีต่อ")
                        end = self.chop_until_empty()
                        if end not in ("empty", "gone"):
                            break
                        got = self.collect()
                    return True
                if end == "stuck":                                   # ก่อนทิ้งหิน ลองกดตำแหน่งมือเก็บ 1 รอบ (เผื่อแร่แตกแล้วแต่อ่านแถบผิด)
                    ui("🖐 ตีไม่เข้า → ลองกดเก็บก่อนออก")
                    try:
                        self.collect()
                    except Stop:
                        raise
                    except Exception as e:
                        log(f"[เก็บ] ลองเก็บก่อนออกพลาด {e}")
                self.leave(rock, "ตีไม่เข้า")
                continue
            if res == "bad" and self._smash_stone():
                continue
            self.leave(rock, "ไม่ใช่หิน" if res == "bad" else "ตีไม่โดน")
            self.report_time(f"ตีไม่สำเร็จ:{res}")
        return False

    # ---------------------------------------------------------------- ลูปหลัก
    def setup(self):
        self.frame(guard=False)
        self.startup_check()
        ui("🎥 ตรวจกล้อง...")
        self.cam.ensure()
        ui("🎥 กล้อง: " + (f"ใช้ได้ (ลากแนว{'นอน' if self.cam.axis == 'x' else 'ตั้ง'})" if self.cam.ok else "หมุนไม่ได้ → เดินหาแทน"))
        ui(f"🕐 {self._tstr} {PERIOD_TH[self.period]} ({self._src})")
        if not COORD_REFS:
            self.search_pt = None
            self.box_pt = None
            ui("⏭ ไม่ได้ใส่ --pos → ไม่เดินตามพิกัด (หาหินรอบตัว)")
        elif not self.search_pt:
            c = self.nav.read_stable()
            if c:
                self.search_pt = c
                ui(f"📍 จุดมองหา = ตำแหน่งนี้ {c[0]},{c[1]}")
            else:
                ui("⚠️ อ่านพิกัดไม่ได้ → ไม่เดินตามพิกัด")
        if not self.box_pt:
            log("ไม่ได้ตั้ง BOX_COORD/--pos -> จะข้ามขั้นตอนไปกล่อง")

    def run(self, max_rounds=0):
        self.setup()
        self._last_prog_t = time.time()
        while True:
            self.stats["รอบ"] += 1
            r = self.stats["รอบ"]
            ui(f"━━ รอบ {r} │ ตี {self.stats['ตีสำเร็จ']} │ เก็บ {self.stats['เก็บ']} │ บ้าน {self.stats['กลับบ้านสำเร็จ']} ━━")
            if getattr(self, "bag_full", False) or (bag_state(self.frame(guard=False, fast=True)) == "full" and self._bag_full_confirm()):
                self.go_bag_box()
            if r == 1:
                self._start_hungry()
            if getattr(self, "_need_food", False):
                self.go_food_home()
            if r == 1 and self.search_pt and math.hypot(self.search_pt[0] - MINE_PT[0], self.search_pt[1] - MINE_PT[1]) <= max(
                    AREA_RADIUS, math.hypot(HOME_WARP_PT[0] - MINE_PT[0], HOME_WARP_PT[1] - MINE_PT[1]) + 26):
                p0, self.search_pt = self.search_pt, MINE_PT       # walk3: ศูนย์กลางพื้นที่ = กลางดงแร่เสมอ (เดิมใช้จุดที่เริ่มรัน เริ่มข้างบ้านแล้วโดนดึงกลับมาข้างบ้าน)
                if math.hypot(p0[0] - HOME_WARP_PT[0], p0[1] - HOME_WARP_PT[1]) < 26:
                    ui("🚶 เริ่มจากที่บ้าน → เดินไปดงแร่ก่อน")
                    q = self.next_ore_pt(MINE_PT)
                    if not self.fast_walk(q, 20, 16, first_ms=1200):       # cam1: เข้าทุ่งแล้ว (ห่าง 20) เริ่มหาแร่เลย เดิมต้องถึงจุดเป๊ะ วนข้ามแร่ที่เห็นอยู่
                        self.fast_walk(q, 20, 16)
            self._restore_tilt()
            self._pull_back()
            self.go_search()
            self._no_ore_check()
            self._area_armed = True
            try:
                ok = self.mine_one()
            except AreaOut as e:                                   # fix79: หลุดพื้นที่ขุดระหว่างตีแร่ -> เดินกลับจุดตั้งต้น แล้วเริ่มรอบใหม่
                self._area_armed = False
                self.err_streak = 0
                self.rock_limit = MAX_ROCK_GREF
                self._return_home(str(e))
                continue
            except Exception as e:                                 # error แปลกๆ: เก็บรายละเอียดลงล็อกแล้วเริ่มรอบใหม่ (ซ้ำเกิน 5 ครั้งติดถึงหยุด)
                import traceback
                self.err_streak = getattr(self, "err_streak", 0) + 1
                log("[พัง] " + "".join(traceback.format_exception(type(e), e, e.__traceback__))[-1500:])
                ui(f"⚠️ เกิดข้อผิดพลาด {type(e).__name__}: {str(e)[:60]} → เริ่มรอบใหม่ ({self.err_streak}/5)")
                if self.err_streak >= 5:
                    raise
                self._restore_tilt()
                nap(1.0)
                continue
            finally:
                self._area_armed = False
            self.rock_limit = MAX_ROCK_GREF
            self.err_streak = 0
            self._restore_tilt()                                   # ตีเสร็จแล้ว ค่อยคืนกล้อง (ถ้าเจอแร่ตอนก้ม/เงยกล้อง)
            if getattr(self, "_need_food", False):
                self.go_food_home()
            elif getattr(self, "bag_full", False):
                self.go_bag_box()
            elif ok and TRASH_STONE and TRASH_TEST:
                self.trash_test()
            if ok:
                self.go_search()
                self.go_box()
            else:
                ui("↩ รอบนี้ยังไม่สำเร็จ เริ่มใหม่")
            self.go_search()
            if max_rounds and r >= max_rounds:
                return


RockLoopBase = RockLoop       # ตัวกลางเดิม (บอทแร่แต่ละชนิดแทนที่ชื่อ RockLoop ด้วยของตัวเอง)


class ImageDevice(Device):
    """ใช้ทดสอบ: ป้อนภาพนิ่งแทนการจับจากเครื่อง และไม่ส่งคำสั่งจริง"""

    def __init__(self, frame):
        super().__init__(dry=True)
        self.fixed = frame
        self.cmds = []

    def sh(self, cmd, binary=False, timeout=25):
        self.cmds.append(cmd)
        return b"" if binary else ""

    def grab(self):
        self.last = self.fixed
        return self.fixed

    def camera_available(self):
        return False


# =============================================================================
# คำสั่งเสริม
# =============================================================================
def countdown(sec, msg):
    log(msg)
    for s in range(sec, 0, -1):
        sys.stdout.write(f"\r{time.strftime('%H:%M:%S')}  เริ่มใน {s} วินาที...   ")
        sys.stdout.flush()
        nap(1)
    sys.stdout.write("\r\n")


def cmd_calibrate(args):
    profiles = load_profiles()
    if args.image:
        raw = cv2.imread(args.image)
        if raw is None:
            sys.exit(f"เปิดไฟล์ภาพไม่ได้: {args.image}")
        fr = Frame(cv2.resize(raw, (REF_W, REF_H)), raw.shape[:2], True) if args.landscape else make_frame(raw)
    else:
        dev = Device(dry=args.dry)
        ok, who = dev.root_ok()
        log(f"รูท: {'OK' if ok else 'ไม่ใช่ -> ' + who}")
        fr = dev.grab()
        if fr is None:
            sys.exit("จับภาพไม่ได้")
    clk = ClockReader()
    clk.update(fr, force=True)
    names, period, tstr, src = clk.current(fr)
    log(f"ภาพดิบ {fr.raw_shape[1]}x{fr.raw_shape[0]} -> ภาพแนวนอน {fr.w}x{fr.h} (หมุน={fr.rotated}) tesseract={'มี' if HAS_TESS else 'ไม่มี'}")
    log(f"เวลาในเกม: {tstr} ช่วง={period} โปรไฟล์ที่ใช้={names} แหล่ง={src} แสงฉาก={visual_period(fr.img)}")
    log(f"พิกัดบนจอ: {read_coords_once(fr)}")
    seen, score = hand_present(fr)
    log(f"รูปมือ: {'เห็น' if seen else 'ไม่เห็น'} คะแนน {score:.2f} (ไอคอนมือที่ใช้ {len(hand_masks())} แบบ)")
    bar = read_target_bar(fr)
    log(f"แถบเป้าหมาย: ขึ้น={bar['engaged']} เลือด={bar['hp']:.2f} ชื่อ='{read_target_name(fr, bar)}'")
    counts = {p: len(find_rocks(fr, [p], profiles)[0]) for p in PERIODS}
    log(f"หินที่แต่ละโปรไฟล์เห็น: {counts}")
    rocks, _ = find_rocks(fr, names, profiles)
    ov = fr.img.copy()
    for name, c in (("joy_center", (0, 255, 0)), ("sword", (0, 255, 0)), ("hand_guess", (255, 0, 255)), ("char_feet", (255, 255, 0))):
        cv2.circle(ov, fr.A(name), 10, c, 2)
        cv2.putText(ov, name, (fr.A(name)[0] + 12, fr.A(name)[1]), cv2.FONT_HERSHEY_SIMPLEX, 0.5, c, 1)
    for name in ("coords", "clock", "target_bar"):
        x1, y1, x2, y2 = fr.box(name)
        cv2.rectangle(ov, (x1, y1), (x2, y2), (200, 200, 0), 1)
        cv2.putText(ov, name, (x1 + 2, y1 + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 0), 1)
    for r in rocks:
        x, y, w, h = r["bbox"]
        cv2.rectangle(ov, (x, y), (x + w, y + h), (0, 0, 255), 2)
    os.makedirs(DEBUG_DIR, exist_ok=True)
    out = os.path.join(DEBUG_DIR, "calibrate.png")
    cv2.imwrite(out, ov)
    log(f"เซฟภาพตรวจ: {out}  (กรอบแดง=หินที่เห็น, วงกลม=ปุ่มที่บอทใช้, กรอบเหลือง=โซนอ่านพิกัด/เวลา/แถบเป้าหมาย)")


def cmd_test_input(args):
    dev = Device(dry=args.dry)
    ok, who = dev.root_ok()
    log(f"รูท: {'OK' if ok else 'ไม่ใช่ -> ' + who}")
    install_stop_handlers()
    countdown(5, "สลับเข้าเกมแล้วรอ (ตัวละครอย่าอยู่ใกล้มอน)")
    a = dev.grab()
    if a is None:
        sys.exit("จับภาพไม่ได้")
    os.makedirs(DEBUG_DIR, exist_ok=True)
    if args.what == "camera":
        global CAM_DRAG_MS
        TOUCH_BACKEND["camera"] = args.backend
        CAM_DRAG_MS = args.ms
        cam = Camera(dev)
        log(f"ทดสอบกล้อง: วิธี {args.backend} ลาก {args.ms}ms (ลากซ้าย-ขวา-ซ้าย แล้ววัดว่าฉากขยับกี่ px)")
        cv2.imwrite(os.path.join(DEBUG_DIR, "camera_before.png"), a.img)
        good = cam.try_calibrate()
        b = dev.grab()
        cv2.imwrite(os.path.join(DEBUG_DIR, "camera_after.png"), b.img)
        if good:
            cam.save()
            log(f"✅ กล้องหมุนได้ (ลาก 100px -> ฉากขยับ {cam.ratio * 100:+.0f}px) บันทึกค่าแล้ว ใช้ `run` ได้เลย")
        else:
            log("❌ กล้องไม่หมุน ลอง: python rock_loop.py camera-cal   (ลองทุกวิธีให้อัตโนมัติ)")
        return
    if args.what == "probe-touch":
        return cmd_probe_touch(dev, a)
    if args.what == "walkturn":
        return walkturn_report(dev, a, args)
    if args.what == "joystick":
        dev.joystick(0, -1, 1500)
    else:
        dev.hold(*a.A("sword"), 1500)
    nap(1.0)
    b = dev.grab()
    cv2.imwrite(os.path.join(DEBUG_DIR, f"{args.what}_before.png"), a.img)
    cv2.imwrite(os.path.join(DEBUG_DIR, f"{args.what}_after.png"), b.img)
    log(f"ภาพต่างกัน {frame_diff(a.img, b.img):.1f} (เกิน ~6 = ฉากขยับจริง) เซฟภาพก่อน-หลังใน debug/")


WALKTURN_EXPLAIN = """\
=== walkturn: เดินตรงค้าง + หมุนกล้องซ้ายช้าๆ พร้อมกัน (ไฟล์นี้เขียนไว้ให้ Claude อ่าน) ===
ทำอะไร: ดันจอยขึ้น (เดินตรง) ค้างตลอด และลากนิ้วอีกข้างบนจอกล้อง 1 ครั้งยาวช้าๆ ให้กล้องหมุนซ้าย
         สองคำสั่ง `input swipe` รันขนานกันในเชลล์เดียว (ตัวแรกพื้นหลัง & ตัวที่สองหน้าบ้าน แล้ว wait)
ระหว่างนั้นบอทจับภาพต่อเนื่อง (ไม่รอให้หมุนจบ) แล้ววัดทุกเฟรม:
  t      = วินาทีนับจากเริ่ม
  dx     = ฉากขยับแนวนอนเทียบเฟรมก่อน (px อ้างอิง; บวก = ฉากเลื่อนขวา = กล้องหันซ้าย)
  dy     = ฉากขยับแนวตั้ง (เดินไปข้างหน้าทำให้ฉากเลื่อนลง ค่านี้บอกว่าเดินจริงไหม)
  rate   = dx / เวลาจากเฟรมก่อน (px/วินาที) ถ้าหมุนสมูทค่านี้ต้องนิ่งๆ ไม่กระชาก
  rocks  = จำนวนหินที่เห็น, near = ระยะหินที่ใกล้สุดถึงเท้าตัวละคร (px), off = หินนั้นเยื้องซ้าย(-)/ขวา(+) จากกลางตัว
ดูอะไร: (1) total_dx รวมตรงกับที่ตั้ง (--turn-shift) ไหม (2) rate นิ่งไหม (3) เดินจริงไหม (near ลดลง/dy ไหล)
         (4) กล้องหมุนระหว่างที่นิ้วเดินค้างได้ไหม หรือจอยหลุด/กล้องค้างเมื่อใช้สองนิ้ว
"""


def probe_touch(dev):
    """อ่าน getevent -lp หาอุปกรณ์สัมผัส (มี ABS_MT_POSITION_X) + ช่วงพิกัด + รองรับ multi-touch (ABS_MT_SLOT) -> dict หรือ None"""
    out = dev.sh("getevent -lp", timeout=20) or ""
    blocks = re.split(r"(?m)^add device \d+:\s*", out)
    best = None
    for blk in blocks:
        if "ABS_MT_POSITION_X" not in blk:
            continue
        path = blk.splitlines()[0].strip()
        mx = re.search(r"ABS_MT_POSITION_X\s*:.*?max\s+(\d+)", blk)
        my = re.search(r"ABS_MT_POSITION_Y\s*:.*?max\s+(\d+)", blk)
        sl = re.search(r"ABS_MT_SLOT\s*:.*?max\s+(\d+)", blk)
        nm = re.search(r'name:\s*"([^"]*)"', blk)
        cand = {"dev": path, "maxx": int(mx.group(1)) if mx else 0, "maxy": int(my.group(1)) if my else 0,
                "slots": (int(sl.group(1)) + 1) if sl else 0, "name": nm.group(1) if nm else "?"}
        if best is None or cand["slots"] > best["slots"]:
            best = cand
    return best


def cmd_probe_touch(dev, a):
    r = probe_touch(dev)
    os.makedirs(DEBUG_DIR, exist_ok=True)
    H, W = a.raw_shape[0], a.raw_shape[1]
    lines = [f"จอ: {W}x{H}"]
    if r:
        lines += [f"อุปกรณ์สัมผัส: {r['dev']} ({r['name']})", f"ช่วงพิกัดสัมผัส: x 0..{r['maxx']}  y 0..{r['maxy']}",
                  f"ช่องนิ้ว (multi-touch slots): {r['slots']}  ({'รองรับหลายนิ้ว' if r['slots'] >= 2 else 'ไม่รองรับหลายนิ้ว'})",
                  f"สเกลเทียบจอ: x {r['maxx'] / max(1, W - 1):.3f}  y {r['maxy'] / max(1, H - 1):.3f}  (1.000 = พิกัดเท่าจอ)",
                  f"ตั้งค่า TOUCH_EVENT_DEVICE ปัจจุบัน: {TOUCH_EVENT_DEVICE}"]
    else:
        lines.append("ไม่พบอุปกรณ์สัมผัสจาก getevent -lp (ต้องใช้รูท / บางเครื่องไม่เปิดให้อ่าน)")
    with open(os.path.join(DEBUG_DIR, "touch_probe.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    for l in lines:
        ui(l)
    return r


def walkturn_report(dev, a, args):
    """ทดสอบเดินตรงค้างพร้อมหมุนกล้องซ้ายสมูท จับภาพต่อเนื่อง เขียนรายงานไว้ใน debug/walkturn.txt"""
    cam = Camera(dev)
    cam.load()
    TOUCH_BACKEND["camera"] = "input"
    ratio = cam.ratio or -1.6
    drag_px = args.turn_shift / ratio
    profiles = load_profiles()
    names = [args.period]
    log(f"walkturn: เดินตรง {args.walk_ms}ms + หมุนกล้องให้ฉากขยับ {args.turn_shift:+d}px ใน {args.turn_ms}ms (ลากนิ้ว {drag_px:+.0f}px, อัตรา {ratio:+.2f})")
    rec, prev, t0 = [], scene_gray(a), time.time()
    mode = getattr(args, "mode", "interleave")
    if mode == "multitouch":
        rng = probe_touch(dev)
        if not rng or rng["slots"] < 2 or not rng["maxx"]:
            ui("⚠️ เครื่องนี้ใช้หลายนิ้วด้วย sendevent ไม่ได้ (ดู test-input probe-touch) → ใช้โหมด interleave แทน")
            mode, rng = "interleave", None
        else:
            ui(f"👆👆 multitouch ผ่าน {rng['dev']} ช่วง {rng['maxx']}x{rng['maxy']}")
    else:
        rng = None
    if mode == "parallel":
        fn = lambda: dev.walk_and_turn(args.walk_ms, drag_px, args.turn_ms)
    elif mode == "multitouch":
        fn = lambda: dev.walk_and_turn_mt(args.walk_ms, drag_px, args.turn_ms, rng)
    else:
        fn = lambda: dev.walk_and_turn_interleave(args.walk_ms, drag_px, args.turn_ms)
    th = threading.Thread(target=fn, daemon=True)
    th.start()
    last_t = 0.0
    keep = []
    while True:
        alive = th.is_alive()
        fr = dev.grab()
        if fr is None:
            break
        t = time.time() - t0
        g = scene_gray(fr)
        dx, dy, _ = scene_shift(prev, g)
        prev = g
        rr, _ = find_rocks(fr, names, profiles)
        feet = fr.A("char_feet")
        near, off = None, None
        if rr:
            n0 = min(rr, key=lambda r: math.hypot(r["base"][0] - feet[0], r["base"][1] - feet[1]))
            near = math.hypot(n0["base"][0] - feet[0], n0["base"][1] - feet[1])
            off = n0["bbox"][0] + n0["bbox"][2] / 2.0 - feet[0]
        rate = dx / max(0.05, t - last_t)
        rec.append((t, dx, dy, rate, len(rr), near, off))
        last_t = t
        keep.append(fr.img)
        if not alive:
            break
        if stop_requested():
            break
    th.join(timeout=2)
    b = dev.grab()
    total = scene_shift(scene_gray(a), scene_gray(b))[0] if b is not None else float("nan")
    os.makedirs(DEBUG_DIR, exist_ok=True)
    for i in sorted({0, len(keep) // 2, len(keep) - 1}):
        if 0 <= i < len(keep):
            cv2.imwrite(os.path.join(DEBUG_DIR, f"walkturn_{i}.jpg"), keep[i])
    moving = [r for r in rec[1:] if abs(r[1]) > 1.0]
    rates = [r[3] for r in moving]
    smooth = (float(np.std(rates)) / max(1.0, abs(float(np.mean(rates))))) if len(rates) >= 3 else float("nan")
    sum_dx = sum(r[1] for r in rec[1:])
    near_list = [r[5] for r in rec if r[5] is not None]
    lines = [WALKTURN_EXPLAIN, f"โหมด: {mode}  (interleave=เดินสลับลากกล้องชิ้นเล็ก, parallel=input swipe สองคำสั่งขนานกัน, multitouch=sendevent สองนิ้วจริง)", f"ตั้งค่า: walk={args.walk_ms}ms turn={args.turn_ms}ms turn_shift={args.turn_shift:+d}px ลากนิ้ว={drag_px:+.0f}px อัตรากล้อง={ratio:+.2f} แกน={cam.axis}", "",
             "   t(s)    dx     dy   rate(px/s) rocks  near   off"]
    for r in rec:
        lines.append(f"  {r[0]:5.2f} {r[1]:+6.1f} {r[2]:+6.1f} {r[3]:+9.1f} {r[4]:5d} " + (f"{r[5]:5.0f} {r[6]:+5.0f}" if r[5] is not None else "    -     -"))
    lines += ["", f"เฟรมทั้งหมด {len(rec)} | ฉากขยับรวม (ต้นถึงปลาย) {total:+.0f}px | รวมทีละเฟรม {sum_dx:+.0f}px | เป้า {args.turn_shift:+d}px",
              f"ความสมูท (std/mean ของ rate, ยิ่งน้อยยิ่งสมูท): {smooth:.2f}",
              f"ระยะหินใกล้สุด: เริ่ม {near_list[0]:.0f} → จบ {near_list[-1]:.0f}" if len(near_list) >= 2 else "ระยะหิน: เห็นไม่พอเทียบ"]
    path = os.path.join(DEBUG_DIR, "walkturn.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    ui(f"🎥 หมุนรวม {total:+.0f}px (เป้า {args.turn_shift:+d}) | สมูท {smooth:.2f} | เฟรม {len(rec)}")
    if len(near_list) >= 2:
        ui(f"🚶 หินใกล้สุด {near_list[0]:.0f}→{near_list[-1]:.0f}px")
    ui(f"📄 รายงานสำหรับให้ Claude อ่าน: {path}")


def cmd_camera_cal(args):
    dev = Device(dry=args.dry)
    ok, who = dev.root_ok()
    log(f"รูท: {'OK' if ok else 'ไม่ใช่ -> ' + who}")
    install_stop_handlers()
    countdown(5, "สลับเข้าเกมแล้วรอ (ยืนในที่โล่ง ให้เห็นฉากไกล/ท้องฟ้า)")
    cam = Camera(dev)
    if dev.grab() is None:
        sys.exit("จับภาพไม่ได้")
    cam.calibrate()


def cmd_stop(args):
    open(STOP_FILE, "w").close()
    log(f"ส่งคำสั่งหยุดแล้ว ({STOP_FILE}) บอทที่กำลังรันจะหยุดภายในไม่กี่วินาที")


def cmd_doctor(args):
    """ตรวจทุกอย่างทีเดียว: root / tesseract / จับภาพ / อ่านเวลา-พิกัด-ชื่อ -> บอกว่าอะไรพัง"""
    log("--- ตรวจระบบ ---")
    log(f"pytesseract: {'มี' if pytesseract else 'ไม่มี  -> pip install pytesseract'}")
    tb = shutil.which("tesseract")
    log(f"tesseract โปรแกรม: {tb or 'ไม่พบ  -> pkg install tesseract (Termux) / apt install tesseract-ocr'}")
    if tb:
        try:
            v = subprocess.run([tb, "--version"], capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
            log("tesseract รุ่น: " + (v.stdout or v.stderr).decode("utf-8", "ignore").splitlines()[0])
        except Exception as e:
            log(f"tesseract รันไม่ได้: {e}")
    if args.image:
        raw = cv2.imread(args.image)
        if raw is None:
            sys.exit(f"เปิดไฟล์ภาพไม่ได้: {args.image}")
        fr = Frame(cv2.resize(raw, (REF_W, REF_H)), raw.shape[:2], True) if args.landscape else make_frame(raw)
    else:
        dev = Device(dry=args.dry)
        ok, who = dev.root_ok()
        log(f"รูท (su): {'OK' if ok else 'ไม่ใช่ -> ' + who}")
        fr = dev.grab()
        if fr is None:
            sys.exit("จับภาพไม่ได้ (screencap ผ่าน su ใช้ไม่ได้)")
        log(f"จับภาพได้ {fr.raw_shape[1]}x{fr.raw_shape[0]} -> แนวนอน {fr.w}x{fr.h}")
    os.makedirs(DEBUG_DIR, exist_ok=True)
    clk = ClockReader()
    got = clk._ocr(fr)
    log(f"นาฬิกา: อ่านได้ {[fmt_min(m) for m in got][:6]} เลย์เอาต์ที่ใช้ได้={_LAST_LAYOUT[0]}")
    log(f"พิกัด: {read_coords_once(fr)}")
    bar = read_target_bar(fr)
    log(f"แถบเป้าหมาย: ขึ้น={bar['engaged']} ชื่อ='{read_target_name(fr, bar)}'")
    for lay in ("A", "B"):
        for k in ("clock", "coords"):
            roi = fr.crop(LAYOUT_ROI[lay][k])
            if roi.size:
                cv2.imwrite(os.path.join(DEBUG_DIR, f"doctor_{k}_{lay}.png"), cv2.resize(roi, None, fx=4, fy=4))
    log(f"เซฟภาพโซนอ่านเวลา/พิกัดไว้ที่ {DEBUG_DIR}/doctor_*.png (ถ้ากรอบไม่ตรงตัวเลข ใช้ --layout A|B หรือแก้ LAYOUT_ROI)")


def main():
    ap = argparse.ArgumentParser(description="บอทวนทดสอบ: จุดมองหา -> หาหิน -> ตี -> กล่อง -> วน")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--max-rounds", type=int, default=0, help="วนกี่รอบแล้วหยุด (0 = ไม่หยุด)")
    r.add_argument("--period", choices=list(PERIODS), help="บังคับช่วงเวลา (ทดสอบ)")
    r.add_argument("--no-countdown", action="store_true")
    r.add_argument("--pos", nargs="+", help="พิกัดจริงตอนเริ่ม เช่น 6356,14178 (ใช้ซ่อมเลขที่ OCR อ่านเพี้ยน และจำไว้ใน pos_ref.json)")
    r.add_argument("--collect-delay", type=float, help="รอกี่วินาทีหลังเลือดหมดก่อนกดปุ่มมือ (ค่าเริ่ม 0)")
    r.add_argument("--pick-wait", type=float, help="กดปุ่มมือแล้วรอกี่วินาทีก่อนหา Pick All (ค่าเริ่ม 0.4)")
    r.add_argument("--scan-shift", type=int, help="ฉากเลื่อนกี่ px ต่อช่วงหมุน 60° (ค่าเริ่ม 850 มากขึ้น=หมุนมากขึ้น)")
    r.add_argument("--clock-interval", type=float, help="อ่านนาฬิกาในเกมทุกกี่วินาที (ค่าเริ่ม 3 น้อยลง=อ่านถี่ขึ้น แต่ช้าลง)")
    r.add_argument("--no-slot1", action="store_true", help="ตอนเลือดเหลือน้อยไม่ใช้การกดช่อง 1 (ใช้ปุ่มดาบตลอด)")
    r.add_argument("--no-viz", action="store_true", help="ไม่เซฟภาพ debug/live.jpg (เส้นแดง/เขียวแสดงเป้าที่ล็อก)")
    r.add_argument("--view", type=int, nargs="?", const=8765, help="เปิดเว็บดูภาพล็อกเป้าสด (พอร์ตเริ่มต้น 8765)")
    r.add_argument("--no-guard", action="store_true", help="ปิดยามเฝ้า (ไม่หยุดเองเมื่อไม่เห็นปุ่มตี/พิกัด)")
    r.add_argument("--verbose", action="store_true", help="แสดงรายละเอียดเต็มบนจอ (ปกติลงไฟล์ debug/bot.log)")
    r.add_argument("--dry", action="store_true", help="ไม่ส่งคำสั่งจริง")
    r.add_argument("--image", help="ทดสอบกับภาพนิ่ง (ภาพแนวนอนที่หมุนกลับแล้ว) ไม่ต่อเครื่อง")
    c = sub.add_parser("calibrate")
    c.add_argument("--image")
    c.add_argument("--landscape", action="store_true")
    c.add_argument("--dry", action="store_true")
    t = sub.add_parser("test-input")
    t.add_argument("what", choices=["joystick", "hold", "camera", "walkturn", "probe-touch"])
    t.add_argument("--backend", choices=["input", "sendevent"], default="input")
    t.add_argument("--walk-ms", type=int, default=4000, help="walkturn: เดินตรงค้างกี่ ms")
    t.add_argument("--turn-ms", type=int, default=3000, help="walkturn: ลากหมุนกล้องช้าๆ นานกี่ ms")
    t.add_argument("--turn-shift", type=int, default=500, help="walkturn: ให้ฉากขยับกี่ px (บวก = หมุนซ้าย, ลบ = หมุนขวา)")
    t.add_argument("--period", default="day", help="walkturn: ช่วงเวลาที่ใช้หาหิน (day/dawn/night)")
    t.add_argument("--mode", choices=["interleave", "parallel", "multitouch"], default="interleave", help="walkturn: วิธีเดินไปหมุนไป")
    t.add_argument("--ms", type=int, default=380, help="ลากนานกี่ ms (กล้อง)")
    t.add_argument("--dry", action="store_true")
    cc = sub.add_parser("camera-cal")
    cc.add_argument("--dry", action="store_true")
    sub.add_parser("stop")
    dr = sub.add_parser("doctor")
    dr.add_argument("--image")
    dr.add_argument("--landscape", action="store_true")
    dr.add_argument("--dry", action="store_true")
    for sp in (r, c, t, cc, dr):
        sp.add_argument("--layout", choices=["auto", "A", "B", "C"], default=None, help="ตำแหน่ง HUD: A=ซ้ายบน B=ขวาบน/ใต้มินิแมพ C=นาฬิกาซ้ายล่าง (ค่าเริ่มต้น auto)")
    args = ap.parse_args()
    global LAYOUT, QUIET, GUARD, SEARCH_COORD, COLLECT_DELAY, PICK_WAIT, CAM_SCAN_SHIFT, CLOCK_READ_INTERVAL, VIZ, SLOT1_AT_HP
    if getattr(args, "no_guard", False):
        GUARD = False
    if getattr(args, "collect_delay", None) is not None:
        COLLECT_DELAY = max(0.0, args.collect_delay)
    if getattr(args, "pick_wait", None) is not None:
        PICK_WAIT = max(0.05, args.pick_wait)
    if getattr(args, "no_viz", False):
        VIZ = False
    if getattr(args, "no_slot1", False):
        SLOT1_AT_HP = 0.0
    if getattr(args, "clock_interval", None) is not None:
        CLOCK_READ_INTERVAL = max(0.0, args.clock_interval)
    if getattr(args, "scan_shift", None):
        CAM_SCAN_SHIFT = max(100, args.scan_shift)
    if args.cmd != "stop":                       # ไฟล์ STOP เก่าที่ค้างอยู่ ต้องไม่ทำให้รันรอบใหม่หยุดทันที
        try:
            os.remove(STOP_FILE)
        except OSError:
            pass
    if getattr(args, "layout", None):
        LAYOUT = args.layout
    if args.cmd in ("run", "doctor"):
        load_pos_ref()
        if getattr(args, "pos", None):
            try:
                pos = [int(v) for v in "".join(args.pos).replace(" ", "").split(",") if v][:2]
                set_coord_ref(pos)
                save_pos_ref()
                if SEARCH_COORD is None:
                    SEARCH_COORD = tuple(pos)
            except Exception:
                sys.exit("--pos ต้องเป็นรูปแบบ X,Y เช่น --pos 6356,14178")
    if args.cmd == "run":
        QUIET = not args.verbose
    if args.cmd == "stop":
        cmd_stop(args)
        return
    if args.cmd == "doctor":
        cmd_doctor(args)
        return
    if args.cmd == "camera-cal":
        try:
            cmd_camera_cal(args)
        except Stop as e:
            log(f"[หยุด] {e}")
        return
    if args.cmd == "calibrate":
        cmd_calibrate(args)
        return
    if args.cmd == "test-input":
        try:
            cmd_test_input(args)
        except Stop as e:
            log(f"[หยุด] {e}")
        return
    if args.image:
        raw = cv2.imread(args.image)
        if raw is None:
            sys.exit(f"เปิดไฟล์ภาพไม่ได้: {args.image}")
        dev = ImageDevice(Frame(cv2.resize(raw, (REF_W, REF_H)), raw.shape[:2], True))
    else:
        dev = Device(dry=args.dry)
        ok, who = dev.root_ok()
        log(f"รูท: {'OK' if ok else 'ไม่ใช่รูท -> ' + who}")
    if not HAS_TESS:
        log("เตือน: ไม่พบ pytesseract/tesseract -> อ่านชื่อแร่/นาฬิกา/พิกัดไม่ได้ (บอทจะเดินตามพิกัดไม่ได้)")
    profiles = load_profiles()
    bot = RockLoop(dev, profiles, args.period)
    _to_file("", "=" * 20 + " เริ่มรัน " + "=" * 20)
    install_stop_handlers()
    if getattr(args, "view", None):
        start_viewer(args.view)
    try:
        if not (args.no_countdown or args.image):
            countdown(COUNTDOWN_SEC, "สลับเข้าเกม Utopia: Origin ได้เลย!")
        for again in range(4):
            try:
                bot.run(args.max_rounds)
                break
            except Stop as e:
                if again >= 3 or any(k in str(e) for k in SAFE_STOPS) or not bot.false_alarm(str(e)):
                    raise
                save_event("false_alarm", getattr(dev, "last", None))
                ui(f"🔁 จะหยุดเพราะ '{e}' แต่ดูซ้ำแล้วปกติดี → ทำต่อ ไม่ออกจากเกม")
                bot._fighting = bot._eating = False
                bot._eat_fail = bot._noopen_n = bot._nosword = 0
    except Stop as e:
        ui(f"⏹ หยุด: {e}")
        if not any(k in str(e) for k in SAFE_STOPS):             # หยุดเพราะมีปัญหา: ออกจากหน้าเกมให้ด้วย
            save_event("problem", getattr(dev, "last", None))
            bot.press_home("บอทหยุดเพราะมีปัญหา")
        elif "ผู้ใช้สั่งหยุด" not in str(e) and not args.image and not getattr(bot, "_homed", False):
            save_event("problem", getattr(dev, "last", None))
            try:
                bot.stand_guard()
            except Stop as e2:
                ui(f"⏹ เลิกเฝ้า: {e2}")
    except KeyboardInterrupt:
        ui("⏹ หยุด (Ctrl+C)")
    try:                                                     # หยุดกลางการลากจอย = นิ้วค้าง ตัวละครวิ่งเองไม่หยุด (27 ธ.ค. 00:19 วิ่งลงทะเล)
        if not args.image and not getattr(bot, "_homed", False) and sword_present(dev.last)[0]:
            x, y = dev.last.to_touch(*dev.last.A("joy_center"))
            dev.sh(f"input tap {x} {y}", timeout=6)
    except (Exception, Stop) as e:                           # noqa
        log(f"[หยุด] ปล่อยจอยไม่สำเร็จ: {e}")
    QUIET = False
    save_pos_ref()
    ui(f"📊 ตี {bot.stats['ตีสำเร็จ']} │ เก็บ {bot.stats['เก็บ']} │ บ้าน {bot.stats['กลับบ้านสำเร็จ']} │ รอบ {bot.stats['รอบ']}")
    ui("📄 รายละเอียด: debug/bot.log")


if __name__ == "__main__":
    main()
