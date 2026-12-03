"""Amounts in words for UAE Dirham documents (English)."""

from decimal import ROUND_HALF_UP, Decimal

ONES = (
    "Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen "
    "Fifteen Sixteen Seventeen Eighteen Nineteen"
).split()
TENS = "_ _ Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety".split()
SCALES = ((10**9, "Billion"), (10**6, "Million"), (10**3, "Thousand"))


def below_thousand(n: int) -> str:
    parts = []
    if n >= 100:
        parts.append(ONES[n // 100] + " Hundred")
        n %= 100
        if not n:
            return " ".join(parts)
    if n >= 20:
        word = TENS[n // 10]
        if n % 10:
            word += "-" + ONES[n % 10]
        parts.append(word)
    elif n or not parts:
        parts.append(ONES[n])
    return " ".join(parts)


def integer_words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts = []
    for size, name in SCALES:
        if n >= size:
            parts.append(below_thousand(n // size) + " " + name)
            n %= size
    if n:
        parts.append(below_thousand(n))
    return " ".join(parts)


def dirhams_in_words(amount) -> str:
    value = Decimal(amount).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if value < 0:
        raise ValueError("Amounts in words must not be negative")
    dirhams, fils = divmod(int(value * 100), 100)
    if dirhams == 0 and fils:
        return "UAE " + integer_words(fils) + " Fils Only"
    text = "UAE Dirham " + integer_words(dirhams)
    if fils:
        text += " and " + integer_words(fils) + " Fils"
    return text + " Only"
