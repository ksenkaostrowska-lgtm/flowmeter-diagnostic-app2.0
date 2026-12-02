"""
communication/ModbusWorker.py - Generyczny pracownik Modbus sterowany strukturą JSON.

Zmiany względem poprzedniej wersji:
- odczyty też odbywają się po odblokowaniu EEPROM (jak w oryginalnym ServiceHandle),
- odczyt read-modify-write przy zapisie bitów jest wewnątrz odblokowania,
- zapis grupy: najpierw wszystkie rejestry, potem KAŻDA komenda EEPROM (save_cmd) raz,
- parametry z "write_last": true w JSON zapisywane są na samym końcu (np. blokada legalizacji),
- błąd jednego parametru nie przerywa całej operacji - reszta wyników dociera do GUI.
"""
import threading
import time

from PySide6.QtCore import QObject, Signal, Slot

from communication.type_codec import GenericCodec
from communication.DeviceHandle import NoResponseError, AbortedError, UNLOCK_KEY

LINK_ERRORS = (NoResponseError, AbortedError)  # po takim błędzie nie pytamy dalej
from operations import get_operation, OperationCancelled
from operations.context import OperationContext


def values_equal(meta: dict, a, b) -> bool:
    """Porównanie z tolerancją wynikającą z liczby miejsc po przecinku."""
    if a is None or b is None:
        return False
    if meta.get("type") == "float32":
        dec = int(meta.get("decimals", 2))
        return abs(float(a) - float(b)) <= 0.5 * 10 ** -dec + 1e-9
    return int(round(float(a))) == int(round(float(b)))


