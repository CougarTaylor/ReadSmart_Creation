@echo off
cd /d "%~dp0"
python -m pip install --quiet --disable-pip-version-check -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name Soundboard soundboard.py
echo.
echo Done: dist\Soundboard.exe
pause
