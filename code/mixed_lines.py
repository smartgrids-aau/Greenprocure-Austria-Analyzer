"""Mixed bookings ("Lärchenholz, Schrauben") that would be assigned to a single goods group.

The grouping (TablePreprocessor.ReplaceToCommonTerms) replaces the whole booking text by the name of the first
matching group. A booking that lists several goods therefore carries the mass and emission factor of one of
them. For screws this matters: the mass of such bookings was derived from the price (about 0.6 EUR/kg, while
screws cost 6-15 EUR/kg), so they dominated the screw group (about 15 t of 18.5 t in municipality A).

Rule: a booking whose group is in GROUPS and whose original text consists of several parts (separated by
comma, plus, semicolon, "u." or "und") is moved to the group TARGET. TARGET has no emission factor and is not
listed in WarenTypen, so these bookings are not part of the CO2 analysis (an underestimate, reported in the
paper) and count as not covered in coverage.txt. The grouping rules themselves are not changed.

Switch off with environment variable GP_MIXED=keep (scenario mid_keepmixed).
"""
import os
import re
from pandas import DataFrame

GROUPS = ("Schrauben",)        # groups whose mixed bookings are split off
TARGET = "Diverses"            # group without emission factor
SEPARATORS = r"[,+;]|\bu\.|\bund\b"   # no slash: "Verschraubung1/2"" and "Blindnieten Alu/Flachkopf" are single goods


STRICT = r"(?<!\d),|,(?!\d)|[+;]|\bu\.|\bund\b"
PREFIX = r"^\s*(KE\s+)?(Metro|Bürohandel|Noten|Hornbach|JZ|Bipa|dm-Drog\.?\s?M\.?|Lagerh\.?\s?Tankst\.?|Bücher)\s*[;:,]\s*"
SPEC = r"^\s*(lose|weiß|weiss|\d+([.,]\d+)?\s?(g|kg|m|mm|cm|l|t|stk\.?)\b.*|A\d( .*)?|etc\.?|\d+\s?stk\.?)\s*$"
FEE = r"kartengeb|transport|versand|porto|zustellung|fracht"


def lists_goods(t):
    """True when the text names more than one good: separators inside parentheses, a leading vendor or
    cost-centre prefix, and parts that are only a specification or a fee do not count."""
    t = re.sub(r"\([^)]*\)", "", str(t).strip().rstrip(","))
    t = re.sub(PREFIX, "", t, flags=re.IGNORECASE)
    parts = [p.strip(" .-") for p in re.split(STRICT, t, flags=re.IGNORECASE) if p.strip(" .-")]
    core = [p for p in parts if not re.match(SPEC, p, re.IGNORECASE) and not re.search(FEE, p, re.IGNORECASE)]
    return len(core) > 1


def mixed_mask(original_text, group):
    """True for bookings of one of GROUPS whose original text lists several goods."""
    text = original_text.fillna("").astype(str).str.strip().str.rstrip(",")
    mode = os.environ.get("GP_MIXED")
    if mode == "single_refined":
        return group.notna() & original_text.fillna("").map(lists_goods)
    groups = group.notna() if mode in ("all", "all_strict", "single") else group.isin(GROUPS)
    seps = r"(?<!\d),|,(?!\d)|[+;]|\bu\.|\bund\b" if mode in ("all_strict", "single") else SEPARATORS
    return groups & text.str.contains(seps, flags=re.IGNORECASE, regex=True)


def unreconciled_days(runConfig, df_original, cost):
    """Bookings on days whose sum differs from the ledger's daily subtotal (rows with empty text outside the
    year filter). Only municipality B has such subtotals; elsewhere nothing is flagged."""
    import pandas as pd
    raw = pd.read_excel(runConfig.tableFilePath)
    prod = runConfig.jsonData['columns']['Products']
    date = runConfig.jsonData['columns']['Date']
    year = pd.to_numeric(raw[runConfig.jsonData['columns']['Year']], errors="coerce")
    empty = raw[prod].fillna("").astype(str).str.strip() == ""
    sub = raw[empty & ~year.between(2000, 2100) & raw[date].notna()]
    if sub.empty:
        return pd.Series(False, index=df_original.index)
    subtot = sub.groupby(date)[cost].sum()
    booked = df_original.groupby(date)[cost].sum().reindex(subtot.index).fillna(0)
    bad = subtot.index[(booked - subtot).abs() >= 0.05]
    m = df_original[date].isin(bad)
    print("[single lines] %s: %d days do not match the daily subtotal, %d bookings, %.2f EUR" % (
        runConfig.outFileNameWithoutExtension, len(bad), m.sum(), df_original.loc[m & (df_original[cost] > 0), cost].sum()))
    return m


import pandas as pd


def report(df_original, df_replaced, prod, cost, mass, mask, name):
    t = df_replaced.assign(_m=mask, _c=df_replaced[cost].clip(lower=0), _g=df_replaced[mass].fillna(0))
    g = t[t._m].groupby(prod).agg(rows=("_m", "size"), eur=("_c", "sum"), kg=("_g", lambda v: v.sum() / 1000))
    txt = df_original[prod].fillna("").astype(str)
    for k, pat in {"comma": r"(?<!\d),|,(?!\d)", "und": r"\bund\b", "u.": r"\bu\.", "plus": r"\+", "semi": ";", "decimal": r"\d,\d"}.items():
        g[k] = txt[mask].str.contains(pat, case=False, regex=True).groupby(t.loc[mask, prod]).sum()
    rv = pd.DataFrame({"group": df_replaced.loc[mask, prod], "text": df_original.loc[mask, prod], "eur": t.loc[mask, "_c"], "kg": t.loc[mask, "_g"] / 1000})
    rv.groupby(["group", "text"]).agg(rows=("eur", "size"), eur=("eur", "sum"), kg=("kg", "sum")).reset_index().sort_values(["group", "eur"], ascending=[True, False]).to_csv(
        os.environ["GP_OUTPUT_DIR"] + "/excluded_texts_%s.csv" % name, index=False)
    g.sort_values("eur", ascending=False).to_csv(os.environ["GP_OUTPUT_DIR"] + "/flagged_%s.csv" % name)


def apply(runConfig, df_original: DataFrame, df_replaced: DataFrame) -> DataFrame:
    """df_original: booking table before the grouping, df_replaced: after it (same index)."""
    if os.environ.get("GP_MIXED", "split") == "keep":
        return df_replaced
    prod = runConfig.jsonData['columns']['Products']
    cost = runConfig.jsonData['columns']['Cost']
    mass = "Menge (in Gramm)"
    mask = mixed_mask(df_original[prod], df_replaced[prod])
    in_groups = df_replaced[prod].isin(GROUPS)
    print("[mixed lines] %s: %d of %d bookings of %s are mixed, mass %.0f kg of %.0f kg, expenditure %.0f EUR -> '%s'" % (
        runConfig.outFileNameWithoutExtension, mask.sum(), in_groups.sum(), ", ".join(GROUPS),
        df_replaced.loc[mask, mass].sum() / 1000, df_replaced.loc[in_groups, mass].sum() / 1000,
        df_replaced.loc[mask & (df_replaced[cost] > 0), cost].sum(), TARGET))
    if os.environ.get("GP_MIXED") in ("single", "single_refined"):
        mask = mask | unreconciled_days(runConfig, df_original, cost)
    report(df_original, df_replaced, prod, cost, mass, mask, runConfig.outFileNameWithoutExtension)
    df_replaced = df_replaced.copy()
    df_replaced.loc[mask, prod] = TARGET
    return df_replaced
