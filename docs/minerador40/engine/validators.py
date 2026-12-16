"""
Validadores de entrada para as rotas Flask do Minerador 4.0.

Centralizam coerção numérica e checagem de faixas para reduzir o uso
de `except Exception` genérico nas rotas e devolver mensagens 400
claras ao cliente quando o payload está fora do contrato esperado.
"""

from typing import Any, Optional


class ValidationError(ValueError):
    """Erro de validação de entrada da API (mapeia para HTTP 400)."""

    def __init__(self, message: str, field: Optional[str] = None) -> None:
        super().__init__(message)
        self.message = message
        self.field = field


def parse_float(
    value: Any,
    field: str,
    default: Optional[float] = None,
    min_value: Optional[float] = None,
    max_value: Optional[float] = None,
    allow_none: bool = False,
) -> Optional[float]:
    """
    Converte ``value`` em float aplicando defaults e faixa.

    - ``None`` retorna ``default`` (ou erro se ``allow_none`` for False e não houver default).
    - Strings vazias são tratadas como ausência (mesmo caminho do ``None``).
    - Valores não numéricos levantam :class:`ValidationError`.
    - ``min_value``/``max_value`` aplicam faixa fechada.
    """
    if value is None or (isinstance(value, str) and value.strip() == ""):
        if default is not None:
            value_f = float(default)
        elif allow_none:
            return None
        else:
            raise ValidationError(
                f"Campo '{field}' é obrigatório.", field=field
            )
    else:
        try:
            value_f = float(value)
        except (TypeError, ValueError):
            raise ValidationError(
                f"Campo '{field}' deve ser numérico (recebido: {value!r}).",
                field=field,
            )

    if value_f != value_f:  # NaN
        raise ValidationError(f"Campo '{field}' não pode ser NaN.", field=field)
    if value_f in (float("inf"), float("-inf")):
        raise ValidationError(f"Campo '{field}' não pode ser infinito.", field=field)

    if min_value is not None and value_f < min_value:
        raise ValidationError(
            f"Campo '{field}' deve ser ≥ {min_value} (recebido: {value_f}).",
            field=field,
        )
    if max_value is not None and value_f > max_value:
        raise ValidationError(
            f"Campo '{field}' deve ser ≤ {max_value} (recebido: {value_f}).",
            field=field,
        )

    return value_f


def parse_ph(
    value: Any,
    field: str,
    default: Optional[float] = None,
) -> float:
    """Atalho para faixa de pH (0–14), exigindo valor presente ou default."""
    result = parse_float(value, field, default=default, min_value=0.0, max_value=14.0)
    assert result is not None  # parse_float garante quando há default
    return result


def parse_percent(
    value: Any,
    field: str,
    default: Optional[float] = None,
) -> float:
    """Atalho para faixa percentual 0–100."""
    result = parse_float(value, field, default=default, min_value=0.0, max_value=100.0)
    assert result is not None
    return result


def parse_non_negative(
    value: Any,
    field: str,
    default: Optional[float] = None,
    max_value: Optional[float] = None,
) -> float:
    """Atalho para valores ≥ 0 (volumes, concentrações, receitas)."""
    result = parse_float(
        value, field, default=default, min_value=0.0, max_value=max_value
    )
    assert result is not None
    return result


def parse_positive(
    value: Any,
    field: str,
    default: Optional[float] = None,
    max_value: Optional[float] = None,
) -> float:
    """Atalho para valores estritamente > 0 (volumes que não podem ser zero)."""
    result = parse_float(
        value, field, default=default, min_value=0.0, max_value=max_value
    )
    assert result is not None
    if result == 0.0:
        raise ValidationError(
            f"Campo '{field}' deve ser maior que zero.", field=field
        )
    return result


def parse_str(
    value: Any,
    field: str,
    default: str = "",
    max_length: int = 200,
    allowed: Optional[list] = None,
) -> str:
    """Coerção segura para string com limite de tamanho e whitelist opcional."""
    if value is None:
        return default
    text = str(value).strip()
    if len(text) > max_length:
        raise ValidationError(
            f"Campo '{field}' excede {max_length} caracteres.", field=field
        )
    if allowed is not None and text and text not in allowed:
        raise ValidationError(
            f"Campo '{field}' deve ser um de {allowed} (recebido: {text!r}).",
            field=field,
        )
    return text or default
