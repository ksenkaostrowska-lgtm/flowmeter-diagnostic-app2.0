"""
operations/procedures.py - Procedury pomiarowe (trwają, mają postęp i można je przerwać).

Obie procedury liczy SAM przetwornik: aplikacja podaje temperaturę odniesienia,
uruchamia uśrednianie bitem w rej. 19, czeka, zatrzymuje, odczytuje wynik
i zatwierdza go komendą EEPROM. Kolejność kroków jak w makrach VBA.
"""
import time

from operations.context import OperationError
from operations.registry import operation

BIT_LONG_TIMES = 1 << 7      # rej. 19 bit 7  - pomiar długich czasów (poprawki ścieżek)
BIT_PT1000_CAL = 1 << 13     # rej. 19 bit 13 - kalibracja Pt1000
BIT_PT1000_ENABLED = 1 << 5  # rej. 18 bit 5  - warunek kalibracji Pt1000 (komórka Q65)


@operation("path_correction")
def path_correction(ctx, settings, inputs):
    """CommandButton14: pomiar długich czasów i obliczenie poprawek długości ścieżek (0x111C)."""
    avg_s = float(settings.get("avg_time_s", 180))
    ref_temp = float(inputs["ref_temp"])
    started = False

    try:
        ctx.progress(2, "Start pomiaru długich czasów...")
        ctx.unlock()
        ctx.set_bits(19, BIT_LONG_TIMES)          # start (P48 = P44 + 2^7)
        started = True
        ctx.lock()
        time.sleep(1.0)

        # temperatura do reji[0,1] - zapis w widoku ZABLOKOWANYM (jak w makrze)
        ctx.write_float(0, ref_temp)
        ctx.unlock()
        time.sleep(1.0)

        ctx.sleep(avg_s, "Uśrednianie długich czasów", pct_from=5, pct_to=85)

        ctx.progress(86, "Stop pomiaru...")
        ctx.clear_bits(19, BIT_LONG_TIMES)        # stop (P49 = P44 - 2^7)
        started = False
        time.sleep(1.0)

        ctx.progress(88, "Odczyt wyznaczonych poprawek...")
        corr = [ctx.read_param(k) for k in ("corr_ab", "corr_cd", "corr_ef")]
        ctx.lock()
        time.sleep(1.0)
        for k in ("temp_ab", "temp_cd", "temp_ef"):
            ctx.read_param(k)                      # widok zablokowany

        ctx.progress(93, "Zapis poprawek do EEPROM...")
        ctx.unlock()
        ctx.eeprom_command(0x111C, delay_s=1.0, name="(poprawki ścieżek)")
    finally:
        if started:  # przerwanie lub błąd w trakcie pomiaru -> zatrzymaj pomiar
            try:
                ctx.unlock()
                ctx.clear_bits(19, BIT_LONG_TIMES)
            except Exception:
                pass
        ctx.lock()

    ctx.progress(100, "Gotowe")
    return ("Obliczenie poprawne.\nPoprawki [mm]: AB = {:.2f}, CD = {:.2f}, EF = {:.2f}"
            .format(*corr))


@operation("pt1000_calibration")
def pt1000_calibration(ctx, settings, inputs):
    """CommandButton35: kalibracja Pt1000 i obliczenie poprawki dT (0x112A)."""
    avg_s = float(settings.get("avg_time_s", 60))
    ref_temp = float(inputs["ref_temp"])
    orig_19 = None

    try:
        ctx.progress(2, "Sprawdzanie warunku (rej. 18 bit 5)...")
        ctx.unlock()
        time.sleep(1.0)
        r18 = ctx.read_reg(18)
        ctx.values["pt1000_flag"] = 1 if r18 & BIT_PT1000_ENABLED else 0
        if not r18 & BIT_PT1000_ENABLED:
            raise OperationError("Kalibracja niedostępna: rej. 18 bit 5 = 0 (pomiar Pt1000 wyłączony).")

        orig_19 = ctx.read_reg(19)                 # P86 - zapamiętanie
        time.sleep(1.0)
        ctx.write_reg(19, BIT_PT1000_CAL)          # start: 0x2000 (jak w makrze)
        time.sleep(1.0)
        ctx.write_float(78, ref_temp)              # temperatura wzorcowa -> rej. 78/79
        time.sleep(1.0)

        ctx.sleep(avg_s, "Kalibracja Pt1000 – uśrednianie", pct_from=5, pct_to=80)

        ctx.progress(81, "Stop kalibracji...")
        # makro wpisuje 0x0000; przywracamy poprzednią wartość (np. kanał wyzwalania) bez bitu 13
        ctx.write_reg(19, orig_19 & ~BIT_PT1000_CAL)
        orig_19 = None
        time.sleep(3.0)

        ctx.progress(85, "Odczyt poprawki dT...")
        dt = ctx.read_param("pt1000_dt")

        ctx.progress(88, "Zapis poprawki do EEPROM...")
        ctx.eeprom_command(0x112A, delay_s=2.0, name="(kalibracja Pt1000)")
    finally:
        if orig_19 is not None:  # przerwanie w trakcie -> zatrzymaj kalibrację
            try:
                ctx.write_reg(19, orig_19 & ~BIT_PT1000_CAL)
            except Exception:
                pass
        ctx.lock()

    ctx.sleep(5.0, "Odczyt temperatury", pct_from=92, pct_to=99)
    for k in ("temp_ab", "temp_cd", "temp_ef"):
        ctx.read_param(k)
    ctx.progress(100, "Gotowe")
    return f"Obliczenie poprawne.\nPoprawka dT = {dt:.3f} °C"
