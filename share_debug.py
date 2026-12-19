#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
share_debug.py - ส่งล็อก/ภาพดีบักของบอทขึ้น GitHub สาขา debug-logs ให้ Claude อ่านได้

ไม่ยุ่งกับไฟล์ในโฟลเดอร์บอท (ใช้ repo แยกที่ ~/.debug_share) และไม่แตะสาขา main

ใช้:
  python share_debug.py            # ส่งครั้งเดียว
  python share_debug.py --watch    # ส่งทุก 60 วินาทีขณะบอทรัน (เปิดอีกหน้าต่าง Termux) กด Ctrl+C หยุด
  python share_debug.py --watch --every 30

ส่งอะไรบ้าง: ภาพจอล่าสุด 40 ภาพ (โฟลเดอร์ snaps/ แคปทุก 2 วินาที ปรับด้วย --snap-every 1), debug/bot.log (ท้ายไฟล์), debug/time_log.csv, debug/fail_*.png, debug/live.jpg, debug/calibrate.png
ต้อง push ขึ้น GitHub ได้จากเครื่องนี้ (ตั้ง token ไว้แล้ว เช่น git config credential.helper store)
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
DEBUG = os.path.join(BASE, "debug")
WORK = os.path.join(os.path.expanduser("~"), ".debug_share")
BRANCH = "debug-logs"
LOG_TAIL = 3000
CSV_TAIL = 500
RING = 40                                   # เก็บภาพจอล่าสุดกี่ภาพ (แคปทุก --snap-every วินาที)
SNAP_WIDTH = 540
RING_DIR = os.path.join(DEBUG, "snaps")
IMAGES = ["live.jpg", "calibrate.png", "fail_frame.png", "fail_clock_A.png", "fail_coords_A.png",
          "fail_clock_B.png", "fail_coords_B.png"]


def sh(args, cwd=None, check=True):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(args)}\n{r.stderr.strip() or r.stdout.strip()}")
    return r


def tail(path, n):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return "".join(f.readlines()[-n:])


def origin_url():
    return sh(["git", "remote", "get-url", "origin"], cwd=BASE).stdout.strip()


def prepare():
    if not os.path.isdir(os.path.join(WORK, ".git")):
        os.makedirs(WORK, exist_ok=True)
        sh(["git", "init", "-q"], cwd=WORK)
        sh(["git", "remote", "add", "origin", origin_url()], cwd=WORK)
        sh(["git", "checkout", "-q", "-b", BRANCH], cwd=WORK)
        sh(["git", "config", "user.name", "bot-debug"], cwd=WORK)
        sh(["git", "config", "user.email", "bot-debug@example.com"], cwd=WORK)
    else:
        sh(["git", "remote", "set-url", "origin", origin_url()], cwd=WORK)


