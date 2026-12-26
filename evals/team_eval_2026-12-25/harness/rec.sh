export LD_LIBRARY_PATH=/tmp/claude-1000/s/445878694792/scratchpad/libs/root/usr/lib/x86_64-linux-gnu
cd /tmp/claude-1000/s/445878694792/scratchpad/e2/h
PY=../venv/bin/python
$PY -c "import playwright" 2>/dev/null || ../venv/bin/pip install -q playwright==$(../../vid/bin/pip show playwright 2>/dev/null | awk '/^Version/{print $2}') imageio-ffmpeg
for s in "$@"; do timeout 900 $PY -u record.py $s 2>&1 | grep --line-buffered -v "frozen site"; done
