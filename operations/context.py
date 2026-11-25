"""
operations/context.py - To, czego operacja potrzebuje ponad DeviceHandle.

Protokół przetwornika (odblokowanie, komenda EEPROM, floaty) jest TYLKO w DeviceHandle.
Kontekst:
  - przekazuje wywołania do DeviceHandle z zapamiętanym slave_id,
  - zamienia status komendy EEPROM na wyjątek z czytelnym komunikatem,
  - dekoduje parametry wg JSON i zbiera wyniki dla GUI (ctx.values),
  - obsługuje postęp i przerwanie (ctx.sleep, ctx.progress).
"""
import time

from communication.DeviceHandle import UNLOCK_KEY, STATUS_OK, STATUS_ERROR
from communication.type_codec import GenericCodec
from operations.registry import OperationCancelled


class OperationError(RuntimeError):
    pass


class OperationContext:
    def __init__(self, device, slave_id, params_map, progress, cancel_event):
        self.device = device
        self.slave_id = slave_id
        self.params_map = params_map
        self._progress = progress
        self._cancel = cancel_event
        self.values = {}  # odczytane parametry -> GUI zaktualizuje tabelę

    # ---------------- postęp i przerwanie ----------------
    def progress(self, pct: float, text: str):
        self._progress(max(0, min(100, pct)), text)

    def check_cancel(self):
        if self._cancel.is_set():
            raise OperationCancelled()

    def sleep(self, seconds: float, text: str = "", pct_from: float = None, pct_to: float = None):
        """Czekanie z możliwością przerwania i paskiem postępu."""
        end = time.monotonic() + seconds
        while True:
            self.check_cancel()
            left = end - time.monotonic()
            if left <= 0:
                break
            if text and pct_from is not None:
                done = 1.0 - left / seconds if seconds > 0 else 1.0
                self.progress(pct_from + (pct_to - pct_from) * done, f"{text} (zostało {int(left) + 1} s)")
            time.sleep(min(0.2, left))

    # ---------------- przekazanie do DeviceHandle ----------------
    def unlock(self, reg23: int = UNLOCK_KEY):
        self.device.unlock_eeprom(self.slave_id, reg23)

    def lock(self):
        self.device.lock_eeprom(self.slave_id)

    def read_reg(self, address: int) -> int:
        return self.device.read_holding_registers(address, 1, self.slave_id)[0]

    def write_reg(self, address: int, value: int):
        self.device.write_holding_registers(address, [value], self.slave_id)

    def read_float(self, address: int) -> float:
        return self.device.read_float(address, self.slave_id)

    def write_float(self, address: int, value: float):
        self.device.write_float(address, value, self.slave_id)

    # ---------------- skróty ----------------
    def set_bits(self, address: int, mask: int) -> int:
        """Ustawia bity (read-modify-write). Zwraca poprzednią wartość rejestru."""
        old = self.read_reg(address)
        self.write_reg(address, old | mask)
        return old

    def clear_bits(self, address: int, mask: int) -> int:
        old = self.read_reg(address)
        self.write_reg(address, old & ~mask)
        return old

    def eeprom_command(self, code: int, delay_s: float = 1.0, name: str = ""):
        """Komenda EEPROM; zamiast zwracać False rzuca wyjątek z opisem."""
        status = self.device.eeprom_command_status(code, delay_s, self.slave_id)
        if status != STATUS_OK:
            what = "błąd (0x2222)" if status == STATUS_ERROR else f"status 0x{status:04X}"
            raise OperationError(f"Przetwornik odrzucił komendę 0x{code:04X} {name}: {what}")

    # ---------------- parametry z JSON ----------------
    def read_param(self, key: str):
        """Odczyt parametru wg opisu z JSON (dekodowanie, skala). Wynik trafia do GUI."""
        meta = self.params_map[key]
        count = 2 if meta.get("type") == "float32" else 1
        raw = self.device.read_holding_registers(meta["register"], count, self.slave_id)
        value = GenericCodec.decode(raw, meta)
        self.values[key] = value
        return value