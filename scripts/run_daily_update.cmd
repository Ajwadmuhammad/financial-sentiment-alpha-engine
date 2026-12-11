@echo off
rem Called by the "AlphaEngine Daily Update" scheduled task. Logs to the data folder.
cd /d "%~dp0.."
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmm"') do set STAMP=%%i
if not exist "D:\FinancialSentimentData\logs" mkdir "D:\FinancialSentimentData\logs"
"C:\Users\PC\anaconda3\python.exe" scripts\daily_update.py >> "D:\FinancialSentimentData\logs\daily_update_%STAMP%.log" 2>&1
