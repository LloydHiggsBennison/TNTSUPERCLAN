import asyncio
from types import SimpleNamespace

import pytest

from tntbot.storage import Store
from tntbot.translate import Translator, TranslationError, QuotaError, source_language, chunks_utf8


def test_utf8_chunks_are_lossless_and_below_provider_limit():
    text = "Español 🌍 Türkçe Lietuvių " * 100
    chunks = chunks_utf8(text)
    assert "".join(chunks) == text
    assert all(len(chunk.encode()) <= 450 for chunk in chunks)


def test_detection_and_short_message_fallback():
    assert source_language("This is a message about our next battle tomorrow morning.", "es") == "en"
    assert source_language("Vamos a organizar nuestra próxima batalla mañana por la tarde.", "en") == "es"
    assert source_language("ok", "pl") == "pl"
    assert source_language("https://example.org/abcde", "lt") == "lt"


def translator(store):
    settings = SimpleNamespace(provider="mymemory", email="")
    return Translator(settings, store, None)


@pytest.mark.asyncio
async def test_concurrent_cache_hits_bill_once_and_do_not_cross_language():
    store = Store(":memory:")
    service = translator(store)
    calls = []

    async def request(method, url, **kwargs):
        calls.append(kwargs["params"]["langpair"])
        await asyncio.sleep(0)
        return {"responseStatus": 200, "responseData": {"translatedText": "Hola &amp; amigos"}}

    service.request = request
    results = await asyncio.gather(*[service.translate("Hello friends", "en", "es") for _ in range(20)])
    assert results == ["Hola & amigos"] * 20
    assert calls == ["en|es"]
    await service.translate("Hello friends", "en", "de")
    assert calls == ["en|es", "en|de"]
    store.close()


@pytest.mark.asyncio
async def test_quota_error_is_not_cached_or_forwarded_as_translation():
    store = Store(":memory:")
    service = translator(store)
    calls = []

    async def request(*args, **kwargs):
        calls.append(True)
        return {"responseStatus": 429, "quotaFinished": True,
                "responseData": {"translatedText": "MYMEMORY WARNING: quota exceeded"}}

    service.request = request
    for _ in range(2):
        with pytest.raises(QuotaError):
            await service.translate("Hello friends", "en", "es")
    assert len(calls) == 1
    assert store.get(store.cache_key("mymemory", "en", "es", "Hello friends")) is None
    assert await service.translate("Hola", "es", "es") == "Hola"
    store.close()


def test_copy_tracking_survives_process_restart(tmp_path):
    path = tmp_path / "test.sqlite3"
    first = Store(path)
    first.link(123, 456, 789)
    first.close()
    second = Store(path)
    assert second.copies(123) == [(456, 789)]
    second.forget(123)
    assert second.copies(123) == []
    second.close()


@pytest.mark.asyncio
async def test_malformed_provider_response_becomes_controlled_error():
    store = Store(":memory:")
    service = translator(store)

    async def request(*args, **kwargs):
        return {"responseStatus": None, "responseData": None}

    service.request = request
    with pytest.raises(TranslationError, match="no válida"):
        await service.translate("Hello friends", "en", "es")
    store.close()
