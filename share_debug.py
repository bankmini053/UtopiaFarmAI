#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
share_debug.py - ส่งล็อก/ภาพดีบักของบอทขึ้น GitHub สาขา debug-logs ให้ Claude อ่านได้

ไม่ยุ่งกับไฟล์ในโฟลเดอร์บอท (ใช้ repo แยกที่ ~/.debug_share) และไม่แตะสาขา main

ใช้:
  python share_debug.py            # ส่งครั้งเดียว
  python share_debug.py --watch    # ส่งทุก 60 วินาทีขณะบอทรัน (เปิดอีกหน้าต่าง Termux) กด Ctrl+C หยุด
  python share_debug.py --watch --every 30
  python share_debug.py --record   # บันทึกทั้งเซสชัน: แคปจอทุก 1 วินาทีตั้งแต่สั่งรันจนกด Ctrl+C แล้วส่งขึ้นสาขา debug-rec ทีละนิด ให้ Claude อ่านย้อนหลังทีหลังได้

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
REC_WORK = os.path.join(os.path.expanduser("~"), ".debug_rec")   # repo แยกสำหรับโหมดบันทึกทั้งเซสชัน
REC_BRANCH = "debug-rec"
REC_WIDTH = 360                             # ภาพเล็ก (~8KB) เพื่อเก็บได้เป็นพันภาพ
REC_QUALITY = 45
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


def grab_png():
    for prefix in (["su", "-c"], ["sh", "-c"]):
        try:
            r = subprocess.run(prefix + ["screencap -p"], capture_output=True, timeout=20)
        except Exception:
            continue
        if len(r.stdout) > 2000:
            return r.stdout
    return b""


