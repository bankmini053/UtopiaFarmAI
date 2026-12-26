#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ctl.py - ตัวคุมบอททุกตัวบนมือถือ (Termux) + ช่องทางให้ Claude สั่งงานผ่าน GitHub

ใช้เอง (พิมพ์ในเทอร์มินัล):
  python ctl.py menu                  เมนูเลือกรัน/หยุดบอท (หลังติดตั้งแล้วพิมพ์แค่:  bots)
  python ctl.py start iron            รันบอทแร่เหล็ก        (iron_ore.py run)
  python ctl.py start mine            รันบอทขุดแร่รุ่นเดิม ไม่จำจุด (rock_loop.py run)
  python ctl.py start tree            รันบอทตัดไม้ Apple Tree (tree_loop.py run)
  python ctl.py start fish            รันบอทตกปลา           (boyfp.py)
  python ctl.py start radar           รันเรดาร์มอนสเตอร์ 1 ครั้ง
  python ctl.py start rec             เริ่มบันทึกเซสชัน (share_debug.py --record)
  python ctl.py stop [mine|fish|rec|all]
  python ctl.py status
  python ctl.py update                git pull โค้ดล่าสุด

ให้ Claude สั่งงาน:
  python ctl.py agent                 เปิดค้างไว้ (แนะนำใน tmux: พิมพ์  bots-agent)
  ตัวนี้ดึงคำสั่งจากสาขา ctl-cmd ใน GitHub ทุก ~6 วินาที แล้วส่งสถานะ/ล็อก/ภาพจอขึ้นสาขา ctl-status
  ความปลอดภัย: สั่งได้เฉพาะรายการที่กำหนดไว้ด้านล่าง (start/stop/status/update + ตัวเลือกที่อนุญาต)
  ไม่มีการรันคำสั่งเชลล์อิสระ ไม่ว่าไฟล์คำสั่งจะเขียนว่าอะไร

ไฟล์คำสั่ง (cmd.json ในสาขา ctl-cmd):
  {"id": 7, "action": "start", "bot": "mine", "args": ["--pos", "6310,14142"]}
