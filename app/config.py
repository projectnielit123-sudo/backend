from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""

    resend_api_key: str = ""
    resend_from_email: str = "HMS <onboarding@resend.dev>"

    frontend_url: str = "http://localhost:3000"

    hostel_latitude: float = 26.1445
    hostel_longitude: float = 91.7362
    hostel_geofence_meters: float = 250.0

    # Face verification & evening attendance controls
    face_match_threshold: float = 0.5
    vpnapi_key: str = ""
    attendance_window_start_hour: int = 18
    attendance_window_end_hour: int = 23
    enforce_attendance_window: bool = False

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
