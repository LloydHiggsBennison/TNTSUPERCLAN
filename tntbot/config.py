from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Language:
    code: str
    name: str
    channel_id: int
    emoji: str

    @property
    def role_name(self) -> str:
        return f"TNT · {self.name}"


GENERAL_ID = 1576672776159494195
LANGUAGES = (
    Language("es", "Español", 1579614696221315153, "🇪🇸"),
    Language("en", "English", 1579614709320130631, "🇬🇧"),
    Language("pl", "Polski", 1579614820389359788, "🇵🇱"),
    Language("de", "Deutsch", 1579615001000550400, "🇩🇪"),
    Language("fr", "Français", 1579615048723206195, "🇫🇷"),
    Language("nl", "Nederlands", 1579615128746328225, "🇳🇱"),
    Language("tr", "Türkçe", 1579615442962616420, "🇹🇷"),
    Language("lt", "Lietuvių", 1579616441219682335, "🇱🇹"),
)
BY_CODE = {language.code: language for language in LANGUAGES}
BY_CHANNEL = {language.channel_id: language for language in LANGUAGES}


@dataclass(frozen=True)
class Settings:
    token: str
    guild_id: int
    port: int
    provider: str
    database_path: str
    libre_url: str
    libre_key: str
    email: str
    dry_run: bool

    @classmethod
    def from_env(cls):
        provider = os.getenv("TRANSLATOR", "mymemory").lower()
        if provider not in {"mymemory", "libretranslate"}:
            raise ValueError("TRANSLATOR debe ser mymemory o libretranslate")
        dry_run = os.getenv("DRY_RUN", "false").lower() == "true"
        token = os.getenv("DISCORD_TOKEN", "").strip()
        if not token and not dry_run:
            raise ValueError("Falta DISCORD_TOKEN. Configúralo como secreto en Render.")
        libre_url = os.getenv("LIBRETRANSLATE_URL", "").rstrip("/")
        if provider == "libretranslate" and not libre_url.startswith("https://"):
            raise ValueError("LIBRETRANSLATE_URL debe ser una URL HTTPS propia")
        return cls(token, int(os.getenv("GUILD_ID", "1576672775475560698")),
                   int(os.getenv("PORT", "10000")), provider,
                   os.getenv("DATABASE_PATH", "bot.sqlite3"), libre_url,
                   os.getenv("LIBRETRANSLATE_API_KEY", ""),
                   os.getenv("MYMEMORY_EMAIL", ""), dry_run)
