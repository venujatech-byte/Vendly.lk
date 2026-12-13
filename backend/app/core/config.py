import os
from dataclasses import dataclass

from dotenv import load_dotenv


def parse_boolean(value, default=False):
    if value is None:
        return default

    return value.strip().lower() in {"1", "true", "yes", "on"}


def parse_positive_float(value, default):
    try:
        parsed_value = float(value)
    except (TypeError, ValueError):
        return default

    return parsed_value if parsed_value > 0 else default


@dataclass(frozen=True)
class Settings:
    debug: bool
    frontend_origins: list[str]
    firebase_project_id: str | None
    firebase_storage_bucket: str | None
    firebase_service_account_path: str | None
    firebase_database_url: str | None
    cloudinary_cloud_name: str | None
    cloudinary_api_key: str | None
    cloudinary_api_secret: str | None
    ai_provider: str
    ai_api_key: str | None
    ai_model: str | None
    ai_api_base_url: str | None
    # A cheaper model for the mechanical calls that run on every message.
    ai_fast_model: str | None
    shopping_rates: str
    shopping_vector_auto_refresh: bool
    shopping_vector_shop: str
    shopping_embedding_url: str
    shopping_embedding_model: str
    shopping_embedding_key: str
    shopping_vision_model: str | None
    shopping_voice_enabled: bool
    # A second provider, tried only when the first is rate limited. Left unset
    # the chatbot behaves exactly as before.
    ai_fallback_provider: str
    ai_fallback_api_key: str | None
    ai_fallback_model: str | None
    ai_fallback_api_base_url: str | None
    ai_timeout_seconds: float
    groq_api_key: str | None
    groq_transcription_model: str
    groq_transcription_url: str
    groq_transcription_timeout_seconds: float
    rate_limit_storage_uri: str
    guest_chat_ip_limit_enabled: bool
    payhere_sandbox: bool
    payhere_merchant_id: str | None
    payhere_merchant_secret: str | None
    frontend_public_url: str
    backend_public_url: str
    use_brevo: bool
    brevo_api_key: str | None
    brevo_sender_email: str | None
    brevo_sender_name: str | None
    platform_admin_emails: list[str]
    aws_region: str | None
    aws_instance_id: str | None
    whatsapp_pilot: dict
    whatsapp_credential_key: str
    whatsapp_shopping_ai_enabled: bool

    @classmethod
    def from_environment(cls):
        load_dotenv()

        origins = [
            origin.strip()
            for origin in os.getenv("FRONTEND_ORIGINS", "http://localhost:5173").split(",")
            if origin.strip()
        ]

        return cls(
            whatsapp_credential_key=os.getenv("WHATSAPP_CREDENTIAL_KEY", "").strip(),
            whatsapp_shopping_ai_enabled=parse_boolean(os.getenv("WHATSAPP_SHOPPING_AI_ENABLED"), default=True),
            # Leave the pilot inactive until all values are supplied in the backend environment.
            whatsapp_pilot={
                key: os.getenv(f"WHATSAPP_{key}", "").strip()
                for key in ("STORE_CODE", "PHONE_NUMBER_ID", "APP_SECRET", "VERIFY_TOKEN", "ACCESS_TOKEN", "GRAPH_VERSION")
            },
            debug=parse_boolean(os.getenv("FLASK_DEBUG"), default=False),
            frontend_origins=origins,
            firebase_project_id=os.getenv("FIREBASE_PROJECT_ID") or None,
            firebase_storage_bucket=os.getenv("FIREBASE_STORAGE_BUCKET") or None,
            firebase_service_account_path=(
                os.getenv("FIREBASE_SERVICE_ACCOUNT_PATH") or None
            ),
            firebase_database_url=os.getenv("FIREBASE_DATABASE_URL") or None,
            cloudinary_cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME") or None,
            cloudinary_api_key=os.getenv("CLOUDINARY_API_KEY") or None,
            cloudinary_api_secret=os.getenv("CLOUDINARY_API_SECRET") or None,
            ai_provider=os.getenv("AI_PROVIDER", "none").strip().lower(),
            ai_api_key=os.getenv("AI_API_KEY") or None,
            ai_model=os.getenv("AI_MODEL") or None,
            ai_api_base_url=os.getenv("AI_API_BASE_URL") or None,
            shopping_rates=os.getenv("SHOPPING_RATES", "{}"),
            shopping_vector_auto_refresh=parse_boolean(os.getenv("SHOPPING_VECTOR_AUTO_REFRESH")),
            shopping_vector_shop=os.getenv("SHOPPING_VECTOR_SHOP", "").strip(),
            shopping_embedding_url=os.getenv("SHOPPING_EMBEDDING_URL", "").strip(),
            shopping_embedding_model=os.getenv("SHOPPING_EMBEDDING_MODEL", "").strip(),
            shopping_embedding_key=os.getenv("SHOPPING_EMBEDDING_KEY", "").strip(),
            shopping_vision_model=os.getenv("SHOPPING_VISION_MODEL") or None,
            shopping_voice_enabled=parse_boolean(os.getenv("SHOPPING_VOICE_ENABLED")),
            ai_fast_model=os.getenv("AI_FAST_MODEL") or None,
            ai_fallback_provider=os.getenv(
                "AI_FALLBACK_PROVIDER",
                "openrouter",
            ).strip().lower(),
            ai_fallback_api_key=os.getenv("AI_FALLBACK_API_KEY") or None,
            ai_fallback_model=os.getenv("AI_FALLBACK_MODEL") or None,
            ai_fallback_api_base_url=os.getenv("AI_FALLBACK_API_BASE_URL") or None,
            ai_timeout_seconds=parse_positive_float(
                os.getenv("AI_TIMEOUT_SECONDS"),
                15.0,
            ),
            groq_api_key=os.getenv("GROQ_API_KEY") or None,
            groq_transcription_model=(
                os.getenv("GROQ_TRANSCRIPTION_MODEL", "whisper-large-v3").strip()
                or "whisper-large-v3"
            ),
            groq_transcription_url=(
                os.getenv(
                    "GROQ_TRANSCRIPTION_URL",
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                ).strip()
                or "https://api.groq.com/openai/v1/audio/transcriptions"
            ),
            groq_transcription_timeout_seconds=parse_positive_float(
                os.getenv("GROQ_TRANSCRIPTION_TIMEOUT_SECONDS"),
                45.0,
            ),
            rate_limit_storage_uri=(
                os.getenv("RATE_LIMIT_STORAGE_URI", "memory://").strip()
                or "memory://"
            ),
            guest_chat_ip_limit_enabled=parse_boolean(os.getenv("GUEST_CHAT_IP_LIMIT_ENABLED")),
            payhere_sandbox=parse_boolean(
                os.getenv("PAYHERE_SANDBOX"),
                default=True,
            ),
            payhere_merchant_id=os.getenv("PAYHERE_MERCHANT_ID") or None,
            payhere_merchant_secret=os.getenv("PAYHERE_MERCHANT_SECRET") or None,
            frontend_public_url=(
                os.getenv("FRONTEND_PUBLIC_URL", "http://localhost:5173").rstrip("/")
            ),
            backend_public_url=(
                os.getenv("BACKEND_PUBLIC_URL", "http://127.0.0.1:5000").rstrip("/")
            ),
            use_brevo=parse_boolean(os.getenv("USE_BREVO"), default=False),
            brevo_api_key=os.getenv("BREVO_API_KEY") or None,
            brevo_sender_email=os.getenv("BREVO_SENDER_EMAIL") or None,
            brevo_sender_name=os.getenv("BREVO_SENDER_NAME") or "Vendly",
            platform_admin_emails=[
                email.strip().casefold()
                for email in os.getenv("VENDLY_ADMIN_EMAILS", "").split(",")
                if email.strip()
            ],
            aws_region=os.getenv("AWS_REGION") or None,
            aws_instance_id=os.getenv("AWS_INSTANCE_ID") or None,
        )
