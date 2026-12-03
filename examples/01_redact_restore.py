"""Redact, send only codes anywhere you like, restore locally. No keys, no network.

Run: uv run python examples/01_redact_restore.py
"""

from pathlib import Path

from pseudonymizer import MemoryVault, Pseudonymizer, load_roster

HERE = Path(__file__).parent

p = Pseudonymizer(MemoryVault(), load_roster(HERE / "roster.example.csv"))
res = p.redact("Soy Dovessa Velañeda, madre de Tavren Quillo. Mi móvil es 600 00 00 01.")
print(res.text)
# Soy [GUARDIAN_G01], madre de [STUDENT_A01]. Mi móvil es [PHONE_01].

answer = "[GUARDIAN_G01] avisa de que [STUDENT_A01] faltará; responder a [PHONE_01]."
print(p.restore(answer, res.request_id).text)
# Dovessa Velañeda avisa de que Tavren Quillo faltará; responder a 600 00 00 01.

print(res)  # safe to log: no surfaces
