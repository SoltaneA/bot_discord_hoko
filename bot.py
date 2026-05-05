import asyncio
import os
import re
import time
from dataclasses import dataclass

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    token: str
    spoil_channel_id: int | None
    spoil_channel_name: str
    send_spoil_content: bool
    guild_cooldown_seconds: int
    dm_delay_seconds: float
    dm_max_per_event: int
    spoil_regex: re.Pattern[str]


def load_config() -> Config:
    load_dotenv()

    token = os.getenv("DISCORD_TOKEN", "")
    # Nettoyage: évite les erreurs classiques (espaces / guillemets lors du copier-coller)
    token = token.strip().strip('"').strip("'").strip()
    if not token:
        raise RuntimeError("DISCORD_TOKEN manquant. Copie .env.example -> .env et remplis DISCORD_TOKEN.")

    channel_id_raw = os.getenv("SPOIL_CHANNEL_ID", "").strip()
    channel_id = None
    if channel_id_raw:
        try:
            channel_id = int(channel_id_raw)
        except ValueError:
            raise RuntimeError("SPOIL_CHANNEL_ID invalide: doit être un entier (l'ID du salon).")

    channel_name = os.getenv("SPOIL_CHANNEL_NAME", "spoil").strip().lstrip("#") or "spoil"
    send_content = _env_bool("SEND_SPOIL_CONTENT", True)
    cooldown = _env_int("GUILD_COOLDOWN_SECONDS", 60)
    dm_delay = _env_float("DM_DELAY_SECONDS", 1.2)
    dm_max = _env_int("DM_MAX_PER_EVENT", 0)
    spoil_regex_raw = os.getenv("SPOIL_REGEX", r"\|\|.+?\|\|").strip() or r"\|\|.+?\|\|"

    try:
        spoil_regex = re.compile(spoil_regex_raw, re.DOTALL)
    except re.error as e:
        raise RuntimeError(f"SPOIL_REGEX invalide: {e}") from e

    return Config(
        token=token,
        spoil_channel_id=channel_id,
        spoil_channel_name=channel_name,
        send_spoil_content=send_content,
        guild_cooldown_seconds=max(0, cooldown),
        dm_delay_seconds=max(0.0, dm_delay),
        dm_max_per_event=max(0, dm_max),
        spoil_regex=spoil_regex,
    )


def is_spoiler_message(cfg: Config, message: discord.Message) -> bool:
    if not message.content:
        return False
    return bool(cfg.spoil_regex.search(message.content))


class SpoilBot(commands.Bot):
    def __init__(self, cfg: Config) -> None:
        intents = discord.Intents.default()
        intents.members = True

        super().__init__(command_prefix="!", intents=intents)
        self.cfg = cfg
        self._guild_last_alert: dict[int, float] = {}
        self._dm_lock = asyncio.Lock()

    async def setup_hook(self) -> None:
        self.add_command(self.ping)
        await self.tree.sync()

    @commands.command()
    async def ping(self, ctx: commands.Context) -> None:
        await ctx.reply("pong")


async def dm_all_members(
    *,
    bot: SpoilBot,
    guild: discord.Guild,
    text: str,
) -> tuple[int, int]:
    sent = 0
    failed = 0

    # On serialise les vagues d'envoi pour limiter la charge si plusieurs spoils arrivent.
    async with bot._dm_lock:
        count = 0

        async for member in guild.fetch_members(limit=None):
            if member.bot:
                continue

            if bot.cfg.dm_max_per_event and count >= bot.cfg.dm_max_per_event:
                break

            try:
                await member.send(text)
                sent += 1
            except (discord.Forbidden, discord.HTTPException):
                # Forbidden: MP fermés / pas d'autorisation
                # HTTPException: erreurs réseau / rate limit / etc (discord.py réessaie certaines)
                failed += 1

            count += 1
            if bot.cfg.dm_delay_seconds:
                await asyncio.sleep(bot.cfg.dm_delay_seconds)

    return sent, failed


def can_read_channel(me: discord.Member | discord.ClientUser, channel: discord.abc.GuildChannel) -> bool:
    perms = channel.permissions_for(me)  # type: ignore[arg-type]
    return perms.view_channel and perms.read_messages


cfg = load_config()
bot = SpoilBot(cfg)

def _interaction_in_spoil_channel(interaction: discord.Interaction, cfg: Config) -> bool:
    if cfg.spoil_channel_id is not None:
        return interaction.channel_id == cfg.spoil_channel_id
    ch = interaction.channel
    return isinstance(ch, discord.TextChannel) and ch.name.lower() == cfg.spoil_channel_name.lower()


@bot.tree.command(name="spoil", description="Alerte MP: un spoil a été publié dans ce salon.")
@app_commands.describe(message="Optionnel: petit contexte (pas le spoil lui-même).")
async def spoil(interaction: discord.Interaction, message: str | None = None) -> None:
    if interaction.user and interaction.user.bot:
        return

    if interaction.guild is None:
        await interaction.response.send_message("Commande utilisable uniquement sur un serveur.", ephemeral=True)
        return

    # Admin only
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("Seuls les administrateurs peuvent utiliser cette commande.", ephemeral=True)
        return

    if not _interaction_in_spoil_channel(interaction, bot.cfg):
        await interaction.response.send_message("Cette commande ne marche que dans le salon spoil configuré.", ephemeral=True)
        return

    guild = interaction.guild

    me = guild.me
    if me is None and bot.user is not None:
        me = guild.get_member(bot.user.id)
    if me is None:
        await interaction.response.send_message("Impossible de vérifier les permissions du bot.", ephemeral=True)
        return

    channel = interaction.channel
    if isinstance(channel, discord.TextChannel) and not can_read_channel(me, channel):
        await interaction.response.send_message("Je n'ai pas accès à ce salon.", ephemeral=True)
        return

    now = time.monotonic()
    last = bot._guild_last_alert.get(guild.id, 0.0)
    if bot.cfg.guild_cooldown_seconds and (now - last) < bot.cfg.guild_cooldown_seconds:
        await interaction.response.send_message(
            f"Cooldown actif. Réessaie dans {int(bot.cfg.guild_cooldown_seconds - (now - last))}s.",
            ephemeral=True,
        )
        return
    bot._guild_last_alert[guild.id] = now

    await interaction.response.defer(ephemeral=True, thinking=True)

    # Message DM demandé (à l'identique du modèle)
    channel_id = interaction.channel_id or bot.cfg.spoil_channel_id
    channel_link = f"<#{channel_id}>" if channel_id else "le salon spoil"
    dm_text = (
        f"**Un nouveau spoil a été publié sur le serveur {guild.name} dans {channel_link}. "
        "Si tu souhaites soutenir le serveur, pense à aller mettre une réaction.**\n\n"
        "__Si jamais tu ne souhaites plus recevoir les actualités du serveur, pense à bloquer le bot.__"
    )

    sent, failed = await dm_all_members(bot=bot, guild=guild, text=dm_text)
    await interaction.followup.send(f"MP envoyés: {sent} | échecs (MP fermés/erreurs): {failed}", ephemeral=True)


@bot.event
async def on_ready() -> None:
    assert bot.user is not None
    print(f"Connecté en tant que {bot.user} (id={bot.user.id})")


bot.run(cfg.token)
