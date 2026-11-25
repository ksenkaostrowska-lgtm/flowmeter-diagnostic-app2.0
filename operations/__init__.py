"""
operations - akcje (krótkie komendy) i procedury (długie, z pomiarem) przetwornika.

Import modułów poniżej rejestruje operacje w registry.
Nową operację dodajesz funkcją z dekoratorem @operation("id") w actions.py
lub procedures.py, a w JSON odwołujesz się do niej przez "id".
"""
from operations.registry import operation, get_operation, known_operations, OperationCancelled
from operations import actions, procedures  # noqa: F401  (rejestracja)
