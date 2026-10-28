@echo off
REM Construction Business in US — runs in Docker (Python + Playwright), NOT the google-map-scr worker stack.
SET "PATH=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;C:\Program Files\Docker\Docker\resources\bin;%PATH%"

cd /d "%~dp0"

echo.
echo ============================================================
echo  Construction Business in US (Docker)
echo  Image: construction-business-us:local
echo  Config: construction_business_us\config.yaml
echo  Output: output\construction_business_us\
echo.
echo  resume = continue toward 70 ^(keeps CSV^) — detached container
echo  test   = 5 counties (fresh)
echo  full   = 70 leads (fresh)
echo  Other args pass through to the scraper CLI.
echo ============================================================
echo.

docker info >nul 2>&1
if errorlevel 1 (
  echo ERROR: Docker Desktop is not running. Start Docker, then run this again.
  pause
  exit /b 1
)

docker compose -f docker-compose.construction.yaml build
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)

if /i "%1"=="resume" (
  call "%~dp0START_CONSTRUCTION_DOCKER.bat"
  exit /b %ERRORLEVEL%
)

if /i "%1"=="test" (
  docker compose -f docker-compose.construction.yaml run --rm construction-leads --fresh --test-counties 5 --workers 1
) else if /i "%1"=="full" (
  docker compose -f docker-compose.construction.yaml run --rm construction-leads --fresh --workers 1
) else if "%1"=="" (
  docker compose -f docker-compose.construction.yaml run --rm construction-leads --help
) else (
  docker compose -f docker-compose.construction.yaml run --rm construction-leads %*
)

echo.
echo Exit code: %ERRORLEVEL%
pause
