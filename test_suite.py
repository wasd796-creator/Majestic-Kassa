"""Автотесты Majestic Helper: запуск `python test_suite.py` (на временной БД)."""
import sqlite3
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace

import majestic_kassa as m


class BaseCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._old_config = m.CONFIG_PATH
        m.CONFIG_PATH = self.tmp / "config.json"
        self.k = m.Kassa(self.tmp / "kassa.db")

    def tearDown(self):
        try:
            self.k.close()
        finally:
            m.CONFIG_PATH = self._old_config
            self._tmp.cleanup()


class TestDatabase(BaseCase):
    def test_clean_db_schema(self):
        names = {r[0] for r in self.k.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        # таблица операций в программе называется ops (она же transactions)
        for table in ("ops", "market_prices", "wiki_images_map",
                      "settings", "sessions"):
            self.assertIn(table, names)
        mcols = {r[1] for r in self.k.db.execute(
            "PRAGMA table_info(market_prices)")}
        self.assertTrue({"server_id", "item_name", "image_url", "item_id",
                         "sub_category", "gender"} <= mcols)
        wcols = {r[1] for r in self.k.db.execute(
            "PRAGMA table_info(wiki_images_map)")}
        self.assertTrue({"is_clothes", "gov_allowed", "wiki_price",
                         "wiki_currency", "gender", "type",
                         "sub_category"} <= wcols)
        ocols = {r[1] for r in self.k.db.execute("PRAGMA table_info(ops)")}
        self.assertIn("source", ocols)

    def test_manual_only_and_overlay_default_off(self):
        # 5.0: экранного автоучёта нет, оверлей по умолчанию выключен
        self.assertEqual(self.k.get_setting("manual_only"), "1")
        self.assertEqual(self.k.get_setting("overlay_on"), "0")
        for key in ("ocr_on", "balance_poll_on", "lot_catch_on"):
            self.assertIsNone(self.k.get_setting(key))
        self.k.add("out", 1250, "cash", "Маркетплейс", "Жерех ×2")
        row = self.k.last_op()
        self.assertEqual((row["kind"], row["amount"], row["item"],
                          row["source"]),
                         ("out", 1250, "Жерех ×2", "manual"))
        self.assertEqual(self.k.balance("cash"), -1250)
        self.k.add("in", 5000, "bank", "Зарплата", "")
        self.assertEqual(self.k.balance("bank"), 5000)
        self.assertEqual(self.k.today_stats()[:2], (5000, 1250))
        # сброс возвращает оверлей в выключенное состояние
        self.k.reset_all()
        self.assertEqual(self.k.get_setting("overlay_on"), "0")

    def test_old_db_migrations(self):
        path = self.tmp / "old.db"
        raw = sqlite3.connect(path)
        raw.executescript("""
            CREATE TABLE ops(id INTEGER PRIMARY KEY, ts TEXT NOT NULL,
                session_id INTEGER, kind TEXT NOT NULL, amount INTEGER NOT NULL,
                account TEXT NOT NULL, category TEXT, item TEXT, note TEXT);
            CREATE TABLE market_prices(id INTEGER PRIMARY KEY,
                server_id TEXT NOT NULL, category TEXT NOT NULL,
                item_name TEXT NOT NULL, min_price INTEGER NOT NULL DEFAULT 0,
                avg_price INTEGER NOT NULL DEFAULT 0,
                max_price INTEGER NOT NULL DEFAULT 0,
                listings_count INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL);
            CREATE TABLE wiki_images_map(name_key TEXT PRIMARY KEY,
                name TEXT NOT NULL, url TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL);
        """)
        raw.commit()
        raw.close()
        k = m.Kassa(path)
        try:
            self.assertIn("source", {r[1] for r in k.db.execute(
                "PRAGMA table_info(ops)")})
            mcols = {r[1] for r in k.db.execute("PRAGMA table_info(market_prices)")}
            self.assertTrue({"image_url", "item_id", "sub_category",
                             "gender"} <= mcols)
            wcols = {r[1] for r in k.db.execute(
                "PRAGMA table_info(wiki_images_map)")}
            self.assertTrue({"is_clothes", "gov_allowed", "wiki_price",
                             "wiki_currency", "gender", "type",
                             "sub_category"} <= wcols)
        finally:
            k.close()


class TestAssets(BaseCase):
    def test_assets_crud_and_total(self):
        self.assertEqual(self.k.assets_total(), 0)
        self.assertIsNone(self.k.add_asset("vehicle", "  ", 100))
        aid = self.k.add_asset("vehicle", "Sultan", 1500000, "тюнинг")
        self.assertEqual(self.k.assets_total(), 1500000)
        self.k.add_asset("business", "Автомойка", 500000)
        self.assertEqual(self.k.assets_total(), 2000000)
        self.assertTrue(self.k.update_asset(aid, "vehicle", "Sultan RS", 1700000))
        self.assertEqual(self.k.assets_total(), 2200000)
        self.assertFalse(self.k.update_asset(aid, "vehicle", "", 1))
        self.k.delete_asset(aid)
        self.assertEqual(self.k.assets_total(), 500000)
        self.k.reset_all()
        self.assertEqual(self.k.assets_total(), 0)


class TestManualAccounting(BaseCase):
    def test_update_op_recalculates_balance(self):
        self.k.add("in", 3000, "cash", "Продажа", "Жерех")
        op_id = self.k.last_op()["id"]
        self.k.update_op(op_id, "out", 1200, "bank", "Маркетплейс", "Жерех")
        self.assertEqual(self.k.balance("cash"), 0)
        self.assertEqual(self.k.balance("bank"), -1200)
        row = self.k.last_op()
        self.assertEqual((row["kind"], row["amount"], row["account"],
                          row["category"]),
                         ("out", 1200, "bank", "Маркетплейс"))

    def test_transfer_is_neutral_and_moves_money(self):
        self.k.set_balance("cash", 10000)
        self.k.set_balance("bank", 0)
        self.assertIsNone(self.k.add_transfer(0, "cash", "bank"))
        self.assertIsNone(self.k.add_transfer(500, "cash", "cash"))
        self.assertIsNotNone(self.k.add_transfer(2500, "cash", "bank"))
        self.assertEqual(self.k.balance("cash"), 7500)
        self.assertEqual(self.k.balance("bank"), 2500)
        self.assertEqual(self.k.today_stats()[:2], (0, 0))
        rows = self.k.ops(limit=2)
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["category"] for r in rows},
                         {m.NEUTRAL_TRANSFER_CATEGORY})
        self.assertEqual({r["account"] for r in rows}, {"cash", "bank"})


