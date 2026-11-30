"""Masses of the bookings (group-level price rule), switched off with GP_MASS=dataset.

Every booking of a goods group with an emission factor gets a mass:
1. A mass from a stated quantity is kept when its implied price per kg lies within the group's price range
   (price_per_kg.csv). In municipality B all dataset masses are quantity-based (count x item weight); in
   municipality A a mass is quantity-based when its g/EUR ratio is not shared with another booking of the group.
2. In municipality A, masses that are one fixed g/EUR ratio of the whole group are price-based. They are kept
   when that price lies within the range.
3. All other bookings (price outside the range, or no mass) get amount / price per kg of the group. The price is
   the group's mid price in price_per_kg.csv, or, where none is listed, the group's own price (sum of amount /
   sum of mass of its kept bookings).
Special cases with their own prices: de-icing salt in bulk (tonnage bookings of B), eisFRESSER calcium chloride
granulate, bulk deliveries of flocculants (container bookings of A), screws (price per type, piece count).
The low/high columns of price_per_kg.csv are plausibility bands that detect wrong masses; they are not the
uncertainty of the price. Scenarios: GP_FACTORS=low multiplies every price behind a price-based mass by
PRICE_SPREAD (less mass), high divides it by PRICE_SPREAD, so that the low/high runs cover the factor and the price
uncertainty together. Quantity-based masses are the same in all scenarios.
"""
import os
import re
import pandas as pd
from pandas import DataFrame

HERE = os.path.dirname(os.path.abspath(__file__))
PRICE_SPREAD = 1.5
PRICE_FACTOR = {"low": PRICE_SPREAD, "high": 1 / PRICE_SPREAD}.get(os.environ.get("GP_FACTORS", "mid"), 1.0)
SCEN = {"low": "high", "high": "low"}.get(os.environ.get("GP_FACTORS", "mid"), "mid")   # end of the piece-weight range

SALT = (0.1145, 0.1444, 0.2388)      # EUR/kg, B tonnage bookings: loose 0.11-0.17, big bag 0.23-0.24
EISFRESSER = (1.4, 2.6, 3.4)         # Hagleitner eisFRESSER 21 kg bucket ("10 Kübel" 546 EUR); retail de-icer buckets 1.4-3.3
EISFRESSER_KG_PER_BUCKET = 21
FLOC_BULK = (0.9, 2.33, 2.9)         # A container bookings ("1 Container" = 1,050 kg); PAC IBC 0.92-1.03, drum 2.5-2.9
FLOC_SUSPECT_G_PER_EUR = 2000        # bookings above this ratio are price-estimated bulk deliveries
SCREW_TOOLS = r"schraubendreh|schraubensatz"          # screwdriver sets: tools, not consumables -> no CO2 analysis
SCREW_FITTINGS = r"verschraub"                        # brass pipe fittings: dataset mass (about 140 EUR/kg) kept
SCREW_TYPES = [(r"niet", (16, 40, 90)),               # blind rivets alu/steel: 500 pcs ~0.3 kg, 8-27 EUR
               (r"spax|spanpl|spannpl|holz|schnellbau|schneebau|bohrschraub|borschraub|torband|geländer", (5, 8, 20)),
               (r"", (4, 10, 18))]                    # machine screws, DIN 933 galvanised 4-18 EUR/kg
HEX_BOLT_KG_PER_PIECE = (0.10, 0.15, 0.22)            # 2.78 EUR per bolt: M16 stainless A2 or long galvanised
FUELS = ("Benzin", "Diesel", "Heizöl", "HeizOel", "Pellets", "AdBlue")


def _p(t):
    """price of the current scenario from a (low, mid, high) tuple: mid price times the scenario factor"""
    return t[1] * PRICE_FACTOR


def apply(runConfig, df: DataFrame, df_original: DataFrame = None) -> DataFrame:
    if os.environ.get("GP_MASS", "assumed") == "dataset":
        return df
    prod = runConfig.jsonData['columns']['Products']
    cost = runConfig.jsonData['columns']['Cost']
    mass = "Menge (in Gramm)"
    is_a = "MunicipalityA" in runConfig.outFileNameWithoutExtension
    df = df.copy()
    text = (df_original[prod].reindex(df.index) if df_original is not None else pd.Series("", index=df.index)).fillna("").astype(str).str.lower()
    done = pd.Series(False, index=df.index)
    if is_a:
        done |= _salt(df, text, prod, cost, mass)
        done |= _flocculants(df, prod, cost, mass)
        _regroup_screws(df, text, prod, cost)
    _group_prices(df, prod, cost, mass, done, is_a, text)
    return df