def rec_frame(dest):
    """แคปจอ 1 ภาพ -> dest/HHMMSS.jpg (ชื่อซ้ำในวินาทีเดียวกันจะทับ)"""
    try:
        import cv2
        import numpy as np
    except Exception:
        return False
    data = grab_png()
    if not data:
        return False
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return False
    h, w = img.shape[:2]
    if w > REC_WIDTH:
        img = cv2.resize(img, (REC_WIDTH, int(h * REC_WIDTH / w)), interpolation=cv2.INTER_AREA)
    cv2.imwrite(os.path.join(dest, time.strftime("%H%M%S") + ".jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, REC_QUALITY])
    return True


def record_mode(every, push_every, max_min):
    """บันทึกทั้งเซสชัน: เริ่มใหม่ทุกครั้งที่สั่ง (ล้างของเก่า) แล้วส่งขึ้น debug-rec ทีละนิด (ไม่ force หลังครั้งแรก)"""
    import threading
    shutil.rmtree(REC_WORK, ignore_errors=True)
    os.makedirs(os.path.join(REC_WORK, "frames"), exist_ok=True)
    sh(["git", "init", "-q"], cwd=REC_WORK)
    sh(["git", "remote", "add", "origin", origin_url()], cwd=REC_WORK)
    sh(["git", "checkout", "-q", "-b", REC_BRANCH], cwd=REC_WORK)
    sh(["git", "config", "user.name", "bot-debug"], cwd=REC_WORK)
    sh(["git", "config", "user.email", "bot-debug@example.com"], cwd=REC_WORK)
    frames = os.path.join(REC_WORK, "frames")
    t_start = time.time()
    stop = threading.Event()

    def cap():
        while not stop.is_set():
            t0 = time.time()
            try:
                rec_frame(frames)
            except Exception:
                pass
            if max_min and time.time() - t_start > max_min * 60:
                print(f"ครบ {max_min} นาที หยุดบันทึก (ตั้งได้ด้วย --max-min)")
                stop.set()
                return
            stop.wait(max(0.1, every - (time.time() - t0)))
    threading.Thread(target=cap, daemon=True).start()
    print(f"เริ่มบันทึก: แคปจอทุก {every:g} วินาที ส่งขึ้นสาขา {REC_BRANCH} ทุก {push_every} วินาที (สูงสุด {max_min} นาที) กด Ctrl+C เพื่อจบ")
    first, fails = True, 0
    log_path = os.path.join(DEBUG, "bot.log")
    log_pos = os.path.getsize(log_path) if os.path.exists(log_path) else 0
    seen_start = False

    def bot_finished():
        """บอทเริ่มแล้ว (มีบรรทัด 'เริ่มรัน' ใหม่) แล้วจบ (มีบรรทัด 'รายละเอียด: debug/bot.log' ที่บอทพิมพ์ตอนปิด) -> True"""
        nonlocal log_pos, seen_start
        try:
            if not os.path.exists(log_path):
                return False
            if os.path.getsize(log_path) < log_pos:
                log_pos = 0
            with open(log_path, "rb") as f:
                f.seek(log_pos)
                new = f.read().decode("utf-8", errors="replace")
                log_pos = f.tell()
        except Exception:
            return False
        if "เริ่มรัน" in new:
            seen_start = True
        return seen_start and "รายละเอียด: debug/bot.log" in new

    def push():
        nonlocal first
        log = os.path.join(DEBUG, "bot.log")
        if os.path.exists(log):
            with open(os.path.join(REC_WORK, "bot.log"), "w", encoding="utf-8") as f:
                f.write(tail(log, 6000))
        shutil.rmtree(os.path.join(REC_WORK, "events"), ignore_errors=True)
        ev = glob.glob(os.path.join(DEBUG, "events", "*.jpg"))
        if ev:
            os.makedirs(os.path.join(REC_WORK, "events"), exist_ok=True)
            for f in ev:
                shutil.copy2(f, os.path.join(REC_WORK, "events", os.path.basename(f)))
        with open(os.path.join(REC_WORK, "SENT_AT.txt"), "w", encoding="utf-8") as f:
            f.write(f"start {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t_start))}\nsent {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        sh(["git", "add", "-A"], cwd=REC_WORK)
        sh(["git", "commit", "-q", "-m", "rec " + time.strftime("%H:%M:%S")], cwd=REC_WORK, check=False)
        args = ["git", "push", "-q"] + (["-f"] if first else []) + ["origin", f"HEAD:{REC_BRANCH}"]
        r = sh(args, cwd=REC_WORK, check=False)
        if r.returncode != 0:
            print("⛔ push ไม่สำเร็จ:", r.stderr.strip()[:200])
            return False
        first = False
        n = len(glob.glob(os.path.join(frames, "*.jpg")))
        print(f"✅ ส่งแล้ว รวม {n} ภาพ ({time.strftime('%H:%M:%S')})")
        return True

    try:
        while not stop.is_set():
            t_wait = time.time() + max(10, push_every)
            finished = False
            while time.time() < t_wait and not stop.is_set():
                stop.wait(3)
                if bot_finished():
                    finished = True
                    break
            if finished:
                print("บอทจบแล้ว หยุดบันทึกอัตโนมัติ")
                time.sleep(3)
                break
            ok = push()
            fails = 0 if ok else fails + 1
            if fails >= 3:
                print("ส่งไม่สำเร็จ 3 ครั้งติด หยุด")
                break
    except KeyboardInterrupt:
        pass
    stop.set()
    time.sleep(1.0)
    push()
    print("จบการบันทึกแล้ว บอก Claude ว่า 'ดูที่บันทึก' ได้เลย")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", action="store_true", help="ส่งซ้ำเรื่อยๆ")
    ap.add_argument("--every", type=int, default=60, help="ส่งขึ้น GitHub ทุกกี่วินาที (ใช้กับ --watch)")
    ap.add_argument("--snap-every", type=float, default=2.0, help="แคปจอทุกกี่วินาที (ใช้กับ --watch) ใส่ 1 = ทุกวินาที")
    ap.add_argument("--record", action="store_true", help="บันทึกทั้งเซสชัน (แคปจอทุก --snap-every วินาที ค่าเริ่ม 1 ส่งขึ้นสาขา debug-rec)")
    ap.add_argument("--max-min", type=int, default=30, help="บันทึกสูงสุดกี่นาที (ใช้กับ --record) กันไฟล์บวม")
    a = ap.parse_args()
    if a.record:
        record_mode(1.0 if a.snap_every == 2.0 else max(0.5, a.snap_every), max(10, a.every), a.max_min)
        return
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
