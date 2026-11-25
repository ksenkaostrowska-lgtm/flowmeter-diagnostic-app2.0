"""
communication/DeviceHandle.py - Niskopoziomowy dostęp do rejestrów Modbus.
"""
import time
from contextlib import contextmanager

from communication.type_codec import regs_to_float, float_to_regs

UNLOCK_KEY = 0xABCD   # klucz odblokowania (rej. 24 i 23)
EEPROM_GO = 0xEF12    # rozkaz wykonania komendy (rej. 25)
STATUS_OK = 0x5555    # status w rej. 21 po udanej komendzie
STATUS_ERROR = 0x2222


class DeviceHandle:
    """Warstwa komunikacji z przetwornikiem Modbus (odczyt/zapis rejestrów, EEPROM)."""

    def __init__(self, get_client_fn, min_gap_s: float = 0.05, unlock_delay_s: float = 0.5):
        """
        min_gap_s      - minimalna przerwa między transakcjami Modbus (wolne przetworniki)
        unlock_delay_s - pauza po odblokowaniu pamięci (makra VBA czekały 1 s)
        """
        self._get_client = get_client_fn
        self.min_gap_s = min_gap_s
        self.unlock_delay_s = unlock_delay_s
        self._last_io = 0.0

    def _call(self, what: str, fn, **kwargs):
        """Wywołanie klienta z przerwą między transakcjami i czytelnym błędem."""
        wait = self.min_gap_s - (time.monotonic() - self._last_io)
        if wait > 0:
            time.sleep(wait)
        try:
            return fn(**kwargs)
        except Exception as e:
            raise RuntimeError(f"{what}: brak odpowiedzi przetwornika ({e})") from e
        finally:
            self._last_io = time.monotonic()

    def get_client(self):
        client = self._get_client()
        if not client:
            raise ConnectionError("Brak połączenia Modbus!")
        return client

    def read_holding_registers(self, address: int, count: int, slave_id: int = 1) -> list:
        client = self.get_client()
        rr = self._call(f"Odczyt rej. {address} (x{count})", client.read_holding_registers,
                        address=address, count=count, device_id=slave_id)
        if rr is None or rr.isError():
            raise RuntimeError(f"Błąd odczytu rejestru {address} (ilość: {count}): {rr}")
        return list(rr.registers)

    def write_holding_registers(self, address: int, values: list, slave_id: int = 1):
        client = self.get_client()
        values = [int(v) & 0xFFFF for v in values]
        if len(values) == 1:
            wr = self._call(f"Zapis rej. {address} = 0x{values[0]:04X}", client.write_register,
                            address=address, value=values[0], device_id=slave_id)
        else:
            wr = self._call(f"Zapis rej. {address}..{address + len(values) - 1}", client.write_registers,
                            address=address, values=values, device_id=slave_id)
        if wr is None or wr.isError():
            raise RuntimeError(f"Błąd zapisu rejestru {address} wartościami {values}: {wr}")

    def read_float(self, address: int, slave_id: int = 1) -> float:
        return regs_to_float(self.read_holding_registers(address, 2, slave_id))

    def write_float(self, address: int, value: float, slave_id: int = 1):
        self.write_holding_registers(address, float_to_regs(value), slave_id)

    def unlock_eeprom(self, slave_id: int = 1, reg23: int = UNLOCK_KEY):
        """24 <- 0xABCD, 23 <- reg23 (domyślnie 0xABCD; zerowanie liczników wymaga 0x0000)."""
        self.write_holding_registers(24, [UNLOCK_KEY], slave_id)
        self.write_holding_registers(23, [reg23], slave_id)
        time.sleep(self.unlock_delay_s)

    def lock_eeprom(self, slave_id: int = 1):
        """Blokuje pamięć wpisując 0x0000 do rejestru 24."""
        try:
            self.write_holding_registers(24, [0x0000], slave_id)
            time.sleep(0.1)
        except Exception:
            pass

    @contextmanager
    def eeprom_session(self, slave_id: int = 1, reg23: int = UNLOCK_KEY):
        """with device.eeprom_session(): ...  -> odblokowanie, a na końcu zawsze blokada."""
        self.unlock_eeprom(slave_id, reg23)
        try:
            yield
        finally:
            self.lock_eeprom(slave_id)

    def eeprom_command_status(self, command_code: int, delay_s: float = 1.5, slave_id: int = 1) -> int:
        """Kod -> Rej 21, rozkaz 0xEF12 -> Rej 25, czekanie. Zwraca status z Rej 21."""
        self.write_holding_registers(21, [command_code], slave_id)
        time.sleep(0.3)
        self.write_holding_registers(25, [EEPROM_GO], slave_id)
        time.sleep(delay_s)
        return self.read_holding_registers(21, 1, slave_id)[0]

    def execute_eeprom_command(self, command_code: int, delay_s: float = 1.5, slave_id: int = 1) -> bool:
        return self.eeprom_command_status(command_code, delay_s, slave_id) == STATUS_OK