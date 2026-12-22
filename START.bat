@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==========================================
echo   PowerPulse Dashboard Starting...
echo   Open: http://127.0.0.1:8501
echo ==========================================
python -m streamlit run app.py --server.port 8501 --server.address 127.0.0.1
echo.
echo Stopped. Press any key to close.
pause
