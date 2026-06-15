@echo off
title RoamBud — AI Travel Concierge
color 0A

echo.
echo  ╔══════════════════════════════════════╗
echo  ║     RoamBud — AI Travel Concierge   ║
echo  ║        Starting all services...     ║
echo  ╚══════════════════════════════════════╝
echo.

:: Install Python backend dependencies if needed
echo [1/3] Checking backend dependencies...
cd /d "%~dp0backend"
pip install -r requirements.txt --quiet
echo       Done.

:: Install frontend dependencies if node_modules missing
echo [2/3] Checking frontend dependencies...
cd /d "%~dp0frontend"
if not exist "node_modules" (
    echo       Installing npm packages...
    call npm install --silent
)
echo       Done.

echo [3/3] Launching services...
echo.

:: Start backend in a new window
start "RoamBud Backend (port 8001)" cmd /k "cd /d "%~dp0backend" && python main.py"

:: Wait a moment for backend to spin up
timeout /t 3 /nobreak >nul

:: Start frontend in a new window
start "RoamBud Frontend (port 3000)" cmd /k "cd /d "%~dp0frontend" && npm run dev"

:: Wait then open browser
timeout /t 5 /nobreak >nul
start "" "http://localhost:3000"

echo  Both services are running!
echo   Backend  →  http://localhost:8001
echo   Frontend →  http://localhost:3000
echo.
echo  Close the two terminal windows to stop the app.
pause
