@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
rem Full PostgreSQL dump into .\backups (independent of the web UI)
if not exist backups mkdir backups
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set STAMP=%%i
echo [..] Gerando backup completo do banco...
docker compose exec -T db sh -c "pg_dump -U ${POSTGRES_USER:-forge} -d ${POSTGRES_DB:-forge_market} --format=custom --no-owner" > "backups\forge-full-%STAMP%.dump"
if errorlevel 1 (
  echo [ERRO] Falha no backup. Os servicos estao em execucao? ^(start.bat^)
  pause
  exit /b 1
)
echo [OK] Backup salvo em backups\forge-full-%STAMP%.dump
echo      Restaure pela tela Settings ^> Backup.
pause
