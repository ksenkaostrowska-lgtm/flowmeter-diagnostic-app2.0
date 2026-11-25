"""
diag_rejestry.py - Zrzut surowych rejestrów 100..110 z przetwornika.

Użycie (z katalogu głównego projektu):
    python diag_rejestry.py COM3

Pokazuje odczyt BEZ i Z odblokowaniem EEPROM, żeby sprawdzić:
 - czy przetwornik zwraca inne dane po odblokowaniu,
 - czy adresy nie są przesunięte o 1 (czy sensowne dane siedzą w 103 zamiast 104).
"""
import sys

from pymodbus.client import ModbusSerialClient

from communication.DeviceHandle import DeviceHandle

START, END = 100, 110
SLAVE = 1


def dump(dev, title):
    print(f"\n=== {title} ===")
    regs = dev.read_holding_registers(START, END - START + 1, SLAVE)
    for i, r in enumerate(regs):
        addr = START + i
        hi, lo = (r >> 8) & 0xFF, r & 0xFF
        print(f"Rej {addr:3d}: 0x{r:04X}  hi=0x{hi:02X} ({hi:3d})  lo=0x{lo:02X} ({lo:3d})")
    return regs


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else "COM3"
    client = ModbusSerialClient(port=port, baudrate=4800, bytesize=8, parity="N", stopbits=1, timeout=1.0)
    if not client.connect():
        print(f"Nie można otworzyć {port}")
        return
    dev = DeviceHandle(lambda: client)
    try:
        dump(dev, "BEZ odblokowania")
        dev.unlock_eeprom(SLAVE)
        try:
            dump(dev, "PO odblokowaniu 0xABCD")
        finally:
            dev.lock_eeprom(SLAVE)
    finally:
        client.close()

    print("\nOczekiwane dla rej. 104: hi = rok-2013, lo = miesiąc 1..12")
    print("Oczekiwane dla rej. 105: hi = nr fabryczny BCD, lo = wersja HW BCD")


if __name__ == "__main__":
    main()