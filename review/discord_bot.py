import os

from .core import Demo, analyze, parse


def summarize(content, engine=None):
    result = analyze(parse("submitted.txt", content.encode()), engine or Demo())
    first = result["first_alert"]
    alert = f"advisory alert at turn {first}" if first is not None else "no advisory alert"
    return (f"{result['mode']} | {result['message_count']} turns | {alert} | "
            f"peak score {result['overall_score']:.2f} | threshold {result['threshold']:.2f}. Human review required.")


def main():
    import discord
    from discord import app_commands

    guild = discord.Object(id=int(os.environ["DISCORD_GUILD_ID"]))
    client = discord.Client(intents=discord.Intents.none())
    tree = app_commands.CommandTree(client)
    checkpoint = os.getenv("REVIEW_CHECKPOINT")
    engine = None
    if checkpoint:
        from .ml import Predictor
        engine = Predictor(checkpoint)

    @tree.command(name="review_chat", description="Review authorized Speaker: message text", guild=guild)
    @app_commands.default_permissions(manage_messages=True)
    async def review_chat(interaction: discord.Interaction, transcript: str):
        if interaction.guild_id != guild.id or not interaction.permissions.manage_messages:
            await interaction.response.send_message("This command is restricted to moderators in the configured server.", ephemeral=True)
            return
        import asyncio
        await interaction.response.defer(ephemeral=True)
        try:
            result = await asyncio.to_thread(summarize, transcript, engine)
        except ValueError as error:
            result = str(error)
        await interaction.followup.send(result, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @client.event
    async def on_ready():
        await tree.sync(guild=guild)

    client.run(os.environ["DISCORD_TOKEN"])


if __name__ == "__main__":
    main()
