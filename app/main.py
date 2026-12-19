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


@app.middleware("http")
async def catch_exceptions_with_cors(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception as exc:
        origin = request.headers.get("origin", "")
        headers = {}
        if origin in allowed_origins:
            headers = {
                "Access-Control-Allow-Origin": origin,
                "Access-Control-Allow-Credentials": "true",
            }
        return JSONResponse(status_code=500, content={"detail": str(exc)}, headers=headers)


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "hms-backend"}


@app.get("/api/settings")
def get_public_settings():
    """Public website branding (name, logo) and default fee settings."""
    from app.routes.admin_routes import DEFAULT_HOSTEL_SETTINGS
    from app.supabase_client import first_or_none, get_supabase_admin

    try:
        row = first_or_none(get_supabase_admin().table("hostel_settings").select("*").eq("id", 1))
        if row:
            return {
                "id": 1,
                "site_name": row.get("site_name") or DEFAULT_HOSTEL_SETTINGS["site_name"],
                "logo_text": row.get("logo_text") or DEFAULT_HOSTEL_SETTINGS["logo_text"],
                "logo_url": row.get("logo_url") or None,
                "monthly_fee": float(row.get("monthly_fee") if row.get("monthly_fee") is not None else 3000),
                "admission_fee": float(row.get("admission_fee") if row.get("admission_fee") is not None else 0),
            }
    except Exception:
        pass
    return DEFAULT_HOSTEL_SETTINGS


app.include_router(auth_routes.router)
app.include_router(admin_routes.router)
app.include_router(sub_admin_routes.router)
app.include_router(student_routes.router)
