
from flask import Flask, jsonify, request

app = Flask(__name__)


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


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
