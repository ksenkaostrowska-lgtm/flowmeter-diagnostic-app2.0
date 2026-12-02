"""
communication/type_codec.py - Generyczny silnik bitowy dla rejestrów Modbus.

Obsługiwane opisy parametru (JSON):
  "type": "float32"                      - 2 rejestry, młodsze słowo pierwsze
  "scale": 1000                          - (float) wyświetlana = rejestr * scale, np. m -> mm
  "bit": n                               - pojedynczy bit
  "bit_shift" + "bit_mask"               - wycinek bitowy
  "decimal_part": "hi" | "lo"            - rejestr jako liczba dziesiętna HHLL,
  "decimal_base": 100 (domyślnie)          np. 1301 -> hi = 13, lo = 1
  "format": "bcd"                        - BCD na wyciętej wartości
  "offset": n                            - stały offset (np. rok bazowy 2013)
"""
import struct


def regs_to_float(regs) -> float:
    """[młodsze słowo, starsze słowo] -> float32 (kolejność słów przetwornika)."""
    return struct.unpack(">f", struct.pack(">HH", regs[1], regs[0]))[0]


def float_to_regs(value: float) -> list:
    """float32 -> [młodsze słowo, starsze słowo]."""
    hi, lo = struct.unpack(">HH", struct.pack(">f", float(value)))
    return [lo, hi]


def bcd_to_int(val: int) -> int:
    """BCD o dowolnej liczbie cyfr, np. 0x1111 -> 1111, 0x42 -> 42."""
    result, mult = 0, 1
    while val:
        result += (val & 0x0F) * mult
        val >>= 4
        mult *= 10
    return result


def int_to_bcd(num: int) -> int:
    """1111 -> 0x1111, 42 -> 0x42."""
    result, shift = 0, 0
    while num:
        result |= (num % 10) << shift
        num //= 10
        shift += 4
    return result


def _parse_mask(mask_val) -> int:
    if mask_val is None:
        return 0xFFFF
    return int(mask_val, 16) if isinstance(mask_val, str) else int(mask_val)


class GenericCodec:
    @staticmethod
    def register_count(meta: dict) -> int:
        """Ile rejestrów zajmuje parametr."""
        return 2 if meta.get("type") in ("float32", "uint32") else 1

    @staticmethod
    def needs_current(meta: dict) -> bool:
        """Czy zapis zmienia tylko część rejestru (wymaga read-modify-write)."""
        if meta.get("type") in ("float32", "uint32"):
            return False
        return "bit" in meta or "bit_shift" in meta or "decimal_part" in meta

    @staticmethod
    def decode(raw_registers: list, meta: dict):
        p_type = meta.get("type", "uint16")

        # 1. Float32 (2 rejestry)
        if p_type == "float32":
            val = regs_to_float(raw_registers) * float(meta.get("scale", 1.0))
            return round(val, meta.get("decimals", 2))

                # 2. Liczba 32-bitowa (2 rejestry); word_order: "hi_first" (domyślnie) lub "lo_first"
        if p_type == "uint32":
            r0, r1 = raw_registers[0], raw_registers[1]
            hi, lo = (r1, r0) if meta.get("word_order") == "lo_first" else (r0, r1)
            return (hi << 16) | lo
        val = raw_registers[0]

        # A. Pojedynczy bit
        if "bit" in meta:
            return 1 if val & (1 << int(meta["bit"])) else 0

        # B. Część dziesiętna (np. 1301 -> 13 | 01)
        if "decimal_part" in meta:
            base = int(meta.get("decimal_base", 100))
            val = val // base if meta["decimal_part"] == "hi" else val % base
        else:
            # C. Wycinek bitowy
            shift = int(meta.get("bit_shift", 0))
            mask = _parse_mask(meta.get("bit_mask", 0xFFFF))
            val = (val >> shift) & mask

        # D. BCD
        if meta.get("format") == "bcd":
            val = bcd_to_int(val)

        # E. Offset
        if "offset" in meta:
            val += int(meta["offset"])

        return val

    @staticmethod
    def encode(new_value, meta: dict, current_reg: int = 0) -> list:
        p_type = meta.get("type", "uint16")

        # 1. Float32
        if p_type == "float32":
            return float_to_regs(float(new_value) / float(meta.get("scale", 1.0)))

        num = int(new_value)
                # Liczba 32-bitowa
        if p_type == "uint32":
            hi, lo = (num >> 16) & 0xFFFF, num & 0xFFFF
            return [lo, hi] if meta.get("word_order") == "lo_first" else [hi, lo]

        # A. Offset
        if "offset" in meta:
            num -= int(meta["offset"])

        # B. BCD
        if meta.get("format") == "bcd":
            num = int_to_bcd(num)

        # C. Pojedynczy bit
        if "bit" in meta:
            bit_idx = int(meta["bit"])
            reg_val = current_reg | (1 << bit_idx) if num else current_reg & ~(1 << bit_idx)
            return [reg_val & 0xFFFF]

        # D. Część dziesiętna (read-modify-write)
        if "decimal_part" in meta:
            base = int(meta.get("decimal_base", 100))
            if num < 0 or (meta["decimal_part"] == "lo" and num >= base):
                raise ValueError(f"Wartość {new_value} poza zakresem pola dziesiętnego")
            if meta["decimal_part"] == "hi":
                result = num * base + (current_reg % base)
            else:
                result = (current_reg // base) * base + num
            if result > 0xFFFF:
                raise ValueError(f"Wartość {new_value} nie mieści się w rejestrze")
            return [result]

        # E. Wycinek bitowy (read-modify-write z maską)
        shift = int(meta.get("bit_shift", 0))
        mask = _parse_mask(meta.get("bit_mask", 0xFFFF))
        clean_reg = current_reg & ~(mask << shift)
        new_bits = (num & mask) << shift
        result_reg = clean_reg | new_bits
        return [result_reg & 0xFFFF]