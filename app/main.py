from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .routers import academic, attempts, auth, events, metrics, practices, users

app = FastAPI(title="LIMD API", version="0.1.0",
              description="Backend del Laboratorio Interactivo de Matemáticas Discretas")

app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list,
                   allow_methods=["*"], allow_headers=["*"])

for r in (auth.router, users.router, academic.subjects, academic.periods, academic.groups,
          practices.router, attempts.router, events.router, metrics.router):
    app.include_router(r)


@app.get("/health", tags=["sistema"])
def health():
    return {"status": "ok"}
