from fastapi import FastAPI

from .dependencies import lifespan
from .routes import users_router, app_health


def create_app() -> FastAPI:
    app = FastAPI(lifespan=lifespan)
    app.include_router(app_health)
    app.include_router(users_router)
    return app


app = create_app()