class TestClothesCatalog(BaseCase):
    def test_gender_and_gov_filters(self):
        saved = self.k.wiki_images_save_bg({
            "Мужская куртка": {
                "url": "https://cdn.example/k.png", "gender": "male",
                "type": "Верх", "is_clothes": True, "wiki_price": 1500,
                "gov_allowed": "Разрешено"},
            "Женское платье": {
                "url": "https://cdn.example/p.png", "gender": "female",
                "type": "Верх", "is_clothes": True, "wiki_price": 2000,
                "gov_allowed": "Запрещено"},
            "Кобура": {
                "url": "https://cdn.example/c.png", "gender": "male",
                "type": "Аксессуары", "is_clothes": True, "wiki_price": 700,
                "gov_allowed": "Разрешено"},
        })
        self.assertEqual(saved, 3)
        male = self.k.market_page("RU1", "", "clothes", clothes_gender="male")
        self.assertEqual(male["total"], 2)
        self.assertEqual({r["item_name"] for r in male["rows"]},
                         {"Мужская куртка", "Кобура"})
        female = self.k.market_page("RU1", "", "clothes",
                                    clothes_gender="female")
        self.assertEqual(female["total"], 1)
        gov = self.k.market_page("RU1", "", "clothes", clothes_gov=True)
        self.assertEqual(gov["total"], 2)
        self.assertEqual({r["item_name"] for r in gov["rows"]},
                         {"Мужская куртка", "Кобура"})
        gov_female = self.k.market_page("RU1", "", "clothes",
                                        clothes_gender="female", clothes_gov=True)
        self.assertEqual(gov_female["total"], 0)

    def test_wiki_currency_price_and_seed(self):
        # валюта и цена из Wiki; строковое сохранение метаданные не затирает
        self.k.wiki_images_save_bg({
            "Куртка": {"url": "https://cdn.example/k.png", "gender": "male",
                       "type": "Верх", "is_clothes": True, "wiki_price": 1500,
                       "wiki_currency": "MC", "gov_allowed": "Разрешено"}})
        self.k.wiki_images_save_bg({"Куртка": "https://cdn.example/k2.png"})
        row = self.k.db.execute(
            "SELECT * FROM wiki_images_map WHERE name_key='куртка'").fetchone()
        self.assertEqual((row["wiki_price"], row["wiki_currency"],
                          row["gov_allowed"], row["url"]),
                         (1500, "MC", "Разрешено", "https://cdn.example/k2.png"))
        # «богатая» запись перезаписывает даже нулём и пустой валютой
        self.k.wiki_images_save_bg({
            "Куртка": {"url": "https://cdn.example/k3.png", "gender": "male",
                       "type": "Верх", "is_clothes": True, "wiki_price": 0,
                       "wiki_currency": "MC", "gov_allowed": ""}})
        row = self.k.db.execute(
            "SELECT * FROM wiki_images_map WHERE name_key='куртка'").fetchone()
        self.assertEqual((row["wiki_price"], row["wiki_currency"],
                          row["gov_allowed"]), (0, "", ""))
        page = self.k.market_page("RU1", "", "clothes")
        self.assertEqual(page["rows"][0]["wiki_currency"], "")
        # seed-файл сохраняется и поднимает пустую базу
        seed = self.tmp / "clothes_seed.json.gz"
        self.assertTrue(m.save_clothes_seed({
            "Синий свитер": {"url": "https://cdn.example/s.webp",
                             "gender": "male", "type": "Верх",
                             "sub_category": "Верх", "is_clothes": True,
                             "wiki_price": 2000, "wiki_currency": "MC",
                             "gov_allowed": "Запрещено"},
            "Жерех": "https://cdn.example/z.webp"}, seed))
        other = m.Kassa(self.tmp / "seed.db")
        try:
            self.assertEqual(other.wiki_images_load_seed(seed), 1)
            self.assertEqual(other.wiki_images_load_seed(seed), 0)
            seeded = other.market_page("RU1", "", "clothes")
            self.assertEqual(seeded["total"], 1)
            self.assertEqual(seeded["rows"][0]["wiki_price"], 2000)
            self.assertEqual(seeded["rows"][0]["wiki_currency"], "MC")
        finally:
            other.close()
        # форматирование цены Wiki
        self.assertEqual(m.fmt_wiki_price(1250, "MC"), "1 250 MC")
        self.assertEqual(m.fmt_wiki_price(300000, "$"), "300 000 $")
        self.assertEqual(m.fmt_wiki_price(0, "MC"), "—")
        # ключ API обрезается пробелов и кавычек при нормализации конфига
        self.assertEqual(
            m._normalize_config({"majestic_api_key": "  \"key\"  "})["majestic_api_key"],
            "key")
        self.assertEqual(m.clean_api_key(" 'qz' "), "qz")
        self.assertEqual(m.clean_api_key('""abc""'), "abc")
        # карточка и JSON Next.js: валюта, цена, гос-допуск
        if m.parse_catalog_images is not None:
            parsed = m.parse_catalog_images(
                '<div id="male-decal-77" class="card">'
                '<img alt="Нашивка X" src="https://cdn.majestic-files.net/x.webp">'
                '<div class="text-text-primary">1 250 Majestic Коин</div></div>',
                with_meta=True, is_clothes=True)
            self.assertEqual((parsed["Нашивка X"]["wiki_price"],
                              parsed["Нашивка X"]["wiki_currency"]), (1250, "MC"))
            item = {"_id": "a" * 24, "slug": "male-top-10", "drawable": 10,
                    "gender": "male", "priceType": "donate", "type": "top",
                    "price": 500, "textures": [
                        {"imageUrl": "https://cdn.majestic-files.net/y.webp",
                         "name": "Свитер Y", "isStateAllowed": True,
                         "marketplace": {"servers": []}}]}
            chunk = '1:["$","div",' + __import__("json").dumps(
                {"initialData": {"results": [item]}}, ensure_ascii=False) + ']'
            html = ('<div id="male-top-10" class="card">'
                    '<img alt="Свитер Y" src="https://cdn.majestic-files.net/y.webp">'
                    '</div><script>self.__next_f.push([1,'
                    + __import__("json").dumps(chunk, ensure_ascii=False)
                    + '])</script>')
            got = m.parse_catalog_images(html, with_meta=True, is_clothes=True)
            self.assertEqual((got["Свитер Y"]["wiki_price"],
                              got["Свитер Y"]["wiki_currency"],
                              got["Свитер Y"]["gov_allowed"]),
                             (500, "MC", "Разрешено"))


