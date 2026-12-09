import json
import time

import redis


class Store:
    def __init__(self, url):
        self.r = redis.Redis.from_url(
            url, decode_responses=True, socket_timeout=10,
            socket_connect_timeout=10, health_check_interval=30,
        )

    def put_report(self, bot, symbol, report, ttl):
        key = f"report:{bot}"
        pipe = self.r.pipeline()
        pipe.hset(key, symbol, json.dumps(report))
        pipe.expire(key, ttl)
        pipe.execute()

    def get_reports(self, bot):
        raw = self.r.hgetall(f"report:{bot}")
        out = {}
        for sym, val in raw.items():
            try:
                out[sym] = json.loads(val)
            except ValueError:
                continue
        return out

    def heartbeat(self, bot, info, ttl=600):
        self.r.set(f"hb:{bot}", json.dumps({"ts": time.time(), **info}), ex=ttl)

    def alive(self, bot):
        return self.r.exists(f"hb:{bot}") == 1

    def try_cooldown(self, symbol, direction, minutes):
        """True si NO había cooldown activo (y lo activa)."""
        return bool(self.r.set(f"cooldown:{symbol}:{direction}", "1", nx=True, ex=int(minutes * 60)))
