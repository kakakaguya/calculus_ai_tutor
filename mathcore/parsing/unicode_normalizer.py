"""Turn typed/OCR'd Unicode math (x², √x, eˣ, π, ≤, full-width symbols) into ASCII."""

import re
import unicodedata

_SUPERSCRIPTS = {
    "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
    "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
    "⁺": "+", "⁻": "-", "⁽": "(", "⁾": ")",
    "ˣ": "x", "ʸ": "y", "ⁿ": "n", "ᵗ": "t", "ᵃ": "a", "ᵇ": "b",
    "ᵏ": "k", "ᵐ": "m", "ⁱ": "i", "ᶻ": "z", "ᵉ": "e",
}
_SUPERSCRIPT_RUN = re.compile("[" + "".join(_SUPERSCRIPTS) + "]+")

_SYMBOLS = {
    "−": "-", "–": "-", "—": "-",
    "·": "*", "⋅": "*", "∙": "*", "×": "*", "∗": "*",
    "÷": "/",
    "≤": "<=", "≦": "<=", "≥": ">=", "≧": ">=",
    "∞": "oo", "π": "pi",
    "α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "epsilon",
    "θ": "theta", "ϑ": "theta", "λ": "lamda", "μ": "mu", "σ": "sigma",
    "φ": "phi", "ϕ": "phi", "ω": "omega", "τ": "tau", "ρ": "rho", "ψ": "psi",
}

# What a bare radical sign applies to when no parenthesis follows: a number or one name.
_RADICAND = re.compile(r"\s*(\d+(?:\.\d+)?|pi|oo|theta|alpha|beta|[A-Za-z])")


def _replace_superscript(match: re.Match[str]) -> str:
    ascii_run = "".join(_SUPERSCRIPTS[ch] for ch in match.group())
    return "^" + ascii_run if ascii_run.isdigit() else f"^({ascii_run})"


def _replace_radicals(text: str) -> str:
    parts: list[str] = []
    index = 0
    while (root := text.find("√", index)) != -1:
        parts.append(text[index:root])
        rest = text[root + 1 :]
        if rest.lstrip().startswith("("):
            parts.append("sqrt")
            index = root + 1
            continue
        radicand = _RADICAND.match(rest)
        if radicand is None:
            parts.append("√")  # Left in place; the character check reports its position.
            index = root + 1
            continue
        parts.append(f"sqrt({radicand.group(1)})")
        index = root + 1 + radicand.end()
    parts.append(text[index:])
    return "".join(parts)


def normalize_unicode(text: str) -> str:
    # Superscripts first: NFKC would otherwise flatten x² into x2.
    text = _SUPERSCRIPT_RUN.sub(_replace_superscript, text)
    text = unicodedata.normalize("NFKC", text)
    text = "".join(_SYMBOLS.get(ch, ch) for ch in text)
    return _replace_radicals(text)
