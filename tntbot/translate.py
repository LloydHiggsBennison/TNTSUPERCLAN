import asyncio
import html
import re
import time

import aiohttp
from langdetect import DetectorFactory, detect_langs, LangDetectException

DetectorFactory.seed = 0


class TranslationError(Exception):
    pass


class QuotaError(TranslationError):
    pass


def source_language(text: str, channel_language: str) -> str:
    """Mensajes cortos/ambiguos usan el idioma elegido, no una falsa certeza."""
    clean = re.sub(r"https?://\S+|<[^>]+>|```[\s\S]*?```", " ", text)
    if sum(c.isalpha() for c in clean) < 20:
        return channel_language
    try:
        guess = detect_langs(clean)[0]
        return guess.lang if guess.prob >= 0.95 else channel_language
    except LangDetectException:
        return channel_language


def chunks_utf8(text: str, limit=450) -> list[str]:
    """Partir sin perder caracteres, espacios ni romper UTF-8 (API: 500 bytes)."""
    chunks, chunk, size = [], [], 0
    for char in text:
        length = len(char.encode("utf-8"))
        if size + length > limit:
            chunks.append("".join(chunk))
            chunk, size = [], 0
        chunk.append(char)
        size += length
    if chunk:
        chunks.append("".join(chunk))
    return chunks


class Translator:
    def __init__(self, settings, store, session):
        self.settings, self.store, self.session = settings, store, session
        # Un único bloqueo agrupa solicitudes repetidas y limita el proveedor.
        self.lock = asyncio.Lock()
        self.blocked_until = 0.0
        self.last_error = None

    async def translate(self, text, source, target):
        if source == target or not any(c.isalpha() for c in text):
            return text
        key = self.store.cache_key(self.settings.provider, source, target, text)
        async with self.lock:
            cached = self.store.get(key)
            if cached is not None:
                return cached
            if time.monotonic() < self.blocked_until:
                raise QuotaError("Proveedor en pausa por cuota o límite de solicitudes")
            try:
                if self.settings.provider == "libretranslate":
                    payload = {"q": text, "source": source, "target": target, "format": "text"}
                    if self.settings.libre_key:
                        payload["api_key"] = self.settings.libre_key
                    data = await self.request("POST", self.settings.libre_url + "/translate", json=payload)
                    result = data.get("translatedText")
                    if not isinstance(result, str) or not result.strip():
                        raise TranslationError("El traductor no entregó texto")
                else:
                    translated = []
                    for chunk in chunks_utf8(text):
                        params = {"q": chunk, "langpair": f"{source}|{target}"}
                        if self.settings.email:
                            params["de"] = self.settings.email
                        data = await self.request("GET", "https://api.mymemory.translated.net/get", params=params)
                        try:
                            status = int(data.get("responseStatus", 500))
                            response_data = data.get("responseData")
                            result = response_data.get("translatedText") if isinstance(response_data, dict) else None
                        except (ValueError, TypeError) as error:
                            raise TranslationError("Respuesta del proveedor no válida") from error
                        if data.get("quotaFinished") or status == 429:
                            self.blocked_until = time.monotonic() + 3600
                            raise QuotaError("Cuota gratuita agotada; nuevo intento en una hora")
                        if status != 200 or not isinstance(result, str) or not result.strip():
                            raise TranslationError("El proveedor rechazó el texto o el par de idiomas")
                        translated.append(html.unescape(result))
                    result = " ".join(translated)
                self.store.put(key, result)
                self.last_error = None
                return result
            except TranslationError as error:
                self.last_error = type(error).__name__
                raise

    async def request(self, method, url, **kwargs):
        try:
            async with self.session.request(method, url, **kwargs) as response:
                if response.status in (429, 456):
                    self.blocked_until = time.monotonic() + 3600
                    raise QuotaError("Límite gratuito del proveedor alcanzado")
                if response.status != 200:
                    raise TranslationError(f"Proveedor no disponible (HTTP {response.status})")
                data = await response.json(content_type=None)
                if not isinstance(data, dict):
                    raise TranslationError("Respuesta del proveedor no válida")
                return data
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, TypeError) as error:
            raise TranslationError("No se pudo contactar con el proveedor") from error
