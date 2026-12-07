from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from tntbot.access import LanguagePanel, LanguageSelect, restricted_overwrites
from tntbot.bot import Bridge
from tntbot.config import LANGUAGES, Settings
from tntbot.translate import TranslationError


def settings():
    return Settings("", 1576672775475560698, 10000, "mymemory", ":memory:", "", "", "", True)


@pytest.mark.asyncio
async def test_panel_persists_and_has_exactly_eight_languages():
    client = Bridge(settings())
    view = LanguagePanel(client)
    assert view.is_persistent()
    assert [o.value for o in view.children[0].options] == [lang.code for lang in LANGUAGES]
    assert client.intents.message_content
    assert client.allowed_mentions.everyone is False
    await client.close()


@pytest.mark.asyncio
async def test_no_loops_or_other_guilds_or_general():
    client = Bridge(settings())
    client.active = True
    client.enqueue = AsyncMock()
    guild = SimpleNamespace(id=client.settings.guild_id)
    channel = SimpleNamespace(id=LANGUAGES[0].channel_id)
    msg = SimpleNamespace(guild=guild, channel=channel, author=SimpleNamespace(bot=True), webhook_id=None, id=1)
    await client.on_message(msg)
    msg.author.bot = False
    msg.webhook_id = 2
    await client.on_message(msg)
    msg.webhook_id = None
    guild.id = 999
    await client.on_message(msg)
    guild.id = client.settings.guild_id
    channel.id = 1576672776159494195
    await client.on_message(msg)
    client.enqueue.assert_not_awaited()
    channel.id = LANGUAGES[0].channel_id
    await client.on_message(msg)
    client.enqueue.assert_awaited_once_with("upsert", channel.id, 1)
    await client.close()


@pytest.mark.asyncio
async def test_failed_edit_invalidates_all_destinations():
    client = Bridge(settings())
    client.warn = AsyncMock()
    channels = {}
    for index, lang in enumerate(LANGUAGES[1:]):
        channel = AsyncMock(spec=discord.TextChannel)
        channel.id = lang.channel_id
        partial = SimpleNamespace(edit=AsyncMock())
        channel.get_partial_message = lambda _, partial=partial: partial
        channels[lang.channel_id] = channel
        client.store.link(100, lang.channel_id, index + 200)
    client.translator = SimpleNamespace(translate=AsyncMock(side_effect=TranslationError("offline")))
    message = SimpleNamespace(id=100, content="This message was edited for our next battle.",
                              channel=SimpleNamespace(id=LANGUAGES[0].channel_id),
                              guild=SimpleNamespace(get_channel=channels.get), attachments=[], jump_url="https://discord.com/channels/1/2/3")
    await client.relay(message)
    assert client.failed == 7
    for channel in channels.values():
        channel.get_partial_message(0).edit.assert_awaited_once()
    await client.close()


class Principal:
    def __init__(self, id, name="role"):
        self.id, self.name = id, name


def test_channel_permissions_deny_everyone_and_allow_selected_role_only():
    everyone, bot, selected = Principal(1), Principal(2), Principal(3)
    guild = SimpleNamespace(default_role=everyone, me=bot)
    original = discord.PermissionOverwrite(send_messages=True)
    channel = SimpleNamespace(overwrites={everyone: original}, name="español")
    result = restricted_overwrites(channel, guild, selected)
    assert result[everyone].view_channel is False
    assert result[selected].view_channel is True
    assert result[bot].view_channel is True
    assert original.view_channel is None
    other = Principal(4, "Other access")
    channel.overwrites[other] = discord.PermissionOverwrite(view_channel=True)
    with pytest.raises(ValueError, match="acceso explícito"):
        restricted_overwrites(channel, guild, selected)


class LanguageRole:
    def __init__(self, language, position=1):
        self.name, self.position = language.role_name, position
        self.permissions = discord.Permissions.none()
        self.managed = False

    def __ge__(self, other):
        return self.position >= other.position


@pytest.mark.asyncio
async def test_language_switch_removes_only_other_language_roles():
    client = Bridge(settings())
    client.active = True
    roles = [LanguageRole(lang) for lang in LANGUAGES]
    unrelated = object()
    member = SimpleNamespace(roles=[unrelated, roles[0]], remove_roles=AsyncMock(), add_roles=AsyncMock())
    guild = SimpleNamespace(roles=roles, me=SimpleNamespace(top_role=SimpleNamespace(position=10)),
                            fetch_member=AsyncMock(return_value=member))
    interaction = SimpleNamespace(guild_id=client.settings.guild_id, guild=guild,
                                  user=SimpleNamespace(id=123), response=SimpleNamespace(defer=AsyncMock()),
                                  followup=SimpleNamespace(send=AsyncMock()))
    selector = LanguageSelect(client)
    selector._values = [LANGUAGES[1].code]
    await selector.callback(interaction)
    member.remove_roles.assert_awaited_once_with(roles[0], reason="Cambio de idioma elegido por el usuario")
    member.add_roles.assert_awaited_once_with(roles[1], reason="Idioma elegido por el usuario")
    assert unrelated not in member.remove_roles.await_args.args
    await client.close()


@pytest.mark.asyncio
async def test_language_switch_restores_previous_role_if_add_fails():
    client = Bridge(settings())
    client.active = True
    roles = [LanguageRole(lang) for lang in LANGUAGES]
    error = discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "cannot add role")
    member = SimpleNamespace(roles=[roles[0]], remove_roles=AsyncMock(), add_roles=AsyncMock(side_effect=[error, None]))
    guild = SimpleNamespace(roles=roles, me=SimpleNamespace(top_role=SimpleNamespace(position=10)),
                            fetch_member=AsyncMock(return_value=member))
    interaction = SimpleNamespace(guild_id=client.settings.guild_id, guild=guild,
                                  user=SimpleNamespace(id=123), response=SimpleNamespace(defer=AsyncMock()),
                                  followup=SimpleNamespace(send=AsyncMock()))
    selector = LanguageSelect(client)
    selector._values = [LANGUAGES[1].code]
    await selector.callback(interaction)
    assert member.add_roles.await_args_list[1].args == (roles[0],)
    await client.close()
