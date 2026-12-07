"""Permisos por idioma. No modificar permisos sin la confirmación del admin."""
import asyncio
import io
import json

import discord

from .config import BY_CODE, GENERAL_ID, LANGUAGES


def language_roles(guild):
    found = {}
    for language in LANGUAGES:
        matches = [role for role in guild.roles if role.name == language.role_name]
        if len(matches) > 1:
            raise ValueError(f"Hay roles duplicados: {language.role_name}")
        if matches:
            role = matches[0]
            if role.permissions.value or role.managed:
                raise ValueError(f"El rol {role.name} debe tener cero permisos globales y no ser administrado")
            found[language.code] = role
    return found


def restricted_overwrites(channel, guild, role):
    overwrites = {principal: discord.PermissionOverwrite.from_pair(*value.pair())
                  for principal, value in channel.overwrites.items()}
    # No eliminar reglas de otros roles sin revisión: detenerse si dan acceso.
    for principal, overwrite in overwrites.items():
        if principal.id not in {guild.default_role.id, guild.me.id, role.id}:
            if overwrite.view_channel is True:
                raise ValueError(f"#{channel.name} tiene acceso explícito para {principal.name}; revísalo primero")
    everyone = overwrites.get(guild.default_role, discord.PermissionOverwrite())
    everyone.view_channel = False
    overwrites[guild.default_role] = everyone
    reader = overwrites.get(role, discord.PermissionOverwrite())
    reader.view_channel = True
    reader.send_messages = True
    reader.read_message_history = True
    overwrites[role] = reader
    bot = overwrites.get(guild.me, discord.PermissionOverwrite())
    bot.view_channel = True
    bot.send_messages = True
    bot.read_message_history = True
    bot.embed_links = True
    overwrites[guild.me] = bot
    return overwrites


def configured(guild):
    try:
        roles = language_roles(guild)
        if len(roles) != len(LANGUAGES):
            return False
        for language in LANGUAGES:
            channel = guild.get_channel(language.channel_id)
            if not isinstance(channel, discord.TextChannel):
                return False
            if channel.overwrites_for(guild.default_role).view_channel is not False:
                return False
            if channel.overwrites_for(roles[language.code]).view_channel is not True:
                return False
            restricted_overwrites(channel, guild, roles[language.code])
            perms = channel.permissions_for(guild.me)
            if not (perms.view_channel and perms.send_messages and perms.embed_links and perms.read_message_history):
                return False
        return True
    except ValueError:
        return False


def snapshot(guild):
    result = {"guild_id": str(guild.id), "channels": []}
    for language in LANGUAGES:
        channel = guild.get_channel(language.channel_id)
        if not isinstance(channel, discord.TextChannel):
            raise ValueError(f"No se encontró el canal de {language.name}")
        rules = []
        for principal, overwrite in channel.overwrites.items():
            allow, deny = overwrite.pair()
            rules.append({"id": str(principal.id),
                          "type": "role" if isinstance(principal, discord.Role) else "member",
                          "allow": str(allow.value), "deny": str(deny.value)})
        result["channels"].append({"id": str(channel.id), "name": channel.name, "overwrites": rules})
    return result


