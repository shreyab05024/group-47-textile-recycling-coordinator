"""Flask entry point for the Group 47 recycling coordinator."""
import logging
import os
import secrets
from pathlib import Path

from flask import Flask, jsonify, render_template, request, session

from policy import CompatibilityPolicy, RuleError
from store import BatchStore, StorageError
from conversation import confirmation, execute, reply
from interpretation import OllamaInterpreter, interpret_demo

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def create_app(config=None):
    """Build the Flask app with an overridable interpreter and data file."""
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32),
        INTERPRETER=os.environ.get("INTERPRETER", "demo"),
        OLLAMA_URL=os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"),
        OLLAMA_MODEL=os.environ.get("OLLAMA_MODEL", "qwen3:4b-instruct-2507-q4_K_M"),
        BATCH_DATA_FILE=os.environ.get("BATCH_DATA_FILE", str(Path(__file__).parent / "data" / "records.json")),
        POLICY_FILE=os.environ.get("POLICY_FILE", str(Path(__file__).parent / "config" / "compatibility.json")),
        OLLAMA_TIMEOUT=float(os.environ.get("OLLAMA_TIMEOUT", "30")),
        MAX_CONTENT_LENGTH=8192,
    )
    if config:
        app.config.update(config)
    mode = app.config["INTERPRETER"]
    if mode not in {"ollama", "demo"}:
        raise ValueError("INTERPRETER must be ollama or demo.")
    if not app.testing and not logging.getLogger().handlers:
        logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    if not os.environ.get("FLASK_SECRET_KEY") and not (config and "SECRET_KEY" in config):
        app.logger.warning("FLASK_SECRET_KEY is not set. A random key was generated, so chat sessions end when the server restarts.")
    policy = CompatibilityPolicy.from_file(app.config["POLICY_FILE"])
    store = BatchStore(app.config["BATCH_DATA_FILE"], policy)
    ollama = OllamaInterpreter(app.config["OLLAMA_URL"], app.config["OLLAMA_MODEL"], app.config["OLLAMA_TIMEOUT"])

    @app.get("/")
    def index():
        return render_template("index.html", interpreter=mode)

    @app.get("/health")
    def health():
        """Report whether the record file is readable. Used by the UI badge and by the demo scripts."""
        try:
            store.overview()
            storage = "ok"
        except StorageError:
            storage = "unavailable"
        return jsonify(status="ok" if storage == "ok" else "degraded", storage=storage, interpreter=mode)

    @app.get("/records")
    def records():
        try:
            snapshot = store.overview().to_dict()
        except StorageError:
            app.logger.exception("Records could not be read")
            return jsonify(reply("failed", "Records are temporarily unavailable.")), 503
        return jsonify(batches=list(snapshot["batches"].values()), output_lots=list(snapshot["output_lots"].values()))

    @app.get("/trace/<identifier>")
    def trace(identifier):
        identifier = identifier.strip().upper()
        kind = request.args.get("kind")
        if kind not in (None, "batch", "lot"):
            return jsonify(reply("failed", "Trace kind must be batch or lot.")), 400
        try:
            if (kind or store.trace_kind(identifier)) == "lot":
                lot, sources = store.trace(identifier)
                items = ", ".join(f"{batch.id} ({batch.weight_kg:g} kg received)" for batch in sources)
                text = f"{lot.id} traces back to {items}. Total original input weight: {lot.total_input_weight_kg:g} kg."
                return jsonify(kind="lot", status="success", message=text, lot=lot.to_dict(), batches=[b.to_dict() for b in sources])
            batch, lots = store.trace_batch(identifier)
        except RuleError as exc:
            return jsonify(reply("failed", str(exc))), 404
        except StorageError as exc:
            app.logger.error("Storage failure: %s", exc)
            return jsonify(reply("failed", str(exc))), 503
        received = f"{batch.id} ({batch.weight_kg:g} kg received)"
        if lots:
            text = f"{received} was consumed into {', '.join(lot.id for lot in lots)}."
        else:
            text = f"{received} has not gone into an output lot. Status: {batch.status.label}."
        return jsonify(kind="batch", status="success", message=text, batch=batch.to_dict(), lots=[lot.to_dict() for lot in lots])

    @app.post("/chat/clear")
    def clear_chat():
        session.pop("dialogue", None)
        return "", 204

    @app.post("/chat")
    def chat():
        body = request.get_json(silent=True)
        message = body.get("message") if isinstance(body, dict) else None
        if not isinstance(message, str) or not message.strip() or len(message) > 1000:
            return jsonify(reply("failed", "Enter a message between 1 and 1,000 characters.")), 400
        message = message.strip()
        state = dict(session.get("dialogue", {}))
        interpretation = "session"
        try:
            result = confirmation(message, state, store)
            if result is None:
                state.pop("pending", None)
                if mode == "demo":
                    interpretation = "demo"
                    action = interpret_demo(message)
                else:
                    try:
                        interpretation = "ollama"
                        action = ollama(message)
                    except RuntimeError:
                        app.logger.warning("Ollama unavailable or returned an invalid request. Using the demo interpreter.")
                        interpretation = "fallback"
                        action = interpret_demo(message)
                result = execute(message, action, state, store)
        except RuleError as exc:
            result = reply("failed", str(exc))
        except StorageError as exc:
            app.logger.error("Storage failure: %s", exc)
            result = reply("failed", str(exc))
        except (OSError, ValueError, TypeError, KeyError):
            app.logger.exception("Chat operation failed")
            result = reply("failed", "The request could not be completed. Please try again.")
        session["dialogue"] = state
        app.logger.info("chat interpreter=%s status=%s", interpretation, result["status"])
        return jsonify(**result, interpreter=interpretation)

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify(reply("failed", "The request is too large. Enter a message of at most 1,000 characters.")), 413

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify(reply("failed", "Not found.")), 404

    @app.errorhandler(405)
    def wrong_method(_error):
        return jsonify(reply("failed", "Method not allowed.")), 405

    @app.errorhandler(500)
    def server_error(_error):
        return jsonify(reply("failed", "The request could not be completed. Nothing was reported as done.")), 500

    return app


if __name__ == "__main__":
    create_app().run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5179")))
