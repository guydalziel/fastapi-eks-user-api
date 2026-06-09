from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from .config import get_settings
from .wrappers import DynamoDBTable, S3Bucket


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load env vars, build shared clients, and yield."""
    settings = get_settings()
    # Build shared AWS wrappers once during startup instead of recreating them per request.
    app.state.settings = settings
    app.state.users_table = DynamoDBTable(settings)
    app.state.avatar_bucket = S3Bucket(settings)
    yield
    del app.state.avatar_bucket
    del app.state.users_table
    del app.state.settings


async def get_table(request: Request) -> DynamoDBTable:
    """Pull shared DynamoDBTable object from app state."""
    return request.app.state.users_table


async def get_bucket(request: Request) -> S3Bucket:
    """Pull shared S3Bucket object from app state."""
    return request.app.state.avatar_bucket
