"""
operations/registry.py - Rejestr akcji i procedur.

Każda operacja to funkcja  fn(ctx, settings, inputs) -> str | None
  ctx      - OperationContext (dostęp do przetwornika, postęp, przerwanie)
  settings - stałe z JSON (np. {"avg_time_s": 180})
  inputs   - wartości wpisane przez użytkownika przed startem (np. {"ref_temp": 22.0})
Zwracany tekst trafia do komunikatu końcowego. Błąd = wyjątek.
"""

_OPERATIONS = {}


class OperationCancelled(Exception):
    """Użytkownik kliknął 'Przerwij'."""


def operation(op_id: str):
    def decorator(fn):
        if op_id in _OPERATIONS:
            raise ValueError(f"Operacja '{op_id}' zarejestrowana dwukrotnie")
        _OPERATIONS[op_id] = fn
        return fn
    return decorator


def get_operation(op_id: str):
    if op_id not in _OPERATIONS:
        raise KeyError(f"Nieznana operacja: '{op_id}'")
    return _OPERATIONS[op_id]


def known_operations() -> set:
    return set(_OPERATIONS)
