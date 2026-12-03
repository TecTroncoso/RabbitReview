from dotenv import load_dotenv
load_dotenv()  # Load .env file before other imports

from fastapi import FastAPI
from .db.database import engine, Base
from .routes import available_routers
from pydantic import BaseModel
from typing import Optional

# Phase 5: don't double-manage schema. `create_all` for dev; in production
# prefer `alembic upgrade head`. Set SKIP_DB_CREATE_ALL=1 / USE_ALEMBIC=1 to skip.
from agent.env import env_flag  # noqa: E402

if not env_flag(["SKIP_DB_CREATE_ALL", "USE_ALEMBIC"], default=False):
    Base.metadata.create_all(bind=engine)

app = FastAPI()

for router in available_routers:
    app.include_router(router)


class User(BaseModel):
    name: str
    age: Optional[int] = None

class PrDetails(BaseModel):
    pass
    
# @app.middleware("http")
# async def log(req: Request, call_next):
#     print("Incoming request:", req.url)
#     response = await call_next(req)
#     return response
    
@app.get('/')
def root():
    return { 'msg': "Hello, World"}

@app.get('/healthz')
def health():
    return { "status": "Server is running"}
