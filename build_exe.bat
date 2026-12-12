@echo off
REM Baut MedDocSum.exe und das Release-Zip (release\MedDocSum-<version>.zip).
REM Vorher ggf. die Version in app\version.py erhoehen.

pip install -r requirements.txt pyinstaller
python build_release.py
pause
