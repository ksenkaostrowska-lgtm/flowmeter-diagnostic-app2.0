"""
tabs/param_tab.py - Ogólna zakładka parametrów budowana z pliku JSON.

Konkretne zakładki dziedziczą po ParamTab i podają tylko CONFIG i TITLE
(np. tabs/service_tab.py, tabs/user_tab.py). Elementy specyficzne dla
jednej zakładki dodaje się w jej własnej klasie, nie tutaj.
"""
import json
import os

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import (
    QKeySequence, QShortcut, QGuiApplication,
    QColor, QFont, QStandardItemModel, QStandardItem
)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QTreeView, QPushButton, QLabel, QHeaderView, QAbstractItemView,
    QMessageBox, QFrame, QInputDialog, QProgressDialog,
)

from widgets.param_delegate import ParamDelegate
from communication.ModbusWorker import values_equal
from operations import known_operations


CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")

# Przyciski w kolumnie "Akcja" - wspólne wymiary, żeby wszystko było w jednej linii
BTN_W = 70          # Odczyt / Zapis
BTN_QUICK_W = 26    # szybkie przyciski (np. A..F)
BTN_SPACING = 4

# Kolory stanów komórki "Ma być"
STYLE_NORMAL = ("#ffffff", "#000000")
STYLE_DIRTY = ("#fef08a", "#854d0e")   # zmienione, niezapisane
STYLE_FAILED = ("#fecaca", "#991b1b")  # przetwornik nie przyjął


