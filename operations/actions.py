"""
operations/actions.py - Krótkie komendy bez wartości (przycisk -> wykonaj).
"""
from operations.registry import operation

BIT_SOFT_RESET = 1 << 14   # rej. 19, bit 14


@operation("reset_totalizers")
def reset_totalizers(ctx, settings, inputs):
    """CommandButton21: 24 <- 0xABCD, 23 <- 0x0000 (!), komenda 0x1121."""
    ctx.progress(10, "Zerowanie liczników...")
    ctx.unlock(reg23=0x0000)
    try:
        ctx.eeprom_command(0x1121, delay_s=2.0, name="(zerowanie liczników)")
    finally:
        ctx.lock()
    return "Liczniki objętości zostały wyzerowane."


@operation("software_reset")
def software_reset(ctx, settings, inputs):
    """CommandButton33: ustawienie bitu 14 w rej. 19 -> reset procesora D4."""
    ctx.progress(10, "Reset procesora D4...")
    ctx.unlock()
    try:
        ctx.set_bits(19, BIT_SOFT_RESET)
    finally:
        ctx.lock()  # po resecie może nie odpowiedzieć - lock ignoruje błędy
    return "Wysłano reset procesora D4. Odczytaj parametry ponownie za kilka sekund."
