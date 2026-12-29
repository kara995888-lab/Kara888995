
import os
import asyncio
import hmac
from pathlib import Path

from flask import Flask, request, jsonify, Response
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

app = Flask(__name__)

API_ID = int(os.environ.get("TG_API_ID", "0"))
API_HASH = os.environ.get("TG_API_HASH", "")
ACCESS_TOKEN = os.environ.get("CONNECTOR_ACCESS_TOKEN", "")

SESSION_DIR = Path(os.environ.get("SESSION_DIR", "/tmp"))
SESSION_DIR.mkdir(parents=True, exist_ok=True)
SESSION_NAME = str(SESSION_DIR / "telegram_user")

pending = {}


def authorized():
    token = request.headers.get("Authorization", "")
    expected = f"Bearer {ACCESS_TOKEN}"
    return bool(ACCESS_TOKEN) and hmac.compare_digest(token, expected)


def check_config():
    if not API_ID or not API_HASH or not ACCESS_TOKEN:
        raise RuntimeError("Server environment is not configured")


async def run_client(action):
    check_config()
    client = TelegramClient(SESSION_NAME, API_ID, API_HASH)
    await client.connect()
    try:
        return await action(client)
    finally:
        await client.disconnect()


@app.after_request
def security_headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.route("/")
def home():
    return jsonify({
        "status": "ok",
        "service": "telegram-user-connector"
    })


@app.route("/login")
def login():
    page = r"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>Telegram Connector Login</title>
<style>
body {
    font-family: Arial, sans-serif;
    padding: 22px;
    max-width: 480px;
    margin: auto;
    background: #f5f6f8;
}
.box {
    background: white;
    padding: 20px;
    border-radius: 12px;
}
input, button {
    width: 100%;
    box-sizing: border-box;
    padding: 13px;
    margin-top: 12px;
    border-radius: 7px;
    font-size: 16px;
}
input {
    border: 1px solid #ccc;
}
button {
    border: 0;
    background: #1688e8;
    color: white;
}
#result {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    margin-top: 18px;
}
</style>
</head>
<body>
<div class="box">
<h2>Telegram 用户连接</h2>

<input id="token" type="password"
placeholder="Connector Access Token"
autocomplete="off">

<input id="phone" type="tel"
placeholder="Telegram 手机号，例如 +855...">

<button onclick="startLogin()">1. 获取验证码</button>

<input id="code" type="text"
placeholder="输入 Telegram 验证码"
autocomplete="one-time-code">

<input id="password" type="password"
placeholder="两步验证密码（如有）"
autocomplete="off">

<button onclick="finishLogin()">2. 完成登录</button>

<button onclick="checkStatus()">3. 检查连接状态</button>

<pre id="result"></pre>
</div>

<script>
function getToken() {
    return document.getElementById("token").value.trim();
}

async function api(path, method, data) {
    const token = getToken();

    if (!token) {
        throw new Error("请先输入 Connector Access Token");
    }

    const response = await fetch(path, {
        method: method,
        cache: "no-store",
        headers: {
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json"
        },
        body: data ? JSON.stringify(data) : undefined
    });

    const result = await response.json();

    if (!response.ok) {
        throw new Error(
            "HTTP " + response.status + "\n" +
            JSON.stringify(result, null, 2)
        );
    }

    return result;
}

async function startLogin() {
    const result = document.getElementById("result");
    const phone = document.getElementById("phone").value.trim();

    if (!phone) {
        result.textContent = "请填写 Telegram 手机号";
        return;
    }

    result.textContent = "正在请求验证码...";

    try {
        const data = await api("/auth/start", "POST", {
            phone: phone
        });

        result.textContent = JSON.stringify(data, null, 2);
    } catch (error) {
        result.textContent = "请求失败：\n" + error.message;
    }
}

async function finishLogin() {
    const result = document.getElementById("result");
    const code = document.getElementById("code").value.trim();
    const password = document.getElementById("password").value;

    if (!code) {
        result.textContent = "请填写 Telegram 验证码";
        return;
    }

    result.textContent = "正在完成登录...";

    try {
        const data = await api("/auth/finish", "POST", {
            code: code,
            password: password
        });

        result.textContent = JSON.stringify(data, null, 2);
    } catch (error) {
        result.textContent = "登录失败：\n" + error.message;
    }
}

async function checkStatus() {
    const result = document.getElementById("result");
    result.textContent = "正在检查...";

    try {
        const data = await api("/auth/status", "GET");
        result.textContent = JSON.stringify(data, null, 2);
    } catch (error) {
        result.textContent = "检查失败：\n" + error.message;
    }
}
</script>
</body>
</html>
"""
    return Response(page, content_type="text/html; charset=utf-8")


@app.route("/auth/start", methods=["POST"])
def auth_start():
    if not authorized():
        return jsonify({"error": "unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    phone = str(data.get("phone", "")).strip()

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
        return jsonify(asyncio.run(run_client(action)))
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
    code = str(data.get("code", "")).strip()
    password = str(data.get("password", ""))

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
        return jsonify(asyncio.run(run_client(action)))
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
