import asyncio
import logging

from aiohttp import web
from dotenv import load_dotenv

from .bot import Bridge
from .config import Settings


async def main():
    load_dotenv()
    settings = Settings.from_env()
    client = Bridge(settings)

    async def health(request):
        # Liveness para Render/cron; un inicio del Gateway puede tardar unos segundos.
        return web.json_response({"service": "tnt-translator", "alive": True,
                                  "discord_connected": client.is_ready(),
                                  "bridge_configured": client.active,
                                  "dry_run": settings.dry_run})

    async def ready(request):
        ready_now = client.is_ready() and client.active
        return web.json_response({"ready": ready_now}, status=200 if ready_now else 503)

    app = web.Application()
    app.router.add_get("/health", health)
    app.router.add_get("/ready", ready)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", settings.port).start()
    logging.info("HTTP disponible; modo de prueba: %s", settings.dry_run)
    try:
        if settings.dry_run:
            await asyncio.Event().wait()
        else:
            await client.start(settings.token)
    finally:
        await client.close()
        await runner.cleanup()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(main())
