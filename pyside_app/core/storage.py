"""Слой данных PySide6-приложения.

Переиспользует бизнес-логику из корневого majestic_kassa.py (класс Kassa,
профили kassa_*.db, config.json, last_profile.txt) и читает готовые *_seed.json(.gz)
из корня проекта без копирования и дублирования данных.
"""
from __future__ import annotations

import gzip
import json
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SEED_NAMES = ("bp_seed", "clothes_seed", "fletcher_seed",
              "servers_seed", "wiki_data_seed")


def backend():
    """Корневой backend-модуль Majestic Helper (без GUI-зависимостей)."""
    import majestic_kassa
    return majestic_kassa


@lru_cache(maxsize=None)
def load_seed(name):
    """Прочитать *_seed.json или *_seed.json.gz из корня проекта (один раз на процесс)."""
    for suffix in (".json", ".json.gz"):
        path = ROOT / f"{name}{suffix}"
        if not path.exists():
            continue
        try:
            if suffix == ".json.gz":
                with gzip.open(path, "rt", encoding="utf-8") as fh:
                    return json.load(fh)
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    return {}


def all_seeds():
    return {name: load_seed(name) for name in SEED_NAMES}


class Storage:
    """Фасад над Kassa + конфигом. Один экземпляр на приложение."""

    def __init__(self):
        self.bk = backend()
        self.kassa = None
        self.profile = ""
        self.root = Path(self.bk.BASE)

    # --- профили и базы ---
    def profiles(self):
        return dict(self.bk.list_profiles())

    def open_last(self):
        return self.open_profile(self.bk.read_last_profile())

    def open_profile(self, name):
        files = self.profiles()
        if name not in files:
            name = "Основной" if "Основной" in files else next(iter(files))
        if self.kassa is not None:
            try:
                self.kassa.db.close()
            except Exception:
                pass
        self.kassa = self.bk.Kassa(files[name])
        self.profile = name
        self.bk.write_last_profile(name)
        return self.kassa

    # --- config.json ---
    def config_get(self, key, default=None):
        return self.bk.config_get(key, default)

    def config_set(self, key, value):
        return self.bk.config_set(key, value)

    # --- справочники ---
    def servers(self):
        return list(self.bk.MARKET_SERVERS)

    def categories(self, kind):
        base = self.bk.INCOME_CATS if kind == "in" else self.bk.EXPENSE_CATS
        out = list(base)
        for cat in self.kassa.categories():
            if cat and cat not in out:
                out.append(cat)
        return out

    # --- настройки / параметры запуска ---
    def get_setting(self, key, default=None):
        return self.kassa.get_setting(key, default)

    def set_setting(self, key, value):
        return self.kassa.set_setting(key, value)

    def launch_setting(self, key, default):
        return self.bk.launch_setting(self.kassa, key, default)

    def save_launch_setting(self, key, value):
        return self.bk.save_launch_setting(self.kassa, key, value)

    def autostart_enabled(self):
        try:
            return bool(self.bk.autostart_enabled())
        except Exception:
            return False

    def set_autostart(self, enabled):
        try:
            self.bk.set_autostart(bool(enabled))
            return True
        except Exception:
            return False

    def rules(self):
        return [dict(row) for row in self.kassa.rules()]

    def add_rule(self, pattern, category):
        return self.kassa.add_rule(pattern, category)

    def delete_rule(self, pattern):
        return self.kassa.delete_rule(pattern)

    # --- маркетплейс ---
    def market_page(self, server_id, **kwargs):
        return self.kassa.market_page(server_id, **kwargs)

    def market_is_fresh(self, server_id, minutes=None):
        if minutes is None:
            return self.kassa.market_is_fresh(server_id)
        return self.kassa.market_is_fresh(server_id, minutes)

    def market_counts(self, server_id):
        return [dict(row) for row in self.kassa.market_counts(server_id)]

    def market_fetch(self, api_key, server_id, category, note=None):
        return self.bk.market_fetch(api_key, server_id, category, note=note)

    def market_save(self, server_id, category, rows):
        self.kassa.market_save_bg(server_id, category, rows)

    # --- система ---
    def export_csv(self):
        return self.kassa.export_csv()

    def backup(self):
        return self.bk.backup_db(self.kassa.path)

    def reset_all(self):
        self.kassa.reset_all()

    # --- управление профилями ---
    def clean_profile_name(self, name):
        return self.bk.clean_profile_name(name)

    def new_profile(self, name):
        name = self.clean_profile_name(name)
        if not name:
            return None
        files = self.profiles()
        if name in files:
            return None
        path = self.root / (f"kassa_{name}.db" if name != "Основной" else "kassa.db")
        if not path.exists():
            self.bk.Kassa(path).close()
        return self.open_profile(name)

    def rename_profile(self, old, new):
        new = self.clean_profile_name(new)
        files = self.profiles()
        if not new or old not in files or new == old or new in files:
            return False
        src = files[old]
        dst = self.root / ("kassa.db" if new == "Основной" else f"kassa_{new}.db")
        current = old == self.profile
        if current and self.kassa is not None:
            try:
                self.kassa.db.close()
            except Exception:
                pass
        import os
        try:
            for suffix in ("", "-wal", "-shm"):
                source = Path(str(src) + suffix)
                if source.exists():
                    os.replace(source, Path(str(dst) + suffix))
        except OSError:
            if current:
                self.open_profile(old)
            return False
        if current:
            self.open_profile(new)
        return True

    def delete_profile(self, name):
        files = self.profiles()
        if len(files) <= 1 or name not in files:
            return False
        other = next((n for n in files if n != name), None)
        if other is None:
            return False
        if name == self.profile:
            self.open_profile(other)
        path = files[name]
        try:
            for suffix in ("", "-wal", "-shm"):
                item = Path(str(path) + suffix)
                if item.exists():
                    item.unlink()
        except OSError:
            return False
        return True

    # --- касса ---
    def balance(self, account):
        return int(self.kassa.balance(account) or 0)

    def assets_total(self):
        return int(self.kassa.assets_total() or 0)

    def totals(self):
        return self.kassa.totals()

    def today_stats(self):
        return self.kassa.today_stats()

    def ops(self):
        return [dict(row) for row in self.kassa.ops()]

    def add(self, kind, amount, account, category, item):
        return self.kassa.add(kind, amount, account, category, item)

    def delete_op(self, op_id):
        return self.kassa.delete_op(op_id)

    def add_transfer(self, amount, from_account, to_account):
        return self.kassa.add_transfer(amount, from_account, to_account)

    # --- имущество ---
    def assets(self):
        return [dict(row) for row in self.kassa.assets()]

    def add_asset(self, kind, name, value, note=""):
        return self.kassa.add_asset(kind, name, value, note)

    def update_asset(self, asset_id, kind, name, value, note=""):
        return self.kassa.update_asset(asset_id, kind, name, value, note)

    def delete_asset(self, asset_id):
        return self.kassa.delete_asset(asset_id)

    # --- онлайн ---
    def discard_stale_open(self):
        return self.kassa.discard_stale_open()

    def current_online(self):
        return self.kassa.current_online()

    def start_online(self):
        return self.kassa.start_online()

    def end_online(self):
        return self.kassa.end_online()

    def online_day(self, day):
        return self.kassa.online_day(day)

    def online_seconds_between(self, start_day, end_day):
        return self.kassa.online_seconds_between(start_day, end_day)

    def online_hour_seconds(self):
        """Секунды онлайна в текущем календарном часе (для карточки «За час»)."""
        from datetime import datetime
        now = datetime.now()
        hour_start = now.replace(minute=0, second=0, microsecond=0)
        fmt = "%Y-%m-%d %H:%M:%S"
        total = 0.0
        try:
            rows = self.kassa.db.execute(
                "SELECT started_at, ended_at FROM online").fetchall()
        except Exception:
            return 0.0
        for row in rows:
            try:
                start = datetime.strptime(str(row["started_at"])[:19], fmt)
            except (TypeError, ValueError):
                continue
            end = now
            if row["ended_at"]:
                try:
                    end = datetime.strptime(str(row["ended_at"])[:19], fmt)
                except (TypeError, ValueError):
                    end = now
            a, b = max(start, hour_start), min(end, now)
            if b > a:
                total += (b - a).total_seconds()
        return total

    def game_running(self):
        try:
            return bool(self.bk.game_running())
        except Exception:
            return False

    def close(self):
        if self.kassa is not None:
            try:
                self.kassa.db.close()
            except Exception:
                pass
