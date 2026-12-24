"""Автотесты Majestic Kassa: запуск `python test_suite.py` (на временной БД)."""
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


class TestPurchaseParser(unittest.TestCase):
    def test_modal_quantity_price_and_payment(self):
        base = ("Покупка товара\nНазвание товара:\nОпарыши\n"
                "Продавец: Vitalya Scytche #278799\n"
                "Состояние: 0% Доступно кол-во: 2 827 шт. Цена за 1 шт: $1\n"
                "Количество Стоимость\n3 шт. $7\n")
        cash = m.parse_purchase_modal(base + "Оплатить наличными")
        self.assertIsNotNone(cash)
        self.assertEqual(cash["name"], "Опарыши")
        self.assertEqual(cash["quantity"], 3)
        self.assertEqual(cash["total_price"], 7)
        self.assertEqual(cash["unit_price"], 1)
        self.assertEqual(cash["payment"], "Наличные")
        bank = m.parse_purchase_modal(base + "Оплатить картой")
        self.assertEqual(bank["payment"], "Банк")

    def test_fuzzy_category(self):
        hit = m.resolve_purchase("Опарыши", [("Опарыши", "items", 1)])
        self.assertEqual((hit["name"], hit["category"], hit["avg"]),
                         ("Опарыши", "Предметы", 1))
        typo = m.resolve_purchase("Жерих", [("Жерех", "items", 625)])
        self.assertEqual((typo["name"], typo["avg"]), ("Жерех", 625))


class TestBalanceFilter(BaseCase):
    def _fake_app(self):
        app = object.__new__(m.App)
        app.kassa = self.k
        app._bal_candidate = {"cash": None, "bank": None}
        app._bal_count = {"cash": 0, "bank": 0}
        app._bal_unconfirmed = {"cash": False, "bank": False}
        app.purchase_modal_open = False
        app._modal_checked_at = 0.0
        app.pending_lot = None
        app.lot_busy = False
        return app

    def test_single_zero_drop_ignored_and_real_change_recorded(self):
        app = self._fake_app()
        self.k.set_balance("cash", 100000)
        self.k.set_setting("ocr_ready_cash", "1")
        for _ in range(3):
            self.assertFalse(app._balance_accept("cash", 0))
            self.assertEqual(self.k.balance("cash"), 100000)
        self.assertEqual(self.k.ops(), [])
        self.assertTrue(app._balance_accept("cash", 0))

        self.k.set_balance("cash", 10000)
        app._bal_candidate["cash"] = None
        app._bal_count["cash"] = 0
        self.assertFalse(app._balance_accept("cash", 10500))
        self.assertTrue(app._balance_accept("cash", 10500))
        self.assertEqual(self.k.auto_sync("cash", 10500), "in")
        self.assertEqual(self.k.balance("cash"), 10500)
        self.assertEqual(self.k.ops()[0]["amount"], 500)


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
                overlay.apply_settings()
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
