@echo off
cd /d "%~dp0"
echo Starting TRUSTLENS server...
echo Desktop URL: http://127.0.0.1:8000
.\venv\Scripts\python.exe -c "import socket; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.connect(('8.8.8.8',80)); print('Mobile Wi-Fi URL: http://' + s.getsockname()[0] + ':8000 (use Phone Camera Snap over HTTP, or cloudflared/USB port-forward for live stream)'); s.close()" 2>nul
.\venv\Scripts\python.exe -m uvicorn backend.app:app --host 0.0.0.0 --port 8000
pause