class TestOverlayAndTheme(BaseCase):
    def test_overlay_drag_setting_coords_and_theme_widgets(self):
        self.k.set_setting("overlay_x", "120")
        self.k.set_setting("overlay_y", "240")
        self.assertEqual(self.k.get_setting("overlay_drag_enabled", "0"), "0")
        self.assertEqual((self.k.get_setting("overlay_x"),
                          self.k.get_setting("overlay_y")), ("120", "240"))

        root = tk.Tk()
        root.withdraw()
        try:
            old_cfg = m.CONFIG_PATH
            m.CONFIG_PATH = self.tmp / "config.json"
            try:
                for preset, accent in (("majestic", "#E11D48"),
                                       ("dark", "#E4E4E7"),
                                       ("light", "#334155")):
                    self.assertEqual(m.normalize_theme(preset)["preset"], preset)
                    self.assertEqual(m.theme_palette(preset)["accent"], accent)
                    m.save_theme({"preset": preset}, self.k)
                    self.assertEqual(m.load_theme(self.k)["preset"], preset)
                    self.assertEqual(m.config_get("ui_theme")["preset"], preset)

                overlay = m.Overlay(SimpleNamespace(root=root, kassa=self.k))
                self.assertFalse(overlay.enabled)
                overlay.apply_settings()
                self.assertFalse(overlay.enabled)
                self.assertFalse(overlay.drag_enabled)
                ev = SimpleNamespace(x_root=200, y_root=300)
                overlay._drag_start(ev)
                self.assertIsNone(overlay._drag)
                self.k.set_setting("overlay_drag_enabled", "1")
                self.assertEqual(self.k.get_setting("overlay_drag_enabled"), "1")
                overlay.set_drag_enabled(True)
                self.assertTrue(overlay.drag_enabled)
                overlay._drag_start(ev)
                self.assertIsNotNone(overlay._drag)
                overlay._drag_end()
                saved_x = int(self.k.get_setting("overlay_x"))
                saved_y = int(self.k.get_setting("overlay_y"))
                overlay.set_drag_enabled(False)
                self.assertFalse(overlay.drag_enabled)
                self.assertEqual(overlay.current_xy(), (saved_x, saved_y))
                overlay._drag_start(ev)
                self.assertIsNone(overlay._drag)
                overlay.win.destroy()

                self.assertTrue(m._load_color_picker())
                self.assertIsNotNone(m.ColorPicker)
                seen = []
                host = tk.Frame(root)
                picker = m.ColorPicker(host, color="#E11D48",
                                       on_change=seen.append, size=160)
                self.assertEqual(picker.get_color(), "#E11D48")
                picker.set_color("#2563EB", notify=True)
                self.assertEqual(picker.get_color(), "#2563EB")
                self.assertEqual(seen[-1], "#2563EB")
                picker.destroy()
                host.destroy()
            finally:
                m.CONFIG_PATH = old_cfg
        finally:
            root.destroy()


class TestWindowResize(unittest.TestCase):
    def test_resize_geometry_edges_and_limits(self):
        bounds = (0, 0, 1920, 1080)
        # правый/нижний край: растём, но не выходим за рабочую область
        self.assertEqual(
            m._resized_geometry(900, 100, 900, 620, 500, 500, "se",
                                900, 620, bounds),
            (900, 100, 1020, 980))
        # левый/верхний край: окно сдвигается, размер не меньше минимума
        self.assertEqual(
            m._resized_geometry(10, 10, 900, 620, -50, -50, "nw",
                                900, 620, bounds),
            (0, 0, 910, 630))
        self.assertEqual(
            m._resized_geometry(100, 100, 900, 620, 250, -250, "sw",
                                900, 620, bounds),
            (100, 100, 900, 620))


if __name__ == "__main__":
    unittest.main(verbosity=2)