def snap():
    """แคปภาพจอเกมเก็บไว้ที่ debug/snaps/HHMMSS.jpg (เก็บล่าสุด RING ภาพ) ใช้ su แบบเดียวกับบอท"""
    try:
        import cv2
        import numpy as np
    except Exception:
        return False
    data = b""
    for prefix in (["su", "-c"], ["sh", "-c"]):
        try:
            r = subprocess.run(prefix + ["screencap -p"], capture_output=True, timeout=20)
        except Exception:
            continue
        if len(r.stdout) > 2000:
            data = r.stdout
            break
    if not data:
        return False
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return False
    h, w = img.shape[:2]
    if w > SNAP_WIDTH:
        img = cv2.resize(img, (SNAP_WIDTH, int(h * SNAP_WIDTH / w)), interpolation=cv2.INTER_AREA)
    os.makedirs(RING_DIR, exist_ok=True)
    cv2.imwrite(os.path.join(RING_DIR, time.strftime("%d_%H%M%S") + ".jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 55])
    old = sorted(glob.glob(os.path.join(RING_DIR, "*.jpg")), key=os.path.getmtime)[:-RING]   # ลบตามเวลาไฟล์ (ไม่ใช่ตามชื่อ ไม่งั้นภาพเก่าข้ามคืนค้าง)
    for f in old:
        try:
            os.remove(f)
        except OSError:
            pass
    return True


def snap_loop(every):
    """เธรดแคปจอต่อเนื่องทุก every วินาที (รันคู่กับการส่งขึ้น GitHub)"""
    import threading

    def run():
        while True:
            t0 = time.time()
            try:
                snap()
            except Exception:
                pass
            time.sleep(max(0.2, every - (time.time() - t0)))
    threading.Thread(target=run, daemon=True).start()


def collect():
    n = 0
    for old in glob.glob(os.path.join(WORK, "*")):
        if os.path.isfile(old):
            os.remove(old)
    shutil.rmtree(os.path.join(WORK, "snaps"), ignore_errors=True)
    ring = sorted(glob.glob(os.path.join(RING_DIR, "*.jpg")), key=os.path.getmtime)[-RING:]
    if ring:
        os.makedirs(os.path.join(WORK, "snaps"), exist_ok=True)
        for f in ring:
            shutil.copy2(f, os.path.join(WORK, "snaps", os.path.basename(f)))
        n += len(ring)
    shutil.rmtree(os.path.join(WORK, "events"), ignore_errors=True)
    ev = sorted(glob.glob(os.path.join(DEBUG, "events", "*.jpg")), key=os.path.getmtime)[-30:]
    if ev:
        os.makedirs(os.path.join(WORK, "events"), exist_ok=True)
        for f in ev:
            shutil.copy2(f, os.path.join(WORK, "events", os.path.basename(f)))
        n += len(ev)
    log = os.path.join(DEBUG, "bot.log")
    if os.path.exists(log):
        with open(os.path.join(WORK, "bot.log"), "w", encoding="utf-8") as f:
            f.write(tail(log, LOG_TAIL))
        n += 1
    csv = os.path.join(DEBUG, "time_log.csv")
    if os.path.exists(csv):
        with open(os.path.join(WORK, "time_log.csv"), "w", encoding="utf-8") as f:
            f.write(tail(csv, CSV_TAIL))
        n += 1
    for name in IMAGES:
        p = os.path.join(DEBUG, name)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(WORK, name))
            n += 1
    with open(os.path.join(WORK, "SENT_AT.txt"), "w", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n")
    return n


def push_once(take_snap=True):
    prepare()
    if take_snap:
        snap()
    n = collect()
    if n == 0:
        print("⚠️ ไม่เจอไฟล์ในโฟลเดอร์ debug/ (บอทยังไม่เคยรัน?)")
        return False
    sh(["git", "add", "-A"], cwd=WORK)
    sh(["git", "commit", "-q", "--amend", "-m", "debug " + time.strftime("%H:%M:%S")], cwd=WORK, check=False)
    if sh(["git", "rev-parse", "-q", "--verify", "HEAD"], cwd=WORK, check=False).returncode != 0:
        sh(["git", "commit", "-q", "-m", "debug " + time.strftime("%H:%M:%S")], cwd=WORK)
    r = sh(["git", "push", "-q", "-f", "origin", f"HEAD:{BRANCH}"], cwd=WORK, check=False)
    if r.returncode != 0:
        print("⛔ push ไม่สำเร็จ (ยังไม่ได้ตั้ง token GitHub?):")
        print(r.stderr.strip())
        return False
    print(f"✅ ส่งแล้ว {n} ไฟล์ -> สาขา {BRANCH} ({time.strftime('%H:%M:%S')})")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", action="store_true", help="ส่งซ้ำเรื่อยๆ")
    ap.add_argument("--every", type=int, default=60, help="ส่งขึ้น GitHub ทุกกี่วินาที (ใช้กับ --watch)")
    ap.add_argument("--snap-every", type=float, default=2.0, help="แคปจอทุกกี่วินาที (ใช้กับ --watch) ใส่ 1 = ทุกวินาที")
    a = ap.parse_args()
    if not a.watch:
        sys.exit(0 if push_once() else 1)
    snap_loop(max(0.5, a.snap_every))
    print(f"แคปจอทุก {a.snap_every:g} วินาที เก็บ {RING} ภาพล่าสุด / ส่งขึ้น GitHub ทุก {a.every} วินาที กด Ctrl+C เพื่อหยุด")
    fails = 0
    while True:
        try:
            ok = push_once(take_snap=False)
        except Exception as e:
            print("⛔", e)
            ok = False
        fails = 0 if ok else fails + 1
        if fails >= 3:
            print("ส่งไม่สำเร็จ 3 ครั้งติด หยุด")
            sys.exit(1)
        try:
            time.sleep(max(10, a.every))
        except KeyboardInterrupt:
            print("หยุดแล้ว")
            return


if __name__ == "__main__":
    main()
