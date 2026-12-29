
import os
import requests
from flask import Flask, jsonify, request
from datetime import datetime, timezone

app = Flask(__name__)

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_SECRET_KEY = os.environ.get("SUPABASE_SECRET_KEY", "")


def supabase_request(method, path, **kwargs):
    if not SUPABASE_URL or not SUPABASE_SECRET_KEY:
        raise RuntimeError("Supabase environment variables are missing")

    headers = {
        "apikey": SUPABASE_SECRET_KEY,
        "Authorization": f"Bearer {SUPABASE_SECRET_KEY}",
        "Content-Type": "application/json"
    }

    extra_headers = kwargs.pop("headers", {})
    headers.update(extra_headers)

    response = requests.request(
        method,
        f"{SUPABASE_URL}/rest/v1/{path}",
        headers=headers,
        timeout=20,
        **kwargs
    )

    if not response.ok:
        error_detail = response.text[:1000]

        app.logger.error(
            "Supabase HTTP error: status=%s, detail=%s",
            response.status_code,
            error_detail
        )

        raise RuntimeError(
            f"Supabase request failed: HTTP {response.status_code}"
        )

    if response.text:
        return response.json()

    return None


@app.route("/")
def home():
    return jsonify({
        "status": "ok",
        "project": "group-framework-v1"
    })


@app.route("/tbc-test", methods=["POST"])
def tbc_test():
    data = request.get_json(silent=True) or {}

    return jsonify({
        "status": "ok",
        "received": data,
        "source": "render"
    })


@app.route("/group-save", methods=["POST"])
def group_save():
    data = request.get_json(silent=True) or {}

    group_name = data.get("group_name")
    group_id = data.get("group_id")

    if not group_name or not group_id:
        return jsonify({
            "status": "error",
            "message": "group_name and group_id are required"
        }), 400

    group_id = str(group_id)

    record = {
        "group_name": str(group_name),
        "group_id": group_id,
        "test_time": datetime.now(timezone.utc).isoformat()
    }

    try:
        result = supabase_request(
            "POST",
            "group_records",
            params={"on_conflict": "group_id"},
            json=record,
            headers={
                "Prefer": "resolution=merge-duplicates,return=representation"
            }
        )

        return jsonify({
            "status": "ok",
            "action": "saved",
            "saved": result[0] if result else record
        })

    except Exception:
        app.logger.exception("Group save failed")
        return jsonify({
            "status": "error",
            "message": "database save failed"
        }), 500


@app.route("/group-list", methods=["GET"])
def group_list():
    try:
        records = supabase_request(
            "GET",
            "group_records",
            params={
                "select": "group_id,group_name,test_time",
                "order": "test_time.desc"
            }
        )

        return jsonify({
            "status": "ok",
            "count": len(records),
            "records": records
        })

    except Exception:
        app.logger.exception("Group list failed")
        return jsonify({
            "status": "error",
            "message": "database query failed"
        }), 500


@app.route("/group-get", methods=["GET"])
def group_get():
    group_id = request.args.get("group_id")

    if not group_id:
        return jsonify({
            "status": "error",
            "message": "group_id is required"
        }), 400

    try:
        records = supabase_request(
            "GET",
            "group_records",
            params={
                "select": "group_id,group_name,test_time",
                "group_id": f"eq.{group_id}",
                "limit": "1"
            }
        )

        if not records:
            return jsonify({
                "status": "error",
                "message": "group not found"
            }), 404

        return jsonify({
            "status": "ok",
            "record": records[0]
        })

    except Exception:
        app.logger.exception("Group get failed")
        return jsonify({
            "status": "error",
            "message": "database query failed"
        }), 500


@app.route("/group-delete", methods=["POST"])
def group_delete():
    data = request.get_json(silent=True) or {}
    group_id = data.get("group_id")

    if not group_id:
        return jsonify({
            "status": "error",
            "message": "group_id is required"
        }), 400

    try:
        records = supabase_request(
            "GET",
            "group_records",
            params={
                "select": "group_id",
                "group_id": f"eq.{group_id}",
                "limit": "1"
            }
        )

        if not records:
            return jsonify({
                "status": "error",
                "message": "group not found"
            }), 404

        supabase_request(
            "DELETE",
            "group_records",
            params={"group_id": f"eq.{group_id}"}
        )

        return jsonify({
            "status": "ok",
            "action": "deleted",
            "deleted_group_id": str(group_id)
        })

    except Exception:
        app.logger.exception("Group delete failed")
        return jsonify({
            "status": "error",
            "message": "database delete failed"
        }), 500


