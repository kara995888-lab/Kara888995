from flask import Flask, jsonify, request
from datetime import datetime, timezone
from threading import Lock

app = Flask(__name__)

# 临时内存数据，服务重启后清空
group_records = []
data_lock = Lock()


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

    with data_lock:
        existing = next(
            (item for item in group_records
             if item["group_id"] == group_id),
            None
        )

        if existing:
            existing.update(record)
            action = "updated"
        else:
            group_records.append(record)
            action = "created"

    return jsonify({
        "status": "ok",
        "action": action,
        "saved": record
    })


@app.route("/group-list", methods=["GET"])
def group_list():
    with data_lock:
        records = list(group_records)

    return jsonify({
        "status": "ok",
        "count": len(records),
        "records": records
    })


@app.route("/group-get", methods=["GET"])
def group_get():
    group_id = request.args.get("group_id")

    if not group_id:
        return jsonify({
            "status": "error",
            "message": "group_id is required"
        }), 400

    group_id = str(group_id)

    with data_lock:
        record = next(
            (
                item for item in group_records
                if item["group_id"] == group_id
            ),
            None
        )

    if not record:
        return jsonify({
            "status": "error",
            "message": "group not found"
        }), 404

    return jsonify({
        "status": "ok",
        "record": record
    })


# 按群组ID删除单条资料
@app.route("/group-delete", methods=["POST"])
def group_delete():
    data = request.get_json(silent=True) or {}
    group_id = data.get("group_id")

    if not group_id:
        return jsonify({
            "status": "error",
            "message": "group_id is required"
        }), 400

    group_id = str(group_id)

    with data_lock:
        existing = next(
            (
                item for item in group_records
                if item["group_id"] == group_id
            ),
            None
        )

        if not existing:
            return jsonify({
                "status": "error",
                "message": "group not found"
            }), 404

        group_records.remove(existing)

    return jsonify({
        "status": "ok",
        "action": "deleted",
        "deleted_group_id": group_id
    })
