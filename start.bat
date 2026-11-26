@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
title FORGE MARKET
cd /d "%~dp0"

echo.
echo   ==============================================
echo     FORGE MARKET - WoW Forever Intelligence
echo   ==============================================
echo.

rem ---------------------------------------------------------------- 1. Docker installed?
where docker >nul 2>nul
if errorlevel 1 (
  echo [ERRO] Docker nao foi encontrado.
  echo        Instale o Docker Desktop: https://www.docker.com/products/docker-desktop/
  goto :fail
)

rem ---------------------------------------------------------------- 2. Docker running?
docker info >nul 2>nul
if not errorlevel 1 goto docker_ok
echo [..] Docker Desktop nao esta em execucao. Tentando iniciar...
if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
set /a tries=0
:wait_docker
timeout /t 3 /nobreak >nul
docker info >nul 2>nul
if not errorlevel 1 goto docker_ok
set /a tries+=1
if !tries! GEQ 60 (
  echo [ERRO] O Docker nao respondeu em 3 minutos. Abra o Docker Desktop manualmente e rode start.bat novamente.
  goto :fail
)
goto wait_docker
:docker_ok
echo [OK] Docker em execucao.

rem ---------------------------------------------------------------- 3. Configuration
if not exist ".env" (
  copy /y ".env.example" ".env" >nul
  echo [OK] Arquivo .env criado a partir de .env.example
)
set "FRONTEND_PORT=3000"
set "BACKEND_PORT=8000"
for /f "usebackq tokens=1,* delims==" %%a in (".env") do (
  if /i "%%a"=="FRONTEND_PORT" set "FRONTEND_PORT=%%b"
  if /i "%%a"=="BACKEND_PORT" set "BACKEND_PORT=%%b"
)

rem ---------------------------------------------------------------- 4. Port conflicts (only if our containers are not already running)
set "RUNNING="
for /f %%i in ('docker compose ps -q frontend 2^>nul') do set "RUNNING=1"
if not defined RUNNING (
  netstat -ano | findstr /R /C:"127.0.0.1:%FRONTEND_PORT% .*LISTENING" /C:"0.0.0.0:%FRONTEND_PORT% .*LISTENING" /C:"\[::\]:%FRONTEND_PORT% .*LISTENING" >nul
  if not errorlevel 1 (
    echo [ERRO] A porta %FRONTEND_PORT% ja esta em uso por outro programa.
    echo        Feche esse programa ou altere FRONTEND_PORT no arquivo .env ^(ex.: FRONTEND_PORT=3010^).
    goto :fail
  )
  netstat -ano | findstr /R /C:"127.0.0.1:%BACKEND_PORT% .*LISTENING" /C:"0.0.0.0:%BACKEND_PORT% .*LISTENING" /C:"\[::\]:%BACKEND_PORT% .*LISTENING" >nul
  if not errorlevel 1 (
    echo [ERRO] A porta %BACKEND_PORT% ja esta em uso por outro programa.
    echo        Feche esse programa ou altere BACKEND_PORT no arquivo .env.
    goto :fail
  )
)

rem ---------------------------------------------------------------- 5. Start containers (data volumes are never removed)
echo [..] Iniciando os servicos (a primeira execucao compila as imagens e pode levar alguns minutos)...
docker compose up -d --build
if errorlevel 1 (
  echo [ERRO] Falha ao iniciar os containers. Ultimas linhas de log:
  docker compose logs --tail 60
  goto :fail
)

rem ---------------------------------------------------------------- 6. Wait for the app
echo [..] Aguardando a aplicacao ficar disponivel em http://localhost:%FRONTEND_PORT% ...
set /a tries=0
:wait_app
timeout /t 2 /nobreak >nul
curl -fs "http://localhost:%FRONTEND_PORT%/api/health" >nul 2>nul
if not errorlevel 1 goto app_ok
set /a tries+=1
if !tries! GEQ 120 (
  echo [ERRO] A aplicacao nao respondeu em 4 minutos. Logs do backend:
  docker compose logs --tail 80 backend
  goto :fail
)
goto wait_app

:app_ok
echo [OK] Forge Market disponivel.
echo.
echo      Aplicacao:  http://localhost:%FRONTEND_PORT%
echo      API/Docs:   http://localhost:%BACKEND_PORT%/docs
echo      Parar:      stop.bat  (seus dados sao preservados)
echo.
start "" "http://localhost:%FRONTEND_PORT%"
timeout /t 5 >nul
exit /b 0

:fail
echo.
pause
exit /b 1
