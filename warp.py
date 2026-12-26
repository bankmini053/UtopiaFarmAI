#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""warp.py — กดหินวาร์ป (ช่อง 7) กลับบ้านครั้งเดียวแล้วจบ ไม่เดิน ไม่ตี

กดเฉพาะตอนเห็นปุ่มตี (อยู่ในเกมจริง)  รอฉากโหลดแล้วเก็บภาพ
รัน:   python warp.py run
หยุด:  python warp.py stop
"""
import argparse
import time

import rock_loop as R


def warp(dev):
    fr = dev.grab()
    if fr is None or not R.sword_present(fr)[0]:
        raise R.Stop("ไม่เห็นปุ่มตี ไม่ได้อยู่หน้าเกมปกติ ไม่กดวาร์ป")
    dev.tap(*fr.A("joy_center"))                                 # ปล่อยจอยที่อาจค้างอยู่
    R.nap(1.0)
    for k in range(2):
        fr = dev.grab()
        R.ui("🌀 กดหินวาร์ปกลับบ้าน" + (" (ครั้งที่ 2)" if k else ""))
        dev.tap(*fr.A("warp_slot"))
        t0, gone = time.time(), False
        while time.time() - t0 < 60.0:
            R.check_stop()
            R.nap(1.0)
            seen = R.sword_present(dev.grab())[0]
            gone = gone or not seen
            if gone and seen:
                R.nap(2.0)
                R.save_event("warp_done", dev.grab())
                R.ui("✅ วาร์ปเสร็จแล้ว")
                return
            if not gone and time.time() - t0 > 22.0:             # ไม่มีฉากโหลด = ยังไม่ไป
                break
    raise R.Stop("กดหินวาร์ป 2 ครั้งแล้วไม่เห็นฉากโหลด")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "stop"])
    if ap.parse_args().cmd == "stop":
        open(R.STOP_FILE, "w").close()
        return
    R.QUIET = True
    dev = R.Device()
    R.log(f"รูท: {dev.root_ok()}")
    R._to_file("", "=" * 20 + " เริ่มรัน " + "=" * 20)
    R.install_stop_handlers()
    try:
        warp(dev)
    except R.Stop as e:
        R.ui(f"⏹ หยุด: {e}")
    except KeyboardInterrupt:
        R.ui("⏹ หยุด (Ctrl+C)")


if __name__ == "__main__":
    main()
