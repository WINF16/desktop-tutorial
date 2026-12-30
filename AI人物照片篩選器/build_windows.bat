@echo off
setlocal
cd /d "%~dp0"
py -3.11 -m venv .venv
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python -c "import urllib.request; urllib.request.urlretrieve('https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt','yolo11n.pt')"
python -m unittest discover -s tests -v
pyinstaller --noconfirm --clean --windowed --onedir --name AI人物照片篩選器 --collect-all ultralytics --add-data "yolo11n.pt;." app\main.py
echo Build complete: dist\AI人物照片篩選器\AI人物照片篩選器.exe
pause
