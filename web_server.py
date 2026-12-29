#!/usr/bin/env python3
"""
FragDropDetector Web Server
"""

import logging
import sys
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))

from api.dependencies import get_store
from api.routes import config, drops, health, logs, parfumo, status, stock, swap, test
from config.store import ENV_PATH, PROJECT_ROOT, ConfigFileError
from utils.logger import setup_logging

logger = logging.getLogger('web_server')

app = FastAPI(title="FragDropDetector", description="Fragrance drop monitoring and notification system")
app.mount("/static", StaticFiles(directory=PROJECT_ROOT / "static"), name="static")
templates = Jinja2Templates(directory=str(PROJECT_ROOT / "templates"))

for module in (config, drops, health, logs, parfumo, status, stock, swap, test):
    app.include_router(module.router)


@app.get("/", response_class=HTMLResponse)
def serve_ui(request: Request) -> HTMLResponse:
    """Serve the main UI"""
    return templates.TemplateResponse("index.html", {"request": request})


@app.exception_handler(ConfigFileError)
def config_file_error_handler(request: Request, error: ConfigFileError) -> JSONResponse:
    """Say what is wrong with the configuration file"""
    logger.error(f"{request.url.path}: {error}")
    return JSONResponse(status_code=500, content={"detail": str(error)})


@app.exception_handler(Exception)
def unhandled_error_handler(request: Request, error: Exception) -> JSONResponse:
    """Log unexpected errors and answer in JSON, which the page expects"""
    logger.error(f"{request.url.path} failed", exc_info=error)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


def main() -> None:
    """Start the web server"""
    load_dotenv(ENV_PATH)
    setup_logging(get_store().load()['logging'], PROJECT_ROOT / 'logs' / 'web_server.log')
    logger.info("Starting FragDropDetector Web Server")
    uvicorn.run(app, host='0.0.0.0', port=8000, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
