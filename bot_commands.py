"""Shared Telegram bot command menu — MGB MUSIC API."""


def setup_bot_commands(client):
    from pyrogram.types import BotCommand
    commands = [
        BotCommand("start", "🚀 Get your MGB MUSIC API token & links"),
        BotCommand("search", "🔍 Search any song right in chat"),
        BotCommand("trending", "🔥 Top trending music tracks"),
        BotCommand("suggest", "✨ Get related song suggestions"),
        BotCommand("menu", "📋 Open main interactive menu"),
        BotCommand("api", "🌐 View all API endpoints & website"),
        BotCommand("status", "📊 Check your daily quota & usage"),
        BotCommand("token", "🔑 View your active API token"),
        BotCommand("revoke", "🔄 Revoke & regenerate your API token"),
        BotCommand("ping", "🏓 Check bot latency & uptime"),
        BotCommand("help", "❓ Full help, docs & support links"),
    ]
    try:
        client.set_bot_commands(commands)
        print("✅ MGB MUSIC API bot commands set successfully")
    except Exception as e:
        print(f"⚠️ Failed to set bot commands: {e}")
