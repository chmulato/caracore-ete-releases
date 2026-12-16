"""A borda JSON da API: o núcleo usa números que JSON estrito não representa.

`json.dumps` do Python escreve ``Infinity`` e ``NaN``; o ``JSON.parse`` do browser
recusa os dois. Como o mesmo resultado serve desktop e PWA, a sanitização fica aqui,
na saída HTTP, e não no núcleo: o golden congela a sentinela ``-Infinity`` de
``encontrar_ph_otimo`` no ramo INVIÁVEL e o desktop continua lendo o que sempre leu.
"""

import math
from typing import Any


def json_estruto(o: Any) -> Any:
    """Substitui ``±Infinity`` e ``NaN`` por ``None``, recursivamente."""
    if isinstance(o, bool):
        return o
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: json_estruto(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [json_estruto(x) for x in o]
    return o
