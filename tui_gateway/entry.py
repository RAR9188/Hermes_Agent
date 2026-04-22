import json
import logging
import signal
import sys

from tui_gateway.server import dispatch, resolve_skin, write_json

signal.signal(signal.SIGPIPE, signal.SIG_DFL)
signal.signal(signal.SIGINT, signal.SIG_IGN)

logger = logging.getLogger(__name__)


def _register_shell_hooks() -> None:
    """Wire shell hooks declared in config.yaml.

    Mirrors gateway/run.py so the TUI's Python backend honors the same
    ``hooks:`` block as the CLI and the messaging gateway.  Without this
    call shell hooks silently never fire for TUI sessions even though
    they appear correctly registered at the CLI level.

    accept_hooks=False — register_from_config resolves the effective
    value from HERMES_ACCEPT_HOOKS / hooks_auto_accept itself.  Failures
    are logged but must never block TUI startup.
    """
    try:
        from hermes_cli.config import load_config
        from agent.shell_hooks import register_from_config
        register_from_config(load_config(), accept_hooks=False)
    except Exception:
        logger.debug(
            "shell-hook registration failed at tui_gateway startup",
            exc_info=True,
        )


def main():
    _register_shell_hooks()
    if not write_json({
        "jsonrpc": "2.0",
        "method": "event",
        "params": {"type": "gateway.ready", "payload": {"skin": resolve_skin()}},
    }):
        sys.exit(0)

    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue

        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            if not write_json({"jsonrpc": "2.0", "error": {"code": -32700, "message": "parse error"}, "id": None}):
                sys.exit(0)
            continue

        resp = dispatch(req)
        if resp is not None:
            if not write_json(resp):
                sys.exit(0)


if __name__ == "__main__":
    main()
