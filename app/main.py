from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.config import get_settings
from app.routes import admin_routes, auth_routes, student_routes, sub_admin_routes

settings = get_settings()

app = FastAPI(
    title="Smart Hostel Management System API",
    version="1.0.0",
    description="FastAPI backend for Smart HMS (Render + Supabase + Resend). YOLOv8 face module excluded for later phase.",
)

allowed_origins = [
    origin.strip()
    for origin in settings.frontend_url.split(",")
    if origin.strip()
]
if "http://localhost:3000" not in allowed_origins:
    allowed_origins.append("http://localhost:3000")

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={"detail": str(exc)})


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "hms-backend"}


app.include_router(auth_routes.router)
app.include_router(admin_routes.router)
app.include_router(sub_admin_routes.router)
app.include_router(student_routes.router)
