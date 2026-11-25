"""
widgets/param_delegate.py - Delegat edycji kolumny "Ma być".

W Qt.UserRole komórki trzymany jest tylko KLUCZ parametru (str).
Słownik parametru pobierany jest przez param_lookup(key), dzięki czemu
delegat zawsze pracuje na tym samym obiekcie co ServiceTab
(PySide6 przy setData(dict) robi kopię - stąd wcześniejszy błąd).
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QStyledItemDelegate, QSpinBox, QDoubleSpinBox, QComboBox


class ParamDelegate(QStyledItemDelegate):
    def __init__(self, target_column: int = 2, param_lookup=None, on_edited=None, parent=None):
        """
        param_lookup(key) -> dict parametru
        on_edited(key, value) -> wywoływane po zatwierdzeniu edycji
        """
        super().__init__(parent)
        self.target_column = target_column
        self.param_lookup = param_lookup
        self.on_edited = on_edited

    def _key_and_meta(self, index):
        if index.column() != self.target_column or self.param_lookup is None:
            return None, None
        key = index.data(Qt.UserRole)
        if not key:
            return None, None  # wiersz grupy
        return key, self.param_lookup(key)

    def createEditor(self, parent, option, index):
        key, meta = self._key_and_meta(index)
        if meta is None:
            return None

        if meta.get("choices"):
            editor = QComboBox(parent)
            editor.addItems([str(c) for c in meta["choices"]])
            return editor

        if meta.get("type") == "float32":
            dec = int(meta.get("decimals", 2))
            editor = QDoubleSpinBox(parent)
            editor.setDecimals(dec)
            editor.setRange(float(meta.get("min", -99999.0)), float(meta.get("max", 99999.0)))
            editor.setSingleStep(10 ** -dec)
        else:
            editor = QSpinBox(parent)
            editor.setRange(int(meta.get("min", 0)), int(meta.get("max", 65535)))
        return editor

    def setEditorData(self, editor, index):
        _, meta = self._key_and_meta(index)
        if meta is None:
            return
        value = meta.get("setpoint")
        if value is None:
            return
        if isinstance(editor, QComboBox):
            idx = int(value)
            if 0 <= idx < editor.count():
                editor.setCurrentIndex(idx)
        elif isinstance(editor, QDoubleSpinBox):
            editor.setValue(float(value))
        else:
            editor.setValue(int(value))

    def setModelData(self, editor, model, index):
        key, meta = self._key_and_meta(index)
        if meta is None:
            return
        if isinstance(editor, QComboBox):
            value = editor.currentIndex()
        else:
            editor.interpretText()
            value = editor.value()
        if self.on_edited is not None:
            # ServiceTab sam ustawi setpoint, tekst i podświetlenie
            self.on_edited(key, value)