class ParamTab(QWidget):
    CONFIG = None   # nazwa pliku w config/, ustawiana w podklasie
    TITLE = ""      # tytuł zakładki, ustawiany w podklasie

    HEADERS = ["Grupa / Parametr", "Jest", "Ma być", "Akcja"]

    # sygnały do ModbusWorker
    request_param_read = Signal(str)
    request_param_write = Signal(str, object)
    request_group_read = Signal(str, list)
    request_group_write = Signal(str, dict)
    request_all_read = Signal()
    request_all_write = Signal(dict)
    request_operation = Signal(str, dict, dict)   # op_id, settings, inputs

    @classmethod
    def config_path(cls) -> str:
        if not cls.CONFIG:
            raise NotImplementedError(f"{cls.__name__}: brak CONFIG")
        return os.path.join(CONFIG_DIR, cls.CONFIG)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.key_to_items = {}      # key -> (param_dict, act_item, set_item)
        self.param_row_items = []   # [(param_dict, act_item, set_item)] w kolejności wyświetlania
        self._dirty = set()         # klucze zmienione względem urządzenia
        self._failed = set()        # klucze, których zapis się nie powiódł
        self._cancel_handler = None  # ustawiane z gui.py: worker.request_cancel
        self._progress_dlg = None

        self.config_data = self._load_config(self.config_path())
        self._setup_ui()
        self._create_tree()

    # ------------------------------------------------------------------
    # Konfiguracja i budowa widoku
    # ------------------------------------------------------------------
    def _load_config(self, path: str):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            QMessageBox.critical(self, "Błąd konfiguracji", f"Nie znaleziono pliku konfiguracyjnego:\n{path}")
            return []
        except json.JSONDecodeError as e:
            QMessageBox.critical(self, "Błąd konfiguracji", f"Nieprawidłowy format JSON w pliku:\n{path}\n{e}")
            return []

        for group in raw:
            for p in group.get("params", []):
                is_float = p.get("type") == "float32"
                p["actual"] = None
                p["setpoint"] = p.get("default", 0.0 if is_float else 0)
        return raw

    def _setup_ui(self):
        layout = QVBoxLayout(self)

        top_bar = QFrame()
        top_bar.setStyleSheet("background-color: #0f172a; border-radius: 5px; padding: 4px;")
        bar_layout = QHBoxLayout(top_bar)

        self.btn_read_all = QPushButton("Odczytaj wszystko")
        self.btn_write_all = QPushButton("Zapisz wszystko")
        self.btn_write_all.setStyleSheet("background-color: #b91c1c; color: white; font-weight: bold;")

        self.btn_copy_excel = QPushButton("Kopiuj (Ctrl+C)")
        self.btn_copy_excel.setStyleSheet("background-color: #15803d; color: white; font-weight: bold;")

        self.btn_paste_excel = QPushButton("Wklej (Ctrl+V)")
        self.btn_paste_excel.setStyleSheet("background-color: #0369a1; color: white; font-weight: bold;")

        bar_layout.addWidget(self.btn_read_all)
        bar_layout.addWidget(self.btn_write_all)
        bar_layout.addStretch()
        bar_layout.addWidget(self.btn_copy_excel)
        bar_layout.addWidget(self.btn_paste_excel)
        layout.addWidget(top_bar)

        self.model = QStandardItemModel()
        self.model.setHorizontalHeaderLabels(self.HEADERS)

        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setItemDelegate(ParamDelegate(
            target_column=2,
            param_lookup=lambda key: self.key_to_items[key][0],
            on_edited=self.set_setpoint,
            parent=self.tree,
        ))
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectRows)

        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Fixed)  # szerokość liczona w _create_tree
        layout.addWidget(self.tree)

        self.shortcut_copy = QShortcut(QKeySequence.Copy, self.tree)
        self.shortcut_copy.activated.connect(self.copy_selection_to_clipboard)
        self.btn_copy_excel.clicked.connect(self.copy_selection_to_clipboard)

        self.shortcut_paste = QShortcut(QKeySequence.Paste, self.tree)
        self.shortcut_paste.activated.connect(self.paste_from_clipboard)
        self.btn_paste_excel.clicked.connect(self.paste_from_clipboard)

        # tylko parametry tej zakładki (worker jest wspólny dla wszystkich zakładek)
        self.btn_read_all.clicked.connect(
            lambda: self.request_group_read.emit("__tab__", [p["key"] for p, _, _ in self.param_row_items]))
        self.btn_write_all.clicked.connect(self._on_write_all_clicked)


    def _create_tree(self):
        self.model.removeRows(0, self.model.rowCount())
        self._actions_width = 0
        self.param_row_items.clear()
        self.key_to_items.clear()
        self._dirty.clear()
        self._failed.clear()

        bold_font = QFont()
        bold_font.setBold(True)

        for group in self.config_data:
            item_group = QStandardItem(group["group_name"])
            item_group.setEditable(False)
            item_group.setFont(bold_font)

            cols = [QStandardItem("") for _ in range(3)]
            for c in cols:
                c.setEditable(False)
            self.model.appendRow([item_group, *cols])

            if group["params"]:
                writable = any(not p.get("readonly") for p in group["params"])
                self._set_actions(cols[2].index(), bold=True,
                    on_read=lambda _=False, g=group: self.request_group_read.emit(
                        g["group_id"], [p["key"] for p in g["params"]]),
                    on_write=(lambda _=False, g=group: self._request_group_write(g)) if writable else None,
                    read_tip="Odczytaj całą grupę", write_tip="Zapisz całą grupę")

            for p in group["params"]:
                p_item = QStandardItem(p["name"])
                p_item.setEditable(False)

                act_item = QStandardItem(self._fmt(p, p["actual"]))
                act_item.setEditable(False)
                act_item.setTextAlignment(Qt.AlignCenter)
                act_item.setBackground(QColor("#f1f5f9"))
                act_item.setForeground(QColor("#0284c7"))

                readonly = bool(p.get("readonly"))
                set_item = QStandardItem("" if readonly else self._fmt(p, p["setpoint"]))
                set_item.setEditable(not readonly)
                set_item.setTextAlignment(Qt.AlignCenter)
                # Tylko klucz! (dict w setData jest kopiowany przez PySide6)
                set_item.setData(p["key"], Qt.UserRole)

                action_item = QStandardItem("")
                action_item.setEditable(False)

                item_group.appendRow([p_item, act_item, set_item, action_item])

                self.param_row_items.append((p, act_item, set_item))
                self.key_to_items[p["key"]] = (p, act_item, set_item)
                self._apply_style(p["key"])

                quick = []
                if p.get("choices") and p.get("quick_buttons") and not readonly:
                    # Szybkie przyciski: klik = ustaw nastawę i od razu zapisz
                    quick = [(str(label), lambda _=False, k=p["key"], v=idx: self._quick_write(k, v),
                              f"Ustaw {p['name']} = {label} i zapisz")
                             for idx, label in enumerate(p["choices"])]
                self._set_actions(action_item.index(),
                    on_read=lambda _=False, k=p["key"]: self.request_param_read.emit(k),
                    on_write=None if readonly else (lambda _=False, k=p["key"]: self._request_param_write(k)),
                    quick=quick)

            # Operacje (akcje / procedury) - wiersz z przyciskiem "Uruchom"
            for op in group.get("operations", []):
                op_item = QStandardItem("▶ " + op["label"])
                op_item.setEditable(False)
                op_item.setForeground(QColor("#0369a1"))
                op_cols = [QStandardItem("") for _ in range(3)]
                for c in op_cols:
                    c.setEditable(False)
                item_group.appendRow([op_item, *op_cols])
                self._set_actions(op_cols[2].index(),
                                  on_run=lambda _=False, o=op: self._run_operation(o))

        self.tree.expandAll()
        self.tree.header().resizeSection(3, self._actions_width)
        self._validate_operations()

    def _set_actions(self, index, on_read=None, on_write=None, on_run=None, quick=(),
                     bold=False, read_tip="Odczytaj z przetwornika", write_tip="Zapisz do przetwornika"):
        """
        Jednolity układ kolumny "Akcja":  [Odczyt][Zapis][szybkie...]
        Brakujący przycisk zostawia puste miejsce, więc wszystko jest wyrównane.
        Operacja: [   Uruchom   ] na szerokość Odczyt+Zapis.
        """
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(2, 1, 2, 1)
        lay.setSpacing(BTN_SPACING)

        def button(text, slot, width, tip=""):
            b = QPushButton(text)
            b.setFixedWidth(width)
            if tip:
                b.setToolTip(tip)
            if bold:
                b.setStyleSheet("font-weight: bold;")
            b.clicked.connect(slot)
            lay.addWidget(b)
            return b

        def gap(width):
            spacer = QWidget()
            spacer.setFixedWidth(width)
            lay.addWidget(spacer)

        if on_run is not None:
            b = button("Uruchom", on_run, 2 * BTN_W + BTN_SPACING)
            b.setStyleSheet("font-weight: bold; color: #0369a1;")
        else:
            button("Odczyt", on_read, BTN_W, read_tip) if on_read else gap(BTN_W)
            button("Zapis", on_write, BTN_W, write_tip) if on_write else gap(BTN_W)
            for text, slot, tip in quick:
                button(text, slot, BTN_QUICK_W, tip)
        lay.addStretch(1)

        self._actions_width = max(getattr(self, "_actions_width", 0), w.sizeHint().width() + 8)
        self.tree.setIndexWidget(index, w)

    # ------------------------------------------------------------------
    # Pomocnicze: formatowanie, normalizacja, podświetlenie
    # ------------------------------------------------------------------
    @staticmethod
    def _fmt(p: dict, value) -> str:
        if value is None:
            return "---"
        if p.get("type") == "float32":
            return f"{float(value):.{int(p.get('decimals', 2))}f}"
        if p.get("display") == "hex":
            return f"{int(value):04X}"
        choices = p.get("choices")
        if choices and 0 <= int(value) < len(choices):
            return str(choices[int(value)])
        return str(int(value))

    @staticmethod
    def _parse(p: dict, text: str):
        """Tekst z Excela -> wartość (liczba albo etykieta z 'choices')."""
        text = text.strip()
        choices = [str(c).upper() for c in p.get("choices", [])]
        if text.upper() in choices:
            return choices.index(text.upper())
        return float(text.replace(",", "."))

    @staticmethod
    def _normalize(p: dict, value):
        """Przycina do min/max i zaokrągla do liczby miejsc z JSON."""
        if p.get("type") == "float32":
            dec = int(p.get("decimals", 2))
            v = max(float(p.get("min", -99999.0)), min(float(value), float(p.get("max", 99999.0))))
            return round(v, dec)
        v = int(round(float(value)))
        return max(int(p.get("min", 0)), min(v, int(p.get("max", 65535))))

    def _apply_style(self, key: str):
        _, _, set_item = self.key_to_items[key]
        if key in self._failed:
            bg, fg = STYLE_FAILED
        elif key in self._dirty:
            bg, fg = STYLE_DIRTY
        else:
            bg, fg = STYLE_NORMAL
        set_item.setBackground(QColor(bg))
        set_item.setForeground(QColor(fg))

    def _update_dirty(self, key: str):
        p = self.key_to_items[key][0]
        if p["actual"] is not None and not values_equal(p, p["actual"], p["setpoint"]):
            self._dirty.add(key)
        else:
            self._dirty.discard(key)

    def set_setpoint(self, key: str, value):
        """Jedyne miejsce zmiany nastawy z GUI (edycja w komórce i wklejanie)."""
        if key not in self.key_to_items:
            return
        p, _, set_item = self.key_to_items[key]
        if p.get("readonly"):
            return
        p["setpoint"] = self._normalize(p, value)
        set_item.setText(self._fmt(p, p["setpoint"]))
        self._failed.discard(key)
        self._update_dirty(key)
        self._apply_style(key)

    def _quick_write(self, key: str, value):
        self.set_setpoint(key, value)
        self._request_param_write(key)

    # ------------------------------------------------------------------
    # Zapis: walidacja i potwierdzenia przed wysłaniem do workera
    # ------------------------------------------------------------------
    def _check_before_write(self, p: dict) -> bool:
        if p.get("readonly"):
            return False
        if any(values_equal(p, p["setpoint"], f) for f in p.get("forbidden", [])):
            QMessageBox.warning(self, "Niedozwolona wartość",
                                p.get("forbidden_reason", f"{p['name']}: wartość {p['setpoint']} jest niedozwolona."))
            return False
        return True

    def _confirm(self, params) -> bool:
        msgs = [p["confirm"] for p in params if p.get("confirm")]
        if not msgs:
            return True
        reply = QMessageBox.question(self, "Potwierdzenie", "\n".join(msgs),
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return reply == QMessageBox.Yes

    def _request_param_write(self, key: str):
        p = self.key_to_items[key][0]
        if not self._check_before_write(p) or not self._confirm([p]):
            return
        self.request_param_write.emit(key, p["setpoint"])

    def _request_group_write(self, group: dict):
        params = [p for p in group["params"] if not p.get("readonly")]
        if not params:
            return
        for p in params:
            if not self._check_before_write(p):
                return
        if not self._confirm(params):
            return
        self.request_group_write.emit(group["group_id"], {p["key"]: p["setpoint"] for p in params})

    # ------------------------------------------------------------------
    # Operacje (akcje i procedury z operations/)
    # ------------------------------------------------------------------
    def set_cancel_handler(self, fn):
        """fn wywoływane bezpośrednio po kliknięciu 'Przerwij' (worker.request_cancel)."""
        self._cancel_handler = fn

    def _validate_operations(self):
        known = known_operations()
        missing = [op["id"] for g in self.config_data for op in g.get("operations", []) if op["id"] not in known]
        if missing:
            QMessageBox.critical(self, "Błąd konfiguracji",
                                 "Config odwołuje się do nieistniejących operacji:\n" + "\n".join(missing))

    def _run_operation(self, op: dict):
        settings = dict(op.get("settings", {}))
        if op.get("confirm"):
            text = op["confirm"].format(**settings)
            if QMessageBox.question(self, op["label"], text, QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) != QMessageBox.Yes:
                return

        inputs = {}
        for inp in op.get("inputs", []):
            value, ok = QInputDialog.getDouble(
                self, op["label"], inp["label"], float(inp.get("default", 0.0)),
                float(inp.get("min", -1e9)), float(inp.get("max", 1e9)), int(inp.get("decimals", 2)))
            if not ok:
                return
            inputs[inp["key"]] = value

        dlg = QProgressDialog(op["label"], op.get("cancel_label", "Przerwij"), 0, 100, self.window())
        if op.get("indeterminate"):
            dlg.setRange(0, 0)  # pasek "w toku" - procedura bez określonego czasu
        self._running_op = op
        dlg.setWindowTitle(op["label"])
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.canceled.connect(self._on_cancel_clicked)
        dlg.setValue(0)
        dlg.show()
        self._progress_dlg = dlg
        self.request_operation.emit(op["id"], settings, inputs)

    def _on_cancel_clicked(self):
        if self._progress_dlg:
            self._progress_dlg.setLabelText("Przerywanie... (bezpieczne zatrzymanie pomiaru)")
        if self._cancel_handler:
            self._cancel_handler()

    @Slot(int, str)
    def on_op_progress(self, pct: int, text: str):
        if self._progress_dlg:
            self._progress_dlg.setValue(pct)
            self._progress_dlg.setLabelText(text)

    @Slot(str, bool, str, dict)
    def on_op_finished(self, op_id: str, ok: bool, message: str, values: dict):
        if self._progress_dlg is None:
            # operację uruchomiła inna zakładka - tylko odśwież wartości
            for k, v in values.items():
                self.on_param_read_done(k, v)
            return
        if self._progress_dlg:
            self._progress_dlg.canceled.disconnect(self._on_cancel_clicked)
            self._progress_dlg.close()
            self._progress_dlg = None
        for k, v in values.items():
            self.on_param_read_done(k, v)

        op, self._running_op = getattr(self, "_running_op", None), None
        if op and op.get("refresh_after"):
            # operacja zmieniła parametry w przetworniku - odczytaj całą zakładkę
            self.request_group_read.emit("__tab__", [p["key"] for p, _, _ in self.param_row_items])
    
        if ok:
            QMessageBox.information(self, "Operacja zakończona", message)
        else:
            QMessageBox.critical(self, "Operacja nieudana", message)

    # ------------------------------------------------------------------
    # Schowek
    # ------------------------------------------------------------------
    def copy_selection_to_clipboard(self):
        selection = self.tree.selectionModel().selectedRows()
        if not selection:
            self.tree.selectAll()
            selection = self.tree.selectionModel().selectedRows()
            if not selection:
                return

        output_rows = ["Parametr\tJest\tMa być"]
        for row_index in selection:
            item_act = self.model.itemFromIndex(row_index.siblingAtColumn(1))
            val_act = item_act.text() if item_act else ""
            if not val_act or val_act == "---":
                continue
            name = self.model.itemFromIndex(row_index.siblingAtColumn(0)).text()
            val_set = self.model.itemFromIndex(row_index.siblingAtColumn(2)).text()
            output_rows.append(f"{name}\t{val_act.replace('.', ',')}\t{val_set.replace('.', ',')}")

        QGuiApplication.clipboard().setText("\n".join(output_rows))

    def paste_from_clipboard(self):
        text = QGuiApplication.clipboard().text().strip()
        if not text:
            return
        lines = [l for l in text.splitlines() if l.strip()]
        if not lines:
            return
        if "Parametr" in lines[0] or "Ma być" in lines[0]:
            lines = lines[1:]

        start_idx = 0
        selected_rows = self.tree.selectionModel().selectedRows()
        if selected_rows:
            key = selected_rows[0].siblingAtColumn(2).data(Qt.UserRole)
            for idx, (p, _, _) in enumerate(self.param_row_items):
                if p["key"] == key:
                    start_idx = idx
                    break

        updated_count = 0
        for line_idx, line in enumerate(lines):
            cur_idx = start_idx + line_idx
            if cur_idx >= len(self.param_row_items):
                break
            p = self.param_row_items[cur_idx][0]
            if p.get("readonly"):
                continue
            try:
                value = self._parse(p, line.split("\t")[-1])
            except ValueError:
                continue
            self.set_setpoint(p["key"], value)
            updated_count += 1

        QMessageBox.information(self, "Excel", f"Wklejono {updated_count} nastaw.")

    def revert_all_changes(self):
        for p, _, _ in self.param_row_items:
            if p["actual"] is not None:
                self.set_setpoint(p["key"], p["actual"])

    def _on_write_all_clicked(self):
        reply = QMessageBox.warning(
            self, "Zapis Globalny",
            "Czy na pewno chcesz zapisać wszystkie parametry do pamięci EEPROM?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        params = [p for p, _, _ in self.param_row_items
                  if not p.get("readonly") and not p.get("exclude_from_all")]
        for p in params:
            if not self._check_before_write(p):
                return
        self.request_all_write.emit({p["key"]: p["setpoint"] for p in params})

    # ------------------------------------------------------------------
    # Sloty odbioru danych z ModbusWorkera
    # ------------------------------------------------------------------
    @Slot(str, object)
    def on_param_read_done(self, key: str, value: object):
        if key not in self.key_to_items:
            return
        p, act_item, set_item = self.key_to_items[key]
        p["actual"] = value
        act_item.setText(self._fmt(p, value))
        if p.get("readonly"):
            return

        if key in self._dirty:
            # użytkownik ma niezapisaną zmianę - nie nadpisujemy jej
            self._update_dirty(key)
        else:
            p["setpoint"] = value
            set_item.setText(self._fmt(p, value))
            self._failed.discard(key)
        self._apply_style(key)

    def _apply_write_result(self, key: str, verified_value) -> bool:
        p, act_item, _ = self.key_to_items[key]
        p["actual"] = verified_value
        act_item.setText(self._fmt(p, verified_value))
        ok = values_equal(p, verified_value, p["setpoint"])
        if ok:
            self._dirty.discard(key)
            self._failed.discard(key)
        else:
            self._failed.add(key)
        self._apply_style(key)
        return ok

    @Slot(str, object, bool)
    def on_param_write_done(self, key: str, verified_value: object, is_success: bool):
        if key not in self.key_to_items:
            return
        if not self._apply_write_result(key, verified_value):
            p = self.key_to_items[key][0]
            QMessageBox.critical(
                self, "Błąd weryfikacji",
                f"Rejestr {p['name']} nie przyjął nastawy!\n"
                f"Wysłano: {self._fmt(p, p['setpoint'])}\nStan w przetworniku: {self._fmt(p, verified_value)}")

    def _apply_many_write_results(self, verified_results: dict):
        failed = []
        for k, v in verified_results.items():
            if k in self.key_to_items and not self._apply_write_result(k, v):
                p = self.key_to_items[k][0]
                failed.append(f"{p['name']}: wysłano {self._fmt(p, p['setpoint'])}, jest {self._fmt(p, v)}")
        if failed:
            QMessageBox.critical(self, "Błąd weryfikacji",
                                 "Przetwornik nie przyjął nastaw:\n" + "\n".join(failed))

    @Slot(str, dict)
    def on_group_read_done(self, group_id: str, results: dict):
        for k, val in results.items():
            self.on_param_read_done(k, val)

    @Slot(str, dict, bool)
    def on_group_write_done(self, group_id: str, verified_results: dict, all_ok: bool):
        self._apply_many_write_results(verified_results)

    @Slot(dict)
    def on_all_read_done(self, results: dict):
        for k, val in results.items():
            self.on_param_read_done(k, val)

    @Slot(dict, bool)
    def on_all_write_done(self, verified_results: dict, all_ok: bool):
        self._apply_many_write_results(verified_results)

    @Slot(bool)
    def set_busy_state(self, is_busy: bool):
        self.setEnabled(not is_busy)