def _salt(df, text, prod, cost, mass):
    s = (df[prod] == "Auftausalz") & (df[cost] > 0)
    eis = s & text.str.contains("eisfresser")
    bulk = s & ~eis & df[mass].notna()
    df.loc[bulk, mass] = df.loc[bulk, cost] / _p(SALT) * 1000
    for i in df.index[eis]:
        n = re.search(r"(\d+)\s*kübel", text[i])
        df.loc[i, mass] = int(n.group(1)) * EISFRESSER_KG_PER_BUCKET * 1000 if n else df.loc[i, cost] / _p(EISFRESSER) * 1000
    print("[mass] de-icing salt: %d bulk bookings %.0f t, %d eisFRESSER bookings %.0f kg" % (bulk.sum(), df.loc[bulk, mass].sum() / 1e6, eis.sum(), df.loc[eis, mass].sum() / 1000))
    return s & (eis | bulk)


def _flocculants(df, prod, cost, mass):
    fl = (df[prod] == "Flockungsmittel") & (df[cost] > 0) & (df[mass] / df[cost] > FLOC_SUSPECT_G_PER_EUR)
    df.loc[fl, mass] = df.loc[fl, cost] / _p(FLOC_BULK) * 1000
    print("[mass] flocculants: %d bulk deliveries %.0f kg" % (fl.sum(), df.loc[fl, mass].sum() / 1000))
    return fl


def _regroup_screws(df, text, prod, cost):
    """screwdriver sets (tools) and brass pipe fittings are not screws: moved to the group without factor"""
    sc = (df[prod] == "Schrauben") & (df[cost] > 0)
    other = sc & (text.str.contains(SCREW_TOOLS) | text.str.contains(SCREW_FITTINGS))
    df.loc[other, prod] = "Diverses"
    print("[mass] screws: %d screwdriver sets and pipe fittings moved to Diverses" % other.sum())


STATED_MASS = r"\d[\d.,]*\s*(?:t|to|tonnen|kg)\b"   # a mass stated in the booking text is never replaced


def _group_prices(df, prod, cost, mass, done, is_a, text):
    import paths
    co2 = pd.read_excel(paths.CO2_FILE)
    with_factor = set(co2.loc[co2[paths.FACTOR_COLUMN].fillna(0) > 0, "Material"])
    table = pd.read_csv(os.path.join(HERE, "price_per_kg.csv")).set_index("Material")
    pos = (df[cost] > 0) & ~done & df[prod].isin(with_factor) & ~df[prod].astype(str).str.contains("|".join(FUELS))
    has = df[mass].notna() & (df[mass] > 0)
    price = df[cost] / df[mass] * 1000                    # EUR/kg implied by the dataset mass
    ratio = (df[mass] / df[cost]).round(1)
    log, unlisted = [], []
    for g, idx in df[pos].groupby(prod).groups.items():
        if g == "Auftausalz":
            continue
        if g not in table.index:
            unlisted.append(g)
            continue
        lo, mid, hi, ref = table.loc[g, ["eur_per_kg_low", "eur_per_kg_mid", "eur_per_kg_high", "eur_per_kg_ref"]]
        h = has[idx]
        if is_a:
            r = ratio[idx][h]
            fixed = h & ratio[idx].isin(set(r[r.duplicated(keep=False)]))
        else:
            fixed = pd.Series(False, index=idx)
        qty = h & ~fixed
        inside = h & price[idx].between(lo, hi)
        stated = h & text[idx].str.contains(STATED_MASS)
        keep = inside | stated                            # plausible masses and masses stated in the text are kept
        n_stated_out = int((stated & ~inside).sum())
        if pd.isna(mid):                                  # mid price: the group's own price of its kept bookings
            k = idx[inside.values]                       # price basis: plausible bookings only
            fallback = ref if not pd.isna(ref) else (lo * hi) ** 0.5     # median of confirmed shop products
            # the group's own price only when its plausible bookings are a solid basis (>= 3 bookings, >= 25 % of spend)
            solid = len(k) >= 3 and df.loc[k, cost].sum() >= 0.25 * df.loc[idx, cost].sum()
            mid = df.loc[k, cost].sum() / df.loc[k, mass].sum() * 1000 if solid else fallback
            if not lo <= mid <= hi:
                mid = fallback
        p = mid * PRICE_FACTOR
        replace = idx[(~keep).values]
        scale = idx[(keep & fixed & ~stated).values] if SCEN != "mid" else idx[:0]   # price-based masses follow the price range
        b = df.loc[replace, mass].fillna(0).sum() / 1000
        df.loc[replace, mass] = df.loc[replace, cost] / p * 1000
        df.loc[scale, mass] = df.loc[scale, mass] / PRICE_FACTOR
        if len(replace) or len(scale):
            log.append("%s: %d replaced (%.0f -> %.0f kg)%s, %d quantity-based kept, price %.2f EUR/kg [%s-%s]" % (
                g, len(replace), b, df.loc[replace, mass].sum() / 1000, ", %d price-based rescaled" % len(scale) if len(scale) else "",
                int((keep & qty).sum()), p, lo, hi) + (", %d stated masses kept outside range" % n_stated_out if n_stated_out else ""))
    print("[mass] group prices (%s prices):\n  %s" % (SCEN, "\n  ".join(log)))
    if unlisted:
        print("[mass] WARNING groups with factor but no price range: %s" % ", ".join(map(str, unlisted)))
