from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.logging import setup_logging
from app.api.routes import health, funds
from app.api.errors import IWealthError, iwealth_error_handler

setup_logging()

app = FastAPI(title="iWealth API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_exception_handler(IWealthError, iwealth_error_handler)

app.include_router(health.router)
app.include_router(funds.router, prefix="/funds")
