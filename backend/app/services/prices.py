"""Prices on a page, by rules (MARK-5 AC-4, AC-16, EC-2, EC-3): an amount with a currency before or after it, in the
ways shops write them ("1.299,00 €", "$1,299.00", "1 299,00 €", "349,-", "EUR 12.50", "CHF 1'290.–"), and the unit
after it ("pro Woche", "/Nacht", "per month").

``main`` is the page's one price, read in this order:

1. **The shop's own data** (``Facts.offer``, MARK-5 AC-19): the offer of a schema.org ``Product`` in JSON-LD
   (``price``, ``lowPrice`` of an ``AggregateOffer``, a ``priceSpecification`` that is no strike-through price), then
   microdata ``itemprop="price"`` (its ``content`` or text), then ``<meta property="product:price:amount">``. One
   source with exactly one amount wins; one with several different amounts is passed over. Variants and related
   products (``hasVariant``, ``isRelatedTo`` …) are not the page's offer.
2. **The text**: every price in it, without the struck-through ones (EC-13): a price right after "UVP", "statt",
   "vorher", "bisher", "RRP", "was" and the like, or one whose amount the page shows struck through (``del``, ``s``,
   ``strike``, ``text-decoration: line-through``, a strike-through or list price in the shop's data). On a whole page
   exactly one different amount is the price; none or several give None, and the page asks for an area (EC-2).

**In an area** the person chose, the area decides, not the shop's data: its first price that is not struck through;
without any, its first bare number ("749," of a price written in pieces, EC-12) in the page's currency.

``Facts`` are what the page says beside its text (the shop's offer, its currency, the amounts struck through). They
come from the HTML of the simple fetch (``facts_of_html``) and from the browser (``facts_of_parts``), are kept with
each version (``Version.offers``), and let a newly chosen area be read at once on the newest version (AC-20).
"""

from __future__ import annotations

import html as html_lib
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

#: The currencies understood and how the page writes them.
_SYMBOLS = {"€": "€", "eur": "€", "euro": "€", "$": "$", "usd": "$", "us$": "$", "£": "£", "gbp": "£",
            "chf": "CHF", "fr.": "CHF", "sfr.": "CHF"}
#: ISO codes of the shop's data and their sign; another code stays as it is.
_ISO = {"EUR": "€", "USD": "$", "GBP": "£", "CHF": "CHF"}
_CURRENCY = r"(?P<{name}>€|EUR|Euro|US\$|\$|USD|£|GBP|CHF|SFr\.|Fr\.)"
_SEPARATORS = "[.,'’   ]"
_NUMBER = (r"(?P<{name}>\d{{1,3}}(?:" + _SEPARATORS + r"\d{{3}})+(?:[.,](?:\d{{1,2}}|-{{1,2}}|–))?"
           r"|\d+(?:[.,](?:\d{{1,2}}|-{{1,2}}|–))?)")
_UNIT = re.compile(r"\s*(?:(?:pro|per|je)\s+|/\s*)[A-Za-zÄÖÜäöüß]+\.?", re.IGNORECASE)
_PATTERN = re.compile(
    r"(?<![\w.,])(?:" + _CURRENCY.format(name="before") + r"\s?" + _NUMBER.format(name="number_a")
    + "|" + _NUMBER.format(name="number_b") + r"\s?" + _CURRENCY.format(name="after")
    + r"|" + _NUMBER.format(name="number_c") + r"(?P<dash>,-|,–))",
    re.IGNORECASE,
)
#: A bare number in an area ("749,", "1.299", "12,99"): not part of a word, a code or a share ("-40%", "128GB").
_BARE = re.compile(r"(?<![\w.,%/-])(\d{1,3}(?:[.'’   ]\d{3})+|\d+)(?:[.,](\d{1,2}|-{1,2}|–)?)?"
                   r"(?![\w%/]|[.,]\d)")
#: Words that put the price after them out of play: the former or recommended price (EC-13).
_STRUCK_WORDS = re.compile(
    r"(?:\b(?:uvp|statt|anstatt|vorher|bisher|ursprünglich|streichpreis|originalpreis|listenpreis|regulär|"
    r"unverb\.?\s*preisempf\.?|rrp|was|previously|list\s+price|regular\s+price|reg\.))[\s:¹²*]*$",
    re.IGNORECASE,
)
#: How far before a price such a word may stand (on the same line).
_STRUCK_REACH = 24
#: The keys of the shop's data that lead to other products than the page's own.
_OTHER_PRODUCTS = {"hasVariant", "isVariantOf", "isRelatedTo", "isSimilarTo", "isAccessoryOrSparePartFor",
                   "isConsumableFor", "itemListElement", "review", "subjectOf", "workExample"}