class ModbusWorker(QObject):
    param_read_done = Signal(str, object)           # key, actual_value
    param_write_done = Signal(str, object, bool)    # key, verified_value, success
    group_read_done = Signal(str, dict)             # group_id, {key: actual}
    group_write_done = Signal(str, dict, bool)      # group_id, {key: verified}, all_ok
    all_read_done = Signal(dict)                    # {key: actual}
    all_write_done = Signal(dict, bool)             # {key: verified}, all_ok

    op_progress = Signal(int, str)                  # procent, opis
    op_finished = Signal(str, bool, str, dict)      # op_id, sukces, komunikat, {key: wartość}

    error_occurred = Signal(str)
    busy_changed = Signal(bool)

    def __init__(self, device_handle, param_definitions: dict, slave_id: int = 1):
        super().__init__()
        self.device = device_handle
        self.slave_id = slave_id
        self.params_map = param_definitions
        self._cancel = threading.Event()

    # Niskopoziomowe operacje

    def _eeprom_session(self, stop_spi: bool = False):
        """stop_spi=True tylko gdy w sesji pójdzie komenda EEPROM (ona wznawia SPI)."""
        return self.device.eeprom_session(self.slave_id, reg23=UNLOCK_KEY if stop_spi else None)

    def _read_value(self, meta: dict):
        count = GenericCodec.register_count(meta)
        raw = self.device.read_holding_registers(meta["register"], count, self.slave_id)
        return GenericCodec.decode(raw, meta)

    def _write_value(self, meta: dict, value):
        if meta.get("readonly"):
            raise ValueError("parametr tylko do odczytu")
        if any(values_equal(meta, value, f) for f in meta.get("forbidden", [])):
            raise ValueError(meta.get("forbidden_reason", f"wartość {value} jest niedozwolona"))
        for other_key in meta.get("must_differ_from", []):
            other = self._read_value(self.params_map[other_key])
            if values_equal(meta, value, other):
                raise ValueError(meta.get("must_differ_reason", f"wartość musi być różna od '{other_key}'"))
        reg = meta["register"]
        current_raw = 0
        if GenericCodec.needs_current(meta):
            current_raw = self.device.read_holding_registers(reg, 1, self.slave_id)[0]
        encoded = GenericCodec.encode(value, meta, current_raw)
        self.device.write_holding_registers(reg, encoded, self.slave_id)

    @staticmethod
    def _save_cmd(meta: dict):
        if "save_cmd" not in meta:
            return None
        cmd = meta["save_cmd"]
        return int(cmd, 16) if isinstance(cmd, str) else int(cmd)


    def _read_many(self, keys):
        results, errors = {}, []
        known = []
        for k in keys:
            if k in self.params_map:
                known.append(k)
            else:
                errors.append(f"{k}: nieznany parametr")
        if not known:
            return results, errors

        link_down = False

        def read_into(keys):
            nonlocal link_down
            for i, k in enumerate(keys):
                try:
                    results[k] = self._read_value(self.params_map[k])
                except LINK_ERRORS as e:
                    errors.append(f"{k}: {e}")
                    link_down = True
                    skipped = len(keys) - i - 1
                    if skipped:
                        errors.append(f"Przerwano odczyt - pominięto {skipped} kolejnych parametrów.")
                    return
                except Exception as e:
                    errors.append(f"{k}: {e}")

        # "read_locked": true -> wartości bieżące (np. temperatury), czytane BEZ odblokowania.
        # Pozostałe -> konfiguracja, widoczna dopiero po odblokowaniu 0xABCD.
        locked = [k for k in known if self.params_map[k].get("read_locked")]
        unlocked = [k for k in known if not self.params_map[k].get("read_locked")]
        if locked:
            self.device.lock_eeprom(self.slave_id)
            read_into(locked)
        if unlocked and link_down:
            errors.append(f"Pominięto {len(unlocked)} parametrów (brak komunikacji).")
        elif unlocked:
            try:
                with self._eeprom_session():
                    read_into(unlocked)
            except Exception as e:  # np. brak odpowiedzi przy odblokowaniu
                errors.append(f"Odblokowanie pamięci: {e}")
        return results, errors

    def _write_batch(self, batch, written, errors):
        """batch: lista (key, value). Zapis rejestrów, potem unikalne komendy EEPROM."""
        cmds = {}  # kod -> najdłuższe opóźnienie (kolejność zachowana)
        has_cmd = any(self._save_cmd(self.params_map[k]) is not None for k, _ in batch)
        with self._eeprom_session(stop_spi=has_cmd):
            for k, v in batch:
                meta = self.params_map[k]
                try:
                    self._write_value(meta, v)
                    written.append(k)
                    code = self._save_cmd(meta)
                    if code is not None:
                        delay = float(meta.get("save_delay", 1.0))
                        cmds[code] = max(delay, cmds.get(code, 0.0))
                except LINK_ERRORS as e:
                    errors.append(f"{k}: {e}")
                    errors.append("Przerwano zapis - brak komunikacji, komendy EEPROM nie wysłano.")
                    raise
                except Exception as e:
                    errors.append(f"{k}: {e}")

            for code, delay in cmds.items():
                try:
                    if not self.device.execute_eeprom_command(code, delay_s=delay, slave_id=self.slave_id):
                        errors.append(f"Przetwornik odrzucił komendę EEPROM 0x{code:04X}")
                except Exception as e:
                    errors.append(f"Komenda EEPROM 0x{code:04X}: {e}")

    def _write_many(self, setpoints: dict):
        errors = [f"{k}: nieznany parametr" for k in setpoints if k not in self.params_map]
        known = [(k, v) for k, v in setpoints.items() if k in self.params_map]
        first = [kv for kv in known if not self.params_map[kv[0]].get("write_last")]
        last = [kv for kv in known if self.params_map[kv[0]].get("write_last")]

        written = []
        try:
            for batch in (first, last):
                if batch:
                    self._write_batch(batch, written, errors)
        except LINK_ERRORS as e:
            if not any(str(e) in x for x in errors):
                errors.append(str(e))  # np. brak odpowiedzi już przy odblokowaniu
            return {}, errors  # bez odczytu kontrolnego - przetwornik nie odpowiada

        time.sleep(0.05)
        verified, read_errors = self._read_many(written)
        errors.extend(read_errors)
        return verified, errors

    def _all_ok(self, setpoints: dict, verified: dict, errors: list) -> bool:
        if errors:
            return False
        return all(
            k in verified and values_equal(self.params_map[k], verified[k], v)
            for k, v in setpoints.items()
        )

    def _run(self, title: str, fn):
        self.busy_changed.emit(True)
        try:
            errors = fn() or []
            if errors:
                self.error_occurred.emit(f"{title}:\n" + "\n".join(errors))
        except Exception as e:
            self.error_occurred.emit(f"{title}: {e}")
        finally:
            self.busy_changed.emit(False)


    @Slot(str)
    def read_parameter(self, key: str):
        def job():
            results, errors = self._read_many([key])
            if key in results:
                self.param_read_done.emit(key, results[key])
            return errors
        self._run(f"Błąd odczytu '{key}'", job)

    @Slot(str, object)
    def write_parameter(self, key: str, value: object):
        def job():
            verified, errors = self._write_many({key: value})
            if key in verified:
                ok = not errors and values_equal(self.params_map[key], verified[key], value)
                self.param_write_done.emit(key, verified[key], ok)
            return errors
        self._run(f"Błąd zapisu '{key}'", job)

    @Slot(str, list)
    def read_group(self, group_id: str, keys: list):
        def job():
            results, errors = self._read_many(keys)
            self.group_read_done.emit(group_id, results)
            return errors
        self._run(f"Błąd odczytu grupy '{group_id}'", job)

    @Slot(str, dict)
    def write_group(self, group_id: str, setpoints: dict):
        def job():
            verified, errors = self._write_many(setpoints)
            self.group_write_done.emit(group_id, verified, self._all_ok(setpoints, verified, errors))
            return errors
        self._run(f"Błąd zapisu grupy '{group_id}'", job)

    @Slot()
    def read_all(self):
        def job():
            results, errors = self._read_many(list(self.params_map.keys()))
            self.all_read_done.emit(results)
            return errors
        self._run("Błąd odczytu globalnego", job)

    @Slot(dict)
    def write_all(self, all_setpoints: dict):
        def job():
            verified, errors = self._write_many(all_setpoints)
            self.all_write_done.emit(verified, self._all_ok(all_setpoints, verified, errors))
            return errors
        self._run("Błąd zapisu globalnego", job)

    # Akcje i procedury (operations/)

    def request_cancel(self):
        """Wywoływane BEZPOŚREDNIO z wątku GUI (nie sygnałem) - worker jest zajęty procedurą."""
        self._cancel.set()

    @Slot(str, dict, dict)
    def run_operation(self, op_id: str, settings: dict, inputs: dict):
        self._cancel.clear()
        self.busy_changed.emit(True)
        ctx = OperationContext(
            device=self.device,
            slave_id=self.slave_id,
            params_map=self.params_map,
            progress=lambda pct, text: self.op_progress.emit(int(pct), text),
            cancel_event=self._cancel,
        )
        try:
            message = get_operation(op_id)(ctx, settings or {}, inputs or {}) or "Zakończono poprawnie."
            self.op_finished.emit(op_id, True, message, dict(ctx.values))
        except OperationCancelled:
            self.op_finished.emit(op_id, False, "Operacja przerwana przez użytkownika.", dict(ctx.values))
        except Exception as e:
            self.op_finished.emit(op_id, False, str(e), dict(ctx.values))
        finally:
            self.busy_changed.emit(False)