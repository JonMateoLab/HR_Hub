# Testing
- `pytest -m "not data and not evals"`: unit con fixtures sintéticos pequeños, etiquetados como sintéticos. Es la puerta de cada commit.
- `pytest -m data`: reconciliación contra `../sources/` reales (Book1 + PRD desbloqueado). Si faltan, se salta **con aviso explícito**, nunca como "pass".
- `pytest -m evals`: golden set de Consulta (llama a `claude`), opt-in.
- Invariantes: suma hijos = padre; grand total = MMB; ratios sobre sumas; nunca mezclar k$ con k€; determinismo (hash).
- Frontend: Playwright smoke de las 5 lentes y captura de pantalla obligatoria en cada cambio de UI.