_STRIKE_TYPES = ("strikethroughprice", "listprice", "msrp", "srp", "invoiceprice")
_LD = re.compile(r"<script\b[^>]*\btype\s*=\s*[\"']?application/ld\+json[\"']?[^>]*>(.*?)</script\s*>",
                 re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<(meta|[a-z][a-z0-9]*)\b([^>]*)>", re.IGNORECASE)
_ATTR = re.compile(r"([\w:-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))")
_STRUCK_TAGS = re.compile(r"<(del|s|strike)\b[^>]*>(.*?)</\1\s*>", re.IGNORECASE | re.DOTALL)
_STRUCK_STYLE = re.compile(r"<([a-z][a-z0-9]*)\b[^>]*\bstyle\s*=\s*[\"'][^\"']*line-through[^\"']*[\"'][^>]*>"
                           r"(.*?)</\1\s*>",
                           re.IGNORECASE | re.DOTALL)
_ANY_TAG = re.compile(r"<[^>]+>")
#: Limits of what is read of the shop's data.
_LD_MOST = 30
_LD_BYTES = 500_000
_STRUCK_MOST = 200


@dataclass(frozen=True)
class Price:
    value: float
    currency: str
    unit: str
    text: str


@dataclass
class Facts:
    """What the page says of its price beside its text: the shop's own offer, its currency and the amounts it shows
    struck through."""

    offer: Price | None = None
    currency: str = ""
    struck: set[float] = field(default_factory=set)

    def merged(self, other: Facts) -> Facts:
        """Two readings of the same page (simple and in the browser): the first offer, the union of the struck."""
        offer = self.offer or other.offer
        return Facts(offer=offer, currency=(offer.currency if offer else "") or self.currency or other.currency,
                     struck=self.struck | other.struck)

    def stored(self) -> dict[str, Any] | None:
        if not (self.offer or self.currency or self.struck):
            return None
        return {"offer": shown(self.offer) if self.offer else None, "currency": self.currency,
                "struck": sorted(self.struck)}

    @classmethod
    def load(cls, raw: Any) -> Facts:
        if not isinstance(raw, dict):
            return cls()
        offer = raw.get("offer")
        found = None
        if isinstance(offer, dict) and isinstance(offer.get("value"), int | float):
            found = Price(value=float(offer["value"]), currency=str(offer.get("currency") or ""),
                          unit=str(offer.get("unit") or ""), text=str(offer.get("text") or ""))
        struck = {float(value) for value in raw.get("struck") or [] if isinstance(value, int | float)}
        return cls(offer=found, currency=str(raw.get("currency") or ""), struck=struck)


def amount(raw: str) -> float | None:
    """The number of an amount, whatever its separators."""
    text = raw.strip().replace(" ", " ").replace(" ", " ").replace("'", " ").replace("’", " ")
    text = re.sub(r"[.,](?:-{1,2}|–)?$", "", text)
    text = text.replace(" ", "")
    if not text:
        return None
    if "." in text and "," in text:
        decimal = "." if text.rfind(".") > text.rfind(",") else ","
        thousands = "," if decimal == "." else "."
        text = text.replace(thousands, "").replace(decimal, ".")
    elif "," in text:
        head, _, tail = text.rpartition(",")
        text = head.replace(",", "") + ("." + tail if len(tail) != 3 or text.count(",") == 1 and len(tail) < 3
                                        else tail)
    elif "." in text:
        parts = text.split(".")
        if len(parts) > 2 or len(parts[-1]) == 3:
            text = "".join(parts)
    try:
        return float(text)
    except ValueError:
        return None


def _struck_before(text: str, start: int) -> bool:
    """Whether a word of a former or recommended price stands right before ``start``, on the same line."""
    head = text[max(0, start - _STRUCK_REACH):start]
    head = head.rsplit("\n", 1)[-1]
    return bool(_STRUCK_WORDS.search(head))


def _all(text: str) -> list[tuple[Price, bool]]:
    """Every price in a text, in order, and whether a word before it strikes it out."""
    out: list[tuple[Price, bool]] = []
    for match in _PATTERN.finditer(text):
        groups = match.groupdict()
        number = groups.get("number_a") or groups.get("number_b") or groups.get("number_c") or ""
        symbol = (groups.get("before") or groups.get("after") or "€").lower()
        value = amount(number)
        if value is None:
            continue
        after = _UNIT.match(text, match.end())
        unit = " ".join(after.group(0).split()) if after else ""
        whole = match.group(0) + (after.group(0) if after else "")
        out.append((Price(value=value, currency=_SYMBOLS.get(symbol, symbol.upper()), unit=unit,
                          text=" ".join(whole.split())), _struck_before(text, match.start())))
    return out


def find(text: str) -> list[Price]:
    """Every price in a text, in order."""
    return [price for price, _struck in _all(text)]


def _bare(text: str, currency: str, skip: set[float]) -> Price | None:
    """The first bare number of an area that is no struck amount, in the page's currency (EC-12)."""
    for match in _BARE.finditer(text):
        value = amount(match.group(0))
        if value is None or value in skip or _struck_before(text, match.start()):
            continue
        return Price(value=value, currency=currency, unit="", text=" ".join(match.group(0).split()))
    return None


def main(text: str, area: bool = False, facts: Facts | None = None) -> Price | None:
    """The page's price: the shop's offer first (whole page only), then the text without struck prices; in an area its
    first price, else its first bare number (EC-12)."""
    facts = facts or Facts()
    if not area and facts.offer is not None:
        return _as_shown(facts.offer, text)
    found = _all(text)
    struck = {price.value for price, out in found if out} | facts.struck
    live = [price for price, out in found if not out and price.value not in facts.struck]
    if area:
        if live:
            return live[0]
        return _bare(text, facts.currency or (found[0][0].currency if found else ""), struck)
    values = {(price.value, price.currency) for price in live}
    return live[0] if len(values) == 1 else None


def _as_shown(offer: Price, text: str) -> Price:
    """The shop's offer with the words the page shows for it, when the text has that amount."""
    for price in find(text):
        if price.value == offer.value and price.currency == offer.currency:
            return Price(value=offer.value, currency=offer.currency, unit=price.unit or offer.unit, text=price.text)
    return offer


def shown(price: Price) -> dict[str, object]:
    return {"value": price.value, "currency": price.currency, "unit": price.unit, "text": price.text}


def currency_of(text: str) -> str:
    """The currency the text uses most, "" without any."""
    counted = Counter(price.currency for price in find(text))
    return counted.most_common(1)[0][0] if counted else ""


# --- The shop's own data (AC-19) -------------------------------------------------------------------------------------


def _number(raw: Any) -> float | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int | float):
        return float(raw)
    if isinstance(raw, str) and raw.strip():
        text = raw.strip()
        # The shop's data writes a point for the decimals ("749.00", "1299.5"); a page's own writing is read as such.
        if re.fullmatch(r"\d+(?:\.\d+)?", text):
            return float(text)
        written = find(text)
        return written[0].value if written else amount(text)
    return None


