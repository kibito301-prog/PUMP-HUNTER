import importlib
import logging
import sys
import threading
import time

from .config import load

BOT_NAMES = ["wyckoff", "orderflow", "momentum", "volume", "squeeze", "volatility", "intelligence"]
log = logging.getLogger("main")


def _guard(name, fn):
    """Reinicia el hilo si falla (p. ej. caída temporal de red o Redis)."""
    while True:
        try:
            fn()
        except Exception as e:
            log.error("[%s] hilo caído: %s: %s. Reintento en 15s", name, type(e).__name__, e)
            time.sleep(15)


def run_all(cfg):
    """Los 5 bots + Master en un solo servicio (ahorra memoria y coste en Railway)."""
    from .master import run_master
    from .runner import run_bot

    log.info("SERVICE=all: arrancando 7 bots + master en un solo proceso")
    for name in BOT_NAMES:
        mod = importlib.import_module(f"app.bots.{name}")
        threading.Thread(target=_guard, args=(name, lambda m=mod: run_bot(cfg, m)),
                         name=name, daemon=True).start()
        time.sleep(4)  # escalonar para no saturar la API del exchange
    threading.Thread(target=_guard, args=("master", lambda: run_master(cfg)),
                     name="master", daemon=True).start()
    while True:
        time.sleep(60)


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load()
    if cfg.service == "all":
        run_all(cfg)
    elif cfg.service == "master":
        from .master import run_master
        run_master(cfg)
    elif cfg.service in BOT_NAMES:
        from .runner import run_bot
        run_bot(cfg, importlib.import_module(f"app.bots.{cfg.service}"))
    else:
        logging.error("SERVICE inválido: %r. Usa: all, master o uno de %s",
                      cfg.service, ", ".join(BOT_NAMES))
        sys.exit(1)


if __name__ == "__main__":
    main()
