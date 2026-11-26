@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
echo [..] Parando os servicos do Forge Market (os dados sao preservados)...
docker compose stop
if errorlevel 1 (
  echo [ERRO] Nao foi possivel parar os servicos. O Docker esta em execucao?
  pause
  exit /b 1
)
echo [OK] Servicos parados. Use start.bat para iniciar novamente.
timeout /t 3 >nul