def sign(raw: Any) -> str:
    """The sign of a currency the way a shop names it ("EUR", "€", "usd"), "" for none."""
    code = str(raw or "").strip()
    return _ISO.get(code.upper(), _SYMBOLS.get(code.lower(), code.upper()))


def _plain(value: float, currency: str) -> str:
    whole = f"{value:,.2f}"
    if currency in ("€", "CHF") or not currency:
        whole = whole.replace(",", " ").replace(".", ",").replace(" ", ".")
        return f"{whole} {currency}".strip()
    return f"{currency}{whole}"


def _types(node: dict[str, Any]) -> set[str]:
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    return {str(each).rsplit("/", 1)[-1].lower() for each in kinds if each}


def _products(node: Any, out: list[dict[str, Any]], depth: int = 0) -> None:
    """Every ``Product`` of the page itself (not its variants or related products)."""
    if depth > 12:
        return
    if isinstance(node, list):
        for each in node:
            _products(each, out, depth + 1)
        return
    if not isinstance(node, dict):
        return
    if _types(node) & {"product", "productmodel", "vehicle", "car", "book", "softwareapplication"} \
            or ("offers" in node and "@type" in node and "offer" not in _types(node)):
        out.append(node)
    for key, value in node.items():
        if key in _OTHER_PRODUCTS or key == "offers":
            continue
        _products(value, out, depth + 1)


def _offers(product: dict[str, Any], prices: list[tuple[float, str, bool]], struck: set[float]) -> None:
    """The amounts of a product's offers: (amount, currency, new condition) and the strike-through amounts."""
    raw = product.get("offers")
    for offer in raw if isinstance(raw, list) else [raw]:
        if not isinstance(offer, dict):
            continue
        kinds = _types(offer)
        currency = sign(offer.get("priceCurrency"))
        value = _number(offer.get("price"))
        if value is None and "aggregateoffer" in kinds:
            value = _number(offer.get("lowPrice"))
        specs = offer.get("priceSpecification")
        for spec in specs if isinstance(specs, list) else [specs]:
            if not isinstance(spec, dict):
                continue
            spec_value = _number(spec.get("price"))
            if spec_value is None:
                continue
            if str(spec.get("priceType") or "").rsplit("/", 1)[-1].lower() in _STRIKE_TYPES:
                struck.add(spec_value)
            elif value is None:
                value = spec_value
                currency = currency or sign(spec.get("priceCurrency"))
        if value is None or value <= 0:
            continue
        condition = str(offer.get("itemCondition") or "").rsplit("/", 1)[-1].lower()
        prices.append((value, currency, condition in ("", "newcondition")))