"""
import argparse
import glob
import json
import os
import re
import signal
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
PY = sys.executable or "python"
STATE_FILE = os.path.join(HOME, ".ctl_state.json")
WORK = os.path.join(HOME, ".ctl_work")
OUT_DIR = os.path.join(HOME, ".ctl_run")
CMD_BRANCH = "ctl-cmd"
ST_BRANCH = "ctl-status"
POLL = 6.0
PUSH_BUSY = 20.0
PUSH_IDLE = 60.0
LOG_LINES = 45

# ชื่อบอท -> คำสั่ง, ไฟล์ล็อก, กลุ่มที่ห้ามรันพร้อมกัน (ใช้จอ/ปุ่มเดียวกัน), ตัวเลือกที่อนุญาต
NUM = r"\d{1,5}(\.\d{1,3})?"
BOTS = {
    "mine": {
        "cmd": [PY, "rock_loop.py", "run", "--no-countdown"],
        "log": os.path.join("debug", "bot.log"),
        "group": "game",
        "soft_stop": [PY, "rock_loop.py", "stop"],
        "allowed": {"--max-rounds": r"\d{1,4}", "--pos": r"\d{3,6},\d{3,6}", "--period": r"day|dawn|night",
                    "--collect-delay": NUM, "--pick-wait": NUM, "--no-slot1": None, "--dry": None},
    },
    "tree": {
        "cmd": [PY, "tree_loop.py", "run", "--no-countdown"],
        "log": os.path.join("debug", "bot.log"),
        "group": "game",
        "soft_stop": [PY, "tree_loop.py", "stop"],
        "allowed": {"--max-rounds": r"\d{1,4}", "--pos": r"\d{3,6},\d{3,6}", "--period": r"day|dawn|night",
                    "--collect-delay": NUM, "--pick-wait": NUM, "--no-slot1": None, "--dry": None},
    },
    "iron": {                                                # บอทแร่เหล็ก: ระบบขุดแร่กลาง (rock_loop.py) + จำจุดแร่เหล็ก
        "cmd": [PY, "iron_ore.py", "run", "--no-countdown"],
        "log": os.path.join("debug", "bot.log"),
        "group": "game",
        "soft_stop": [PY, "rock_loop.py", "stop"],
        "allowed": {"--max-rounds": r"\d{1,4}", "--pos": r"\d{3,6},\d{3,6}", "--period": r"day|dawn|night",
                    "--collect-delay": NUM, "--pick-wait": NUM, "--no-slot1": None, "--dry": None},
    },
    "fish": {
        "cmd": [PY, "boyfp.py"],
        "log": "boyfp.log",
        "group": "game",
        "allowed": {"--countdown": r"\d{1,3}"},          # boyfp.py <วินาทีนับถอยหลัง>
    },
    "radar": {
        "cmd": [PY, "monster_radar.py"],
        "log": None,
        "group": "game",
        "allowed": {},
    },
    "crystal": {                                             # บอทแร่คริสตัล: เลี่ยงมอน โดนตีเดินหนีก่อน
        "cmd": [PY, "crystal_ore.py", "run", "--no-countdown"],
        "log": os.path.join("debug", "bot.log"),
        "group": "game",
        "soft_stop": [PY, "rock_loop.py", "stop"],
        "allowed": {"--max-rounds": r"\d{1,4}", "--pos": r"\d{3,6},\d{3,6}"},
    },
    "watch": {                                               # ยืนดูอย่างเดียว จับภาพครบวันในเกม ไม่เดิน ไม่ตี
        "cmd": [PY, "watch.py", "run"],
        "log": os.path.join("debug", "bot.log"),
        "group": "game",
        "soft_stop": [PY, "watch.py", "stop"],
        "allowed": {"--min": r"\d{1,3}", "--turn": r"[0-3]", "--rounds": None},
    },
    "enter": {                                               # เปิดเกมและกดเข้าจนเห็นตัวละคร แล้วจบ
        "cmd": [PY, "enter.py", "run"],
        "log": os.path.join("debug", "bot.log"),
        "group": "game",
        "soft_stop": [PY, "enter.py", "stop"],
        "allowed": {},
    },
    "warp": {                                                # กดหินวาร์ปกลับบ้านครั้งเดียวแล้วจบ
        "cmd": [PY, "warp.py", "run"],
        "log": os.path.join("debug", "bot.log"),
        "group": "game",
        "soft_stop": [PY, "warp.py", "stop"],
        "allowed": {},
    },
    "rec": {
        "cmd": [PY, "share_debug.py", "--record"],
        "log": None,
        "group": "rec",
        "allowed": {"--max-min": r"\d{1,3}"},
    },
}
EXCLUSIVE = "game"
ACTIONS = ("start", "stop", "status", "update", "home")      # home = ฉุกเฉิน: หยุดบอทเกม + กดปุ่มโฮมของเครื่อง


# ------------------------------------------------------------------ เครื่องมือ
def sh(args, cwd=None, check=False, timeout=120):
    try:
        r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except Exception as e:                                   # noqa
        class R:                                             # noqa
            returncode, stdout, stderr = 1, "", str(e)
        r = R()
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(args)}\n{(r.stderr or r.stdout).strip()}")
    return r


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def say(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"last_id": None, "procs": {}, "last_result": ""}


def save_state(st):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(tmp, STATE_FILE)


def alive(pid):
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError, TypeError):
        return False
    try:                                                     # zombie ไม่นับ
        with open(f"/proc/{int(pid)}/stat", "r") as f:
            if f.read().split(")")[-1].split()[0] == "Z":
                return False
    except Exception:
        pass
    return True


def running(st=None):
    st = st or load_state()
    return {b: p["pid"] for b, p in st.get("procs", {}).items() if alive(p.get("pid"))}


# ------------------------------------------------------------------ ตรวจตัวเลือก (กันสั่งอะไรแปลกๆ)
def validate_args(bot, args):
    allowed = BOTS[bot]["allowed"]
    if not isinstance(args, list) or len(args) > 12:
        raise ValueError("args ต้องเป็นลิสต์สั้นๆ")
    out, i = [], 0
    while i < len(args):
        a = str(args[i])
        if a not in allowed:
            raise ValueError(f"ตัวเลือก {a!r} ไม่อยู่ในรายการที่อนุญาตของ {bot}")
        pat = allowed[a]
        if pat is None:
            out.append(a)
            i += 1
            continue
        if i + 1 >= len(args) or not re.fullmatch(pat, str(args[i + 1])):
            raise ValueError(f"ค่าของ {a} ไม่ถูกต้อง")
        out += [a, str(args[i + 1])]
        i += 2
    return out


def build_cmd(bot, args):
    cmd = list(BOTS[bot]["cmd"])
    args = validate_args(bot, args)
    if bot == "fish":
        if "--countdown" in args:
            cmd.append(args[args.index("--countdown") + 1])
        else:
            cmd.append("5")
        return cmd
    return cmd + args


# ------------------------------------------------------------------ สั่งงาน
def do_start(bot, args=None):
    if bot not in BOTS:
        return f"ไม่มีบอทชื่อ {bot}"
    st = load_state()
    run = running(st)
    if bot in run:
        return f"{bot} รันอยู่แล้ว (pid {run[bot]})"
    grp = BOTS[bot]["group"]
    if grp == EXCLUSIVE:
        for b in run:
            if BOTS[b]["group"] == EXCLUSIVE:
                return f"ไม่เริ่ม: {b} กำลังรันอยู่ (บอทที่ใช้จอเดียวกันรันพร้อมกันไม่ได้) สั่ง stop {b} ก่อน"
    try:
        cmd = build_cmd(bot, args or [])
    except ValueError as e:
        return f"ปฏิเสธ: {e}"
    script = os.path.join(BASE, cmd[1])
    if not os.path.isfile(script):
        return f"ไม่พบไฟล์ {cmd[1]}"
    os.makedirs(OUT_DIR, exist_ok=True)
    out = open(os.path.join(OUT_DIR, f"{bot}.out"), "ab")
    out.write(f"\n===== {now()} start {' '.join(cmd[1:])} =====\n".encode("utf-8"))
    p = subprocess.Popen(cmd, cwd=BASE, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         start_new_session=True)
    st.setdefault("procs", {})[bot] = {"pid": p.pid, "t": time.time(), "args": args or []}
    save_state(st)
    time.sleep(1.5)
    if p.poll() is not None:
        return f"{bot} เริ่มแล้วดับทันที (exit {p.returncode}) ดูล็อก {OUT_DIR}/{bot}.out"
    return f"เริ่ม {bot} แล้ว (pid {p.pid}) {' '.join(args or [])}".strip()


def do_stop(bot):
    st = load_state()
    run = running(st)
    targets = list(run) if bot in ("all", None, "") else [bot]
    if bot not in ("all", None, "") and bot not in BOTS:
        return f"ไม่มีบอทชื่อ {bot}"
    msgs = []
    for b in targets:
        pid = run.get(b)
        if not pid:
            msgs.append(f"{b} ไม่ได้รันอยู่")
            continue
        soft = BOTS[b].get("soft_stop")
        if soft:
            sh(soft, cwd=BASE, timeout=20)                   # ให้บอทหยุดเองตามไฟล์ STOP ก่อน
            for _ in range(15):
                if not alive(pid):
                    break
                time.sleep(1)
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
            if not alive(pid):
                break
            try:
                os.killpg(os.getpgid(pid), sig)
            except Exception:
                try:
                    os.kill(pid, sig)
                except Exception:
                    pass
            for _ in range(6):
                if not alive(pid):
                    break
                time.sleep(0.5)
        msgs.append(f"หยุด {b} แล้ว" if not alive(pid) else f"หยุด {b} ไม่สำเร็จ (pid {pid})")
        st["procs"].pop(b, None)
    save_state(st)
    return "; ".join(msgs) or "ไม่มีอะไรรันอยู่"


def do_home():
    """ฉุกเฉิน: กดปุ่มโฮมของเครื่องก่อน (ออกจากเกมทันที) แล้วหยุดบอทเกมที่รันอยู่ (ตัวบันทึกภาพไม่หยุด)"""
    done = False
    for prefix in (["su", "-c"], ["sh", "-c"]):
        if sh(prefix + ["input keyevent 3"], timeout=15).returncode == 0:
            done = True
            break
    msgs = [do_stop(b) for b in list(running()) if BOTS[b]["group"] == EXCLUSIVE]
    return "; ".join((["กดปุ่มโฮมแล้ว"] if done else ["กดปุ่มโฮมไม่สำเร็จ"]) + msgs)


def head():
    r = sh(["git", "log", "-1", "--format=%h %s"], cwd=BASE)
    return (r.stdout or "").strip()[:80]


def do_update(force=False):
    run = running()
    game = [b for b in run if BOTS[b]["group"] == EXCLUSIVE]
    if game and not force:
        return f"ไม่อัปเดต: {game[0]} กำลังรันอยู่ (stop ก่อน หรือใส่ --force)"
    before = head()
    sh(["git", "stash", "-q"], cwd=BASE)
    r = sh(["git", "pull", "-q", "--ff-only"], cwd=BASE, timeout=180)
    after = head()
    if r.returncode != 0:
        return f"git pull ไม่สำเร็จ: {(r.stderr or r.stdout).strip()[:200]}"
    return f"อัปเดตแล้ว: {before} -> {after}" if before != after else f"ล่าสุดอยู่แล้ว ({after})"


def run_action(cmd):
    """-> ข้อความผลลัพธ์ (ไม่โยน exception)"""
    try:
        act = cmd.get("action")
        if act not in ACTIONS:
            return f"ปฏิเสธ: action {act!r} ไม่อยู่ในรายการ {ACTIONS}"
        if act == "start":
            return do_start(str(cmd.get("bot", "")), cmd.get("args") or [])
        if act == "stop":
            return do_stop(str(cmd.get("bot") or "all"))
        if act == "home":
            return do_home()
        if act == "update":
            return do_update("--force" in (cmd.get("args") or []))
        return "ok"
    except Exception as e:                                   # noqa
        return f"ผิดพลาด: {e}"


# ------------------------------------------------------------------ สถานะ + ล็อก + ภาพจอ
def tail(path, n):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-n:])
    except Exception:
        return ""


def screenshot(path, width=540):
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
    if w > width:
        img = cv2.resize(img, (width, int(h * width / w)), interpolation=cv2.INTER_AREA)
    cv2.imwrite(path, img, [cv2.IMWRITE_JPEG_QUALITY, 55])
    return True


def status_dict(st, last_cmd=None, result=""):
    run = running(st)
    bots = {}
    for b, pid in run.items():
        p = st["procs"][b]
        bots[b] = {"pid": pid, "up_s": int(time.time() - p.get("t", time.time())), "args": p.get("args", [])}
    return {"time": now(), "git": head(), "running": bots, "last_cmd": last_cmd, "last_result": result,
            "agent_pid": os.getpid()}


def work_prepare():
    origin = sh(["git", "remote", "get-url", "origin"], cwd=BASE).stdout.strip()
    if not os.path.isdir(os.path.join(WORK, ".git")):
        os.makedirs(WORK, exist_ok=True)
        sh(["git", "init", "-q"], cwd=WORK)
        sh(["git", "remote", "add", "origin", origin], cwd=WORK)
        sh(["git", "checkout", "-q", "-b", ST_BRANCH], cwd=WORK)
        sh(["git", "config", "user.name", "bot-ctl"], cwd=WORK)
        sh(["git", "config", "user.email", "bot-ctl@example.com"], cwd=WORK)
    else:
        sh(["git", "remote", "set-url", "origin", origin], cwd=WORK)


def push_status(st, last_cmd=None, result="", shot=True):
    """เขียน status.json + ล็อกท้ายไฟล์ + ภาพจอ แล้ว force-push คอมมิตเดียวขึ้น ctl-status (ไม่สะสมประวัติ)"""
    try:
        work_prepare()
        d = status_dict(st, last_cmd, result)
        with open(os.path.join(WORK, "status.json"), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        run = running(st)
        for b in list(run) or []:
            lg = BOTS[b].get("log")
            if lg:
                with open(os.path.join(WORK, f"{b}.log.txt"), "w", encoding="utf-8") as f:
                    f.write(tail(os.path.join(BASE, lg), LOG_LINES))
            with open(os.path.join(WORK, f"{b}.out.txt"), "w", encoding="utf-8") as f:
                f.write(tail(os.path.join(OUT_DIR, f"{b}.out"), 25))
        if shot:
            screenshot(os.path.join(WORK, "screen.jpg"))
        sh(["git", "add", "-A"], cwd=WORK)
        sh(["git", "commit", "-q", "--amend", "--allow-empty", "-m", f"status {now()}"], cwd=WORK) \
            if sh(["git", "rev-parse", "-q", "--verify", "HEAD"], cwd=WORK).returncode == 0 else \
            sh(["git", "commit", "-q", "--allow-empty", "-m", f"status {now()}"], cwd=WORK)
        r = sh(["git", "push", "-q", "-f", "origin", f"{ST_BRANCH}"], cwd=WORK, timeout=90)
        return r.returncode == 0
    except Exception as e:                                   # noqa
        say(f"ส่งสถานะไม่สำเร็จ: {e}")
        return False


def fetch_cmd():
    """-> dict คำสั่งล่าสุดจากสาขา ctl-cmd หรือ None"""
    r = sh(["git", "fetch", "-q", "--depth=1", "origin", CMD_BRANCH], cwd=BASE, timeout=60)
    if r.returncode != 0:
        return None
    r = sh(["git", "show", "FETCH_HEAD:cmd.json"], cwd=BASE)
    if r.returncode != 0:
        return None
    try:
        c = json.loads(r.stdout)
        return c if isinstance(c, dict) and "id" in c else None
    except Exception:
        return None


def agent():
    say("เริ่มตัวรับคำสั่ง (Ctrl+C หยุด) — Claude สั่งผ่านสาขา ctl-cmd ได้แล้ว")
    st = load_state()
    c = fetch_cmd()
    if st.get("last_id") is None:                            # เริ่มครั้งแรก: ไม่ทำคำสั่งเก่าที่ค้างอยู่
        st["last_id"] = c["id"] if c else 0
        save_state(st)
    last_push = 0.0
    push_status(st, None, "agent เริ่มทำงาน")
    last_push = time.time()
    while True:
        try:
            st = load_state()
            c = fetch_cmd()
            if c and isinstance(c.get("id"), int) and c["id"] > (st.get("last_id") or 0):
                say(f"คำสั่ง #{c['id']}: {c.get('action')} {c.get('bot', '')} {c.get('args', '')}")
                st["last_id"] = c["id"]
                save_state(st)                               # บันทึกก่อนทำ กันวนซ้ำถ้าเครื่องดับกลางทาง
                res = run_action(c)
                say(res)
                st = load_state()
                st["last_result"] = res
                save_state(st)
                push_status(st, c, res)
                last_push = time.time()
                if c.get("action") == "update" and "อัปเดตแล้ว" in res:
                    say("รีสตาร์ท agent ด้วยโค้ดใหม่")
                    os.execv(PY, [PY, os.path.join(BASE, "ctl.py"), "agent"])
            else:
                gap = PUSH_BUSY if running(st) else PUSH_IDLE
                if time.time() - last_push >= gap:
                    push_status(st, None, st.get("last_result", ""), shot=bool(running(st)))
                    last_push = time.time()
        except KeyboardInterrupt:
            say("หยุด agent")
            return
        except Exception as e:                               # noqa
            say(f"วนต่อ (ผิดพลาด: {e})")
        time.sleep(POLL)


# ------------------------------------------------------------------ เมนู / CLI
def show_status():
    st = load_state()
    run = running(st)
    say(f"git: {head()}")
    if not run:
        say("ไม่มีบอทรันอยู่")
    for b, pid in run.items():
        say(f"  {b}: pid {pid} รันมา {int(time.time() - st['procs'][b]['t'])} วิ")


def menu():
    items = [("1", "ขุดแร่เหล็ก (iron)", lambda: do_start("iron")),
             ("8", "ตัดไม้ Apple Tree (tree)", lambda: do_start("tree")),
             ("2", "ตกปลา (fish)", lambda: do_start("fish", ["--countdown", "10"])),
             ("3", "เรดาร์มอนสเตอร์ 1 ครั้ง (radar)", lambda: do_start("radar")),
             ("4", "เริ่มบันทึกเซสชัน (rec)", lambda: do_start("rec")),
             ("5", "หยุดทั้งหมด", lambda: do_stop("all")),
             ("6", "สถานะ", lambda: (show_status(), "")[1]),
             ("7", "อัปเดตโค้ด (git pull)", do_update),
             ("0", "ออก", None)]
    while True:
        print("\n=== บอท Utopia ===")
        for k, name, _ in items:
            print(f" {k}) {name}")
        try:
            ch = input("เลือก: ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        for k, name, fn in items:
            if ch == k:
                if fn is None:
                    return
                res = fn()
                if res:
                    say(res)
                break
        else:
            print("ไม่มีเมนูนี้")


def main():
    ap = argparse.ArgumentParser(description="ตัวคุมบอท")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("menu")
    sub.add_parser("agent")
    sub.add_parser("status")
    s = sub.add_parser("start")
    s.add_argument("bot", choices=list(BOTS))
    s.add_argument("args", nargs=argparse.REMAINDER)
    t = sub.add_parser("stop")
    t.add_argument("bot", nargs="?", default="all")
    u = sub.add_parser("update")
    u.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.cmd == "menu":
        menu()
    elif a.cmd == "agent":
        agent()
    elif a.cmd == "status":
        show_status()
    elif a.cmd == "start":
        say(do_start(a.bot, a.args))
    elif a.cmd == "stop":
        say(do_stop(a.bot))
    elif a.cmd == "update":
        say(do_update(a.force))


if __name__ == "__main__":
    main()