class LanguageSelect(discord.ui.Select):
    def __init__(self, client):
        self.client = client
        super().__init__(placeholder="Elige tu idioma / Choose your language",
                         custom_id="tnt:language:v1", min_values=1, max_values=1,
                         options=[discord.SelectOption(label=lang.name, value=lang.code, emoji=lang.emoji)
                                  for lang in LANGUAGES])

    async def callback(self, interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        if interaction.guild_id != self.client.settings.guild_id or not self.client.active:
            await interaction.followup.send("El administrador debe completar /configurar primero.", ephemeral=True)
            return
        try:
            # Un solo cambio de idioma a la vez, sin sobrescribir otros roles del miembro.
            async with self.client.members_lock:
                guild = interaction.guild
                roles = language_roles(guild)
                member = await guild.fetch_member(interaction.user.id)
                chosen = roles[self.values[0]]
                if chosen >= guild.me.top_role:
                    raise ValueError("El rol del bot debe estar sobre los roles TNT")
                previous = [role for role in member.roles if role in roles.values() and role != chosen]
                if previous:
                    await member.remove_roles(*previous, reason="Cambio de idioma elegido por el usuario")
                try:
                    await member.add_roles(chosen, reason="Idioma elegido por el usuario")
                except discord.HTTPException:
                    if previous:
                        await member.add_roles(*previous, reason="Restaurar idioma tras error")
                    raise
            language = BY_CODE[self.values[0]]
            await interaction.followup.send(f"{language.emoji} **{language.name}** → <#{language.channel_id}>\n"
                                            "Puedes cambiar tu idioma aquí cuando quieras. / You can change it here anytime.",
                                            ephemeral=True)
        except (discord.HTTPException, ValueError, KeyError):
            await interaction.followup.send("No pude cambiar tu idioma. Pide al administrador revisar los permisos y la posición del rol del bot.",
                                            ephemeral=True)


class LanguagePanel(discord.ui.View):
    def __init__(self, client):
        super().__init__(timeout=None)
        self.add_item(LanguageSelect(client))


def panel_embed():
    embed = discord.Embed(title="🌍 TNT SUPER CLAN · Elige tu idioma",
                          description="**Choose your language · Wybierz język · Sprache wählen**\n"
                          "**Choisissez votre langue · Kies je taal · Dilini seç · Pasirink kalbą**\n\n"
                          "Selecciona abajo para abrir tu canal. Escribe allí: el bot llevará tu mensaje traducido a los demás idiomas.\n\n"
                          "Select below to open your channel. Write there: the bot translates your messages into the other language channels.\n\n"
                          "Las traducciones son automáticas y pueden contener errores. El texto se envía al proveedor de traducción.\n"
                          "Translations are automatic and may contain errors. Text is sent to the translation provider.",
                          color=0x38BDF8)
    embed.set_footer(text="Gratuito con cuota del proveedor · Free with provider limits")
    return embed


class SetupConfirmation(discord.ui.View):
    def __init__(self, client, owner_id):
        super().__init__(timeout=120)
        self.client, self.owner_id = client, owner_id

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id or not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("Solo el administrador que inició la configuración puede confirmar.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirmar roles y permisos", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        async with self.client.setup_lock:
            self.client.active = False
            originals = {}
            try:
                permissions = guild.me.guild_permissions
                if not (permissions.manage_roles and permissions.manage_channels):
                    raise ValueError("Faltan Gestionar roles y Gestionar canales en el bot")
                general = guild.get_channel(GENERAL_ID)
                if not isinstance(general, discord.TextChannel) or not general.permissions_for(guild.default_role).view_channel:
                    raise ValueError("#general debe ser visible para @everyone antes de configurar")
                bot_permissions = general.permissions_for(guild.me)
                if not (bot_permissions.view_channel and bot_permissions.send_messages and bot_permissions.read_message_history and bot_permissions.embed_links):
                    raise ValueError("El bot necesita ver, escribir, leer historial e insertar enlaces en #general")
                backup = snapshot(guild)
                # Guardar respaldo antes de cualquier modificación.
                self.client.store.meta("permission_backup", json.dumps(backup))
                roles = language_roles(guild)
                for language in LANGUAGES:
                    if language.code not in roles:
                        roles[language.code] = await guild.create_role(
                            name=language.role_name, permissions=discord.Permissions.none(),
                            reason="Canales de idiomas TNT: configuración confirmada por administrador")
                    if roles[language.code] >= guild.me.top_role:
                        raise ValueError("Coloca el rol del bot por encima de todos los roles TNT")
                # Validar las ocho propuestas antes de aplicar la primera.
                plans = []
                for language in LANGUAGES:
                    channel = guild.get_channel(language.channel_id)
                    plans.append((channel, restricted_overwrites(channel, guild, roles[language.code])))
                    originals[channel.id] = dict(channel.overwrites)
                for channel, overwrites in plans:
                    await channel.edit(overwrites=overwrites, reason="Canal por idioma: configuración confirmada")
                if not configured(guild):
                    raise ValueError("No se pudieron verificar los permisos finales")
                self.client.active = True
                await self.client.publish_panel(guild)
                for child in self.children:
                    child.disabled = True
                self.stop()
                await interaction.followup.send("Configurado. Cada miembro puede elegir su idioma en #general. "
                                                "Los administradores conservan acceso a todos los canales.", ephemeral=True,
                                                file=discord.File(io.BytesIO(json.dumps(backup, indent=2).encode()),
                                                                  filename="tnt-permisos-antes.json"))
            except (discord.HTTPException, ValueError) as error:
                failed = []
                for channel_id, overwrites in originals.items():
                    try:
                        await guild.get_channel(channel_id).edit(overwrites=overwrites, reason="Restauración tras fallo de configuración")
                    except discord.HTTPException:
                        failed.append(str(channel_id))
                self.client.active = configured(guild)
                detail = " Revisa manualmente: " + ", ".join(failed) if failed else " Los permisos anteriores fueron restaurados."
                await interaction.followup.send(f"No se completó la configuración: {error}.{detail}", ephemeral=True)
