@echo off
rem First-time setup, or rebuild after moving the folder or editing the engine.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv || goto :failed
.venv\Scripts\python.exe -m pip install -q -r requirements.txt || goto :failed
.venv\Scripts\python.exe tools\fetch_runtime.py || goto :failed
if not exist engine\UxPlay\CMakeLists.txt (
  git clone https://github.com/FDH2/UxPlay engine\UxPlay || goto :failed
  git -C engine\UxPlay checkout -q dcbeb072d537521037d9a3f99e9ce00cf0a93b71 || goto :failed
  git -C engine\UxPlay apply --ignore-whitespace ..\gui-status.patch || goto :failed
)
.venv\Scripts\python.exe tools\build_engine.py || goto :failed
.venv\Scripts\python.exe -c "from app.system import set_start_menu; set_start_menu(True)" || goto :failed
echo Done. Start Projection from the Start menu or "Mirror Receiver.cmd".
pause
exit /b 0
:failed
echo Setup failed.
pause
exit /b 1
