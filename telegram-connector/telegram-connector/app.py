
import os
import asyncio
import hmac
from pathlib import Path

from flask import Flask, request, jsonify
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

app = Flask(__name__)

# Telegram API 配置
API_ID = int(os.environ.get("TG_API_ID", "0"))
API_HASH = os.environ.get("TG_API_HASH", "")
ACCESS_TOKEN = os.environ.get("CONNECTOR_ACCESS_TOKEN", "")

# Session 保存目录
SESSION_DIR = Path(os.environ.get("SESSION_DIR", "/tmp"))
SESSION_DIR.mkdir(parents=True, exist_ok=True)

SESSION_NAME = str(SESSION_DIR / "telegram_user")

pending = {}


def authorized():
    token = request.headers.get("Authorization", "")
    expected = f"Bearer {ACCESS_TOKEN}"

    return (
        bool(ACCESS_TOKEN)
        and hmac.compare_digest(token, expected)
    )


def check_config():
    if not API_ID or not API_HASH or not ACCESS_TOKEN:
        raise RuntimeError("Server environment is not configured")


async def run_client(action):
    check_config()

    client = TelegramClient(
        SESSION_NAME,
        API_ID,
        API_HASH
    )

    await client.connect()

    try:
        return await action(client)
    finally:
        await client.disconnect()


@app.route("/")
def home():
    return jsonify({
        "status": "ok",
        "service": "telegram-user-connector"
    })


@app.route("/auth/start", methods=["POST"])
def auth_start():
    if not authorized():
        return jsonify({"error": "unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    phone = data.get("phone", "").strip()

    if not phone:
        return jsonify({"error": "phone_required"}), 400

    async def action(client):
        if await client.is_user_authorized():
            return {"status": "already_connected"}

        sent = await client.send_code_request(phone)

        pending["phone"] = phone
        pending["phone_code_hash"] = sent.phone_code_hash

        return {"status": "code_requested"}

    try:
        result = asyncio.run(run_client(action))
        return jsonify(result)

    except Exception:
        app.logger.exception("Authentication start failed")
        return jsonify({"error": "request_failed"}), 400


@app.route("/auth/finish", methods=["POST"])
def auth_finish():
    if not authorized():
        return jsonify({"error": "unauthorized"}), 401

    if not pending.get("phone_code_hash"):
        return jsonify({"error": "request_code_first"}), 400

    data = request.get_json(silent=True) or {}
    code = data.get("code", "").strip()
    password = data.get("password", "")

    if not code:
        return jsonify({"error": "code_required"}), 400

    async def action(client):
        try:
            await client.sign_in(
                phone=pending["phone"],
                code=code,
                phone_code_hash=pending["phone_code_hash"]
            )

        except SessionPasswordNeededError:
            if not password:
                return {"status": "password_required"}

            await client.sign_in(password=password)

        me = await client.get_me()
        pending.clear()

        return {
            "status": "connected",
            "user_id": me.id,
            "username": me.username
        }

    try:
        result = asyncio.run(run_client(action))
        return jsonify(result)

    except Exception:
        app.logger.exception("Authentication finish failed")
        return jsonify({"error": "authentication_failed"}), 400


@app.route("/auth/status")
def auth_status():
    if not authorized():
        return jsonify({"error": "unauthorized"}), 401

    async def action(client):
        if not await client.is_user_authorized():
            return {"status": "not_connected"}

        me = await client.get_me()

        return {
            "status": "connected",
            "user_id": me.id,
            "username": me.username
        }

    try:
        return jsonify(asyncio.run(run_client(action)))

    except Exception:
        app.logger.exception("Status check failed")
        return jsonify({"error": "status_check_failed"}), 400


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "10000"))
    )
