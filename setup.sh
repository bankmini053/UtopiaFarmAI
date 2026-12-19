#!/data/data/com.termux/files/usr/bin/bash
# setup.sh - ติดตั้งครั้งเดียวบน Termux: แพ็กเกจที่บอทต้องใช้ + คำสั่งลัด  bots  /  bots-agent
# ใช้:  cd ~/UtopiaFarmAI && bash setup.sh
cd "$(dirname "$0")" || exit 1
DIR="$(pwd)"
ok(){ echo "  ✅ $1"; }
warn(){ echo "  ⚠️  $1"; }

echo "== 1/5 แพ็กเกจพื้นฐาน =="
pkg install -y python git tmux tesseract >/dev/null 2>&1 && ok "python git tmux tesseract" || warn "pkg install บางตัวไม่สำเร็จ (ลอง pkg update แล้วรันใหม่)"

echo "== 2/5 numpy + opencv =="
if python -c "import numpy, cv2" 2>/dev/null; then
  ok "มี numpy และ cv2 แล้ว"
else
  pkg install -y python-numpy opencv-python >/dev/null 2>&1
  python -c "import numpy, cv2" 2>/dev/null || pip install numpy opencv-python-headless >/dev/null 2>&1
  python -c "import numpy, cv2" 2>/dev/null && ok "ติดตั้ง numpy/cv2 สำเร็จ" || warn "ติดตั้ง cv2 ไม่สำเร็จ — บอกผมพร้อมข้อความ error"
fi

echo "== 3/5 pytesseract + pillow =="
python -c "import pytesseract, PIL" 2>/dev/null && ok "มีแล้ว" || { pip install pytesseract pillow >/dev/null 2>&1; python -c "import pytesseract" 2>/dev/null && ok "ติดตั้งแล้ว" || warn "pytesseract ไม่สำเร็จ"; }

echo "== 4/5 สิทธิ์ root + git =="
if su -c id 2>/dev/null | grep -q "uid=0"; then ok "su ใช้ได้ (root)"; else warn "su ใช้ไม่ได้ — บอทกดหน้าจอไม่ได้ ต้องเป็นเครื่องที่รูทแล้ว"; fi
git config --global --add safe.directory "$DIR" 2>/dev/null
git remote get-url origin >/dev/null 2>&1 && ok "git origin ตั้งไว้แล้ว" || warn "ยังไม่มี git origin (ต้อง clone repo มาก่อน)"

echo "== 5/5 คำสั่งลัด =="
mkdir -p "$HOME/bin"
cat > "$HOME/bin/bots" <<EOT
#!/data/data/com.termux/files/usr/bin/bash
cd "$DIR" && exec python ctl.py "\${@:-menu}"
EOT
cat > "$HOME/bin/bots-agent" <<EOT
#!/data/data/com.termux/files/usr/bin/bash
# เปิดตัวรับคำสั่งจาก Claude ค้างไว้ใน tmux (ปิดแอป Termux แล้วยังรัน) ; ดูของที่รัน:  tmux attach -t ctl
termux-wake-lock 2>/dev/null
tmux kill-session -t ctl 2>/dev/null
tmux new-session -d -s ctl "cd $DIR && python ctl.py agent"
echo "เปิดตัวรับคำสั่งแล้ว (tmux ชื่อ ctl) — ดู: tmux attach -t ctl   ออกจากหน้านั้น: กด Ctrl+B แล้วกด D"
EOT
chmod +x "$HOME/bin/bots" "$HOME/bin/bots-agent"
case ":$PATH:" in *":$HOME/bin:"*) ;; *) echo 'export PATH="$HOME/bin:$PATH"' >> "$HOME/.bashrc"; export PATH="$HOME/bin:$PATH";; esac
ok "พิมพ์  bots  = เมนูรันบอท    พิมพ์  bots-agent  = ให้ Claude สั่งงานได้"
echo
echo "เสร็จแล้ว — ถ้าเพิ่งเพิ่ม PATH ให้ปิดแล้วเปิด Termux ใหม่ หรือพิมพ์:  source ~/.bashrc"
