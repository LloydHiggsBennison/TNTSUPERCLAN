import asyncio
import io
import logging
import time

import aiohttp
import discord
from discord import app_commands

from .access import LanguagePanel, SetupConfirmation, configured, panel_embed, snapshot
from .config import BY_CHANNEL, GENERAL_ID, LANGUAGES
from .storage import Store
from .translate import Translator, TranslationError, QuotaError, source_language

log = logging.getLogger(__name__)


class Bridge(discord.Client):
    def __init__(self, settings):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none(), max_messages=100)
        self.settings = settings
        self.store = Store(settings.database_path)
        self.tree = app_commands.CommandTree(self)
        self.guild_ref = discord.Object(id=settings.guild_id)
        self.queue = asyncio.Queue(maxsize=100)
        self.members_lock = asyncio.Lock()
        self.setup_lock = asyncio.Lock()
        self.active = False
        self.worker = None
        self.translator = None
        self.session = None
        self.last_warning = float("-inf")
        self.last_issue = None
        self.processed = 0
        self.failed = 0
        self.register_commands()

    def register_commands(self):
        @self.tree.command(name="configurar", description="Preparar roles, permisos y selector de idioma", guild=self.guild_ref)
        @app_commands.default_permissions(administrator=True)
        @app_commands.checks.has_permissions(administrator=True)
        async def setup(interaction: discord.Interaction):
            try:
                snapshot(interaction.guild)
            except ValueError as error:
                await interaction.response.send_message(str(error), ephemeral=True)
                return
            await interaction.response.send_message(
                "**Revisa antes de confirmar**\nSe crearán 8 roles `TNT · Idioma`, sin permisos globales.\n"
                "En los 8 canales de idiomas, @everyone perderá `Ver canal`; solo el rol del idioma y el bot recibirán acceso explícito.\n"
                "No se borran canales ni mensajes. Se publicará un selector en #general.\n"
                "Administradores: seguirán viendo todo. Los canales de voz y clips no se modifican.\n"
                "Los mensajes nuevos se enviarán al proveedor de traducción y se publicarán en los otros canales. "
                "La cuota gratuita puede agotarse. Descarga y conserva el respaldo que recibirás.",
                ephemeral=True, view=SetupConfirmation(self, interaction.user.id))

        @self.tree.command(name="panel", description="Publicar o recuperar el selector en general", guild=self.guild_ref)
        @app_commands.default_permissions(administrator=True)
        @app_commands.checks.has_permissions(administrator=True)
        async def panel(interaction: discord.Interaction):
            await interaction.response.defer(ephemeral=True)
            if not configured(interaction.guild):
                await interaction.followup.send("Primero completa /configurar.", ephemeral=True)
                return
            await self.publish_panel(interaction.guild)
            await interaction.followup.send(f"Selector disponible en <#{GENERAL_ID}>.", ephemeral=True)

        @self.tree.command(name="estado", description="Ver estado del traductor y límites gratuitos", guild=self.guild_ref)
        async def status(interaction: discord.Interaction):
            text = (f"**TNT Translator**\nPuente: {'activo' if self.active else 'pendiente de configuración'}\n"
                    f"Proveedor: {self.settings.provider}\nCola: {self.queue.qsize()}/100\n"
                    f"Copias publicadas desde el inicio: {self.processed}\nFallos desde el inicio: {self.failed}\n"
                    f"Último problema: {self.last_issue or 'ninguno'}\n\n"
                    "MyMemory: cuota gratuita compartida por IP; normalmente 5.000 caracteres/día sin email. "
                    "Cada destino consume cuota. No hay cambios automáticos a planes pagados. "
                    "Render gratuito puede reiniciar o suspender el servicio. "
                    "Un reinicio borra la caché y el seguimiento de copias; los roles y tu idioma se conservan en Discord.")
            await interaction.response.send_message(text, ephemeral=True)

        @self.tree.command(name="respaldo", description="Descargar permisos anteriores a la configuración", guild=self.guild_ref)
        @app_commands.default_permissions(administrator=True)
        @app_commands.checks.has_permissions(administrator=True)
        async def backup(interaction: discord.Interaction):
            text = self.store.meta("permission_backup")
            if text is None:
                await interaction.response.send_message("No hay respaldo local; Render lo elimina al reiniciar. Conserva el archivo entregado por /configurar.", ephemeral=True)
                return
            await interaction.response.send_message(ephemeral=True, file=discord.File(
                io.BytesIO(text.encode()), filename="tnt-permisos-antes.json"))

        @self.tree.error
        async def command_error(interaction, error):
            log.warning("Comando falló: %s", type(error).__name__)
            text = "No pude completar el comando. Revisa permisos y /estado."
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)

    async def setup_hook(self):
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20))
        self.translator = Translator(self.settings, self.store, self.session)
        self.add_view(LanguagePanel(self))
        await self.tree.sync(guild=self.guild_ref)
        self.worker = asyncio.create_task(self.process_queue(), name="translation-bridge")

    async def on_ready(self):
        guild = self.get_guild(self.settings.guild_id)
        self.active = bool(guild and configured(guild))
        log.info("Discord conectado. Puente configurado: %s", self.active)

    async def publish_panel(self, guild):
        channel = guild.get_channel(GENERAL_ID)
        if not isinstance(channel, discord.TextChannel):
            raise ValueError("No se encontró #general")
        # Recuperar el panel desde Discord después de reinicios, sin depender de disco.
        async for message in channel.history(limit=100):
            if message.author.id == self.user.id and any(
                getattr(component, "custom_id", None) == "tnt:language:v1"
                for row in message.components for component in row.children
            ):
                await message.edit(embed=panel_embed(), view=LanguagePanel(self))
                return
        await channel.send(embed=panel_embed(), view=LanguagePanel(self))

    def source_channel(self, guild_id, channel_id):
        return guild_id == self.settings.guild_id and channel_id in BY_CHANNEL

    async def enqueue(self, operation, channel_id, message_id):
        try:
            self.queue.put_nowait((operation, channel_id, message_id))
        except asyncio.QueueFull:
            self.failed += 1
            self.last_issue = "Cola llena: un mensaje no se pudo procesar"
            await self.warn("⚠️ Cola de traducción llena. Algunos mensajes no se han copiado. / Translation queue full.")

    async def on_message(self, message):
        if (self.active and message.guild and not message.author.bot and not message.webhook_id
                and self.source_channel(message.guild.id, message.channel.id)):
            await self.enqueue("upsert", message.channel.id, message.id)

    async def on_raw_message_edit(self, payload):
        if (self.active and self.source_channel(payload.guild_id, payload.channel_id)
                and "content" in payload.data):
            await self.enqueue("upsert", payload.channel_id, payload.message_id)

    async def on_raw_message_delete(self, payload):
        if self.source_channel(payload.guild_id, payload.channel_id):
            await self.enqueue("delete", payload.channel_id, payload.message_id)

    async def on_raw_bulk_message_delete(self, payload):
        if self.source_channel(payload.guild_id, payload.channel_id):
            for message_id in payload.message_ids:
                await self.enqueue("delete", payload.channel_id, message_id)

    async def process_queue(self):
        while True:
            operation, channel_id, message_id = await self.queue.get()
            try:
                if operation == "delete":
                    await self.delete_copies(message_id)
                elif self.active:
                    channel = self.get_channel(channel_id)
                    if channel:
                        try:
                            message = await channel.fetch_message(message_id)
                        except discord.NotFound:
                            await self.delete_copies(message_id)
                        else:
                            if not message.author.bot and not message.webhook_id:
                                await self.relay(message)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                # Nunca registrar contenido de mensajes, URLs del proveedor o secretos.
                self.failed += 1
                self.last_issue = type(error).__name__
                log.warning("Trabajo de traducción falló: %s", type(error).__name__)
                await self.warn("⚠️ No se pudo completar una traducción. El administrador puede revisar /estado.")
            finally:
                self.queue.task_done()

    async def relay(self, message):
        if not message.content.strip() and not message.attachments:
            return
        fallback = BY_CHANNEL[message.channel.id].code
        source = await asyncio.to_thread(source_language, message.content, fallback)
        existing = dict(self.store.copies(message.id))
        for language in LANGUAGES:
            if language.channel_id == message.channel.id:
                continue
            channel = message.guild.get_channel(language.channel_id)
            if not isinstance(channel, discord.TextChannel):
                self.failed += 1
                self.last_issue = f"Canal de destino ausente: {language.code}"
                continue
            try:
                translated = await self.translator.translate(message.content[:4000], source, language.code) if message.content.strip() else ""
                embed = self.translation_embed(message, translated, source, language)
                if channel.id in existing:
                    partial = channel.get_partial_message(existing[channel.id])
                    try:
                        await partial.edit(embed=embed, allowed_mentions=discord.AllowedMentions.none())
                    except discord.NotFound:
                        sent = await channel.send(embed=embed)
                        self.store.link(message.id, channel.id, sent.id)
                else:
                    sent = await channel.send(embed=embed)
                    self.store.link(message.id, channel.id, sent.id)
                self.processed += 1
            except (TranslationError, discord.HTTPException) as error:
                self.failed += 1
                self.last_issue = type(error).__name__
                # Una edición fallida nunca deja una traducción vieja como si fuera actual.
                if channel.id in existing:
                    try:
                        await channel.get_partial_message(existing[channel.id]).edit(
                            embed=discord.Embed(description="⚠️ Original editado; traducción no disponible. / Original edited; translation unavailable.\n"
                                                f"[Original]({message.jump_url})", color=0xF59E0B))
                    except discord.HTTPException:
                        pass
                await self.warn("⚠️ Traducción incompleta: cuota agotada, proveedor no disponible o permisos insuficientes. "
                                "No se activará ningún servicio de pago. / Translation incomplete; check /estado.")
                # El bloqueo del traductor evita llamadas adicionales al agotarse cuota.
                # Continuar permite invalidar todas las copias de una edición fallida.

    @staticmethod
    def translation_embed(message, text, source, language):
        description = discord.utils.escape_mentions(text) if text else "📎 Mensaje con archivo / Message with attachment"
        # Margen para pie y campos. El original puede abrirse desde el enlace.
        if len(description) > 3900:
            description = description[:3850] + "\n… [ver original / see original]"
        embed = discord.Embed(description=description, color=0x38BDF8, timestamp=message.created_at)
        embed.set_author(name=message.author.display_name[:200], icon_url=message.author.display_avatar.url)
        embed.add_field(name="Original", value=f"[#{message.channel.name}]({message.jump_url})", inline=True)
        if message.content.strip():
            original = discord.utils.escape_mentions(message.content)
            embed.add_field(name="Texto original / Original text", value=original[:1000] + ("…" if len(original) > 1000 else ""), inline=False)
        embed.set_footer(text=f"{source} → {language.code} · Traducción automática / Automatic translation")
        if message.attachments:
            embed.add_field(name="📎 Archivos / Attachments", value="Los archivos no se retransmiten en esta versión. / Files are not relayed in this version.", inline=False)
        return embed

    async def delete_copies(self, message_id):
        failed = False
        for channel_id, copy_id in self.store.copies(message_id):
            channel = self.get_channel(channel_id)
            if channel:
                try:
                    await channel.get_partial_message(copy_id).delete()
                except discord.NotFound:
                    pass
                except discord.HTTPException:
                    failed = True
                    self.last_issue = "No se pudo eliminar una copia"
        if not failed:
            self.store.forget(message_id)

    async def warn(self, text):
        if time.monotonic() - self.last_warning < 900:
            return
        self.last_warning = time.monotonic()
        channel = self.get_channel(GENERAL_ID)
        if channel:
            try:
                await channel.send(text)
            except discord.HTTPException:
                log.warning("No se pudo publicar aviso de servicio")

    async def close(self):
        if self.worker:
            self.worker.cancel()
            try:
                await self.worker
            except asyncio.CancelledError:
                pass
        if self.session:
            await self.session.close()
        self.store.close()
        await super().close()
