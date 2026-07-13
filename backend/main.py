from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from db import init_db
from local_import.router import router as local_import_router
from units.router import router as units_router
from materials.router import router as materials_router
from parse_runs.router import router as parse_runs_router


app = FastAPI(
    title="EduMap AI Backend",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(local_import_router)
app.include_router(units_router)
app.include_router(materials_router)
app.include_router(parse_runs_router)


@app.on_event("startup")
async def on_startup():
    await init_db()


@app.get("/")
async def root():
    return {
        "ok": True,
        "message": "EduMap AI backend is running",
    }