def _one(found: list[tuple[float, str, bool]]) -> tuple[float, str] | None:
    """One amount out of a source's offers: the only one, or the only new one."""
    values = {(value, currency) for value, currency, _new in found}
    if len(values) == 1:
        return next(iter(values))
    new = {(value, currency) for value, currency, is_new in found if is_new}
    return next(iter(new)) if len(new) == 1 else None


def _facts(ld: list[str], metas: list[tuple[str, str]], props: list[tuple[str, str]], struck_texts: list[str],
           text: str) -> Facts:
    struck: set[float] = set()
    offer: tuple[float, str] | None = None
    # 1. JSON-LD.
    found: list[tuple[float, str, bool]] = []
    for block in ld[:_LD_MOST]:
        try:
            data = json.loads(block[:_LD_BYTES].strip().removesuffix(";"))
        except (ValueError, RecursionError):
            continue
        products: list[dict[str, Any]] = []
        _products(data, products)
        for product in products:
            _offers(product, found, struck)
    offer = _one(found)
    # 2. Microdata.
    if offer is None:
        currencies = [sign(value) for name, value in props if name.lower() == "pricecurrency" and value.strip()]
        values = [(_number(value), currencies[0] if currencies else "", True)
                  for name, value in props if name.lower() in ("price", "lowprice")]
        offer = _one([(value, currency, new) for value, currency, new in values if value and value > 0])
    # 3. Open Graph product data.
    if offer is None:
        named = {}
        for name, value in metas:
            named.setdefault(name.lower(), value)
        value = _number(named.get("product:price:amount") or named.get("og:price:amount"))
        if value and value > 0:
            offer = (value, sign(named.get("product:price:currency") or named.get("og:price:currency")))
    for each in struck_texts[:_STRUCK_MOST]:
        struck.update(price.value for price in find(each))
    if offer is not None:
        value, currency = offer
        currency = currency or currency_of(text)
        price = Price(value=value, currency=currency, unit="", text=_plain(value, currency))
        struck.discard(value)
        return Facts(offer=price, currency=currency, struck=struck)
    return Facts(currency=currency_of(text), struck=struck)


def _attrs(raw: str) -> dict[str, str]:
    return {name.lower(): html_lib.unescape(next((each for each in values if each), ""))
            for name, *values in _ATTR.findall(raw)}


def _plain_text(fragment: str) -> str:
    return " ".join(html_lib.unescape(_ANY_TAG.sub(" ", fragment)).split())


def facts_of_html(html: str, text: str = "") -> Facts:
    """The facts of a page from its HTML (the simple fetch), by rules."""
    ld = [html_lib.unescape(block) if "&quot;" in block[:200] else block for block in _LD.findall(html)]
    metas: list[tuple[str, str]] = []
    props: list[tuple[str, str]] = []
    for match in _TAG.finditer(html):
        attrs = _attrs(match.group(2))
        prop = attrs.get("itemprop", "")
        if match.group(1).lower() == "meta":
            name = attrs.get("property") or attrs.get("name") or ""
            if re.search(r"price|currency", name, re.IGNORECASE):
                metas.append((name, attrs.get("content", "")))
        if prop.lower() in ("price", "pricecurrency", "lowprice"):
            content = attrs.get("content")
            if content is None:
                rest = html[match.end():match.end() + 200]
                content = _plain_text(rest.split("<", 1)[0])
            props.append((prop, content))
        if len(props) > 100:
            break
    struck = [_plain_text(body) for _tag, body in _STRUCK_TAGS.findall(html)[:_STRUCK_MOST]]
    struck += [_plain_text(body) for _tag, body in _STRUCK_STYLE.findall(html)[:_STRUCK_MOST]]
    return _facts(ld, metas, props, [each for each in struck if len(each) <= 100], text)


def facts_of_parts(parts: Any, text: str = "") -> Facts:
    """The facts of a page as the browser read them (``browser.FACTS``)."""
    if not isinstance(parts, dict):
        return Facts()

    def pairs(raw: Any) -> list[tuple[str, str]]:
        return [(str(each[0] or ""), str(each[1] or "")) for each in raw or [] if isinstance(each, list | tuple)
                and len(each) == 2]

    ld = [str(each) for each in parts.get("ld") or [] if isinstance(each, str)]
    struck = [str(each) for each in parts.get("struck") or [] if isinstance(each, str)]
    return _facts(ld, pairs(parts.get("metas")), pairs(parts.get("props")), struck, text)
