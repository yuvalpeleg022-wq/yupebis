@echo off
REM AFTER HUMANITY - launcher (Windows)
REM   run_game.bat                 title screen
REM   run_game.bat --skip-menu     straight into the opening cinematic
cd /d "%~dp0"
python -c "import panda3d, simplepbr, gltf" 2>NUL || python -m pip install -r requirements.txt
python -m game.main %*
