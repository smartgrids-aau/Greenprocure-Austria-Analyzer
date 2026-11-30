"""Credit notes (negative bookings), switched on with GP_CREDITS=net.

A negative booking whose text names a good of a covered group is a credit note for that good (return,
cancellation, wrong delivery, duplicate payment). It stays in its group with a negative mass:
amount x mean mass per euro of the group's purchases in the same municipality. Negative bookings for
subsidies, cost reimbursements, income and internal reallocations are not purchases and move to TARGET
(no emission factor). Where the ledger gives the document type (column Belegart, municipality B), a credit
booked as a cash receipt (CD) is income or a recharge to a third party (e.g. water meters passed on to water
cooperatives) and is treated as not a purchase. The ABC analysis then nets credits against purchases (see ABCAnalyzer).
"""
import os
import re
import pandas as pd

TARGET = "Diverses"
NOT_PURCHASE = (r"förderung|finanzierungsbeitrag|kostenersatz|kost\.?\s?ers|^\s*ersatz\b|einnahmen|flohmarkt|bierkonsum"
                r"|umlage|\bkst\b|accrual|umbuchung|^\s*umb\.|^\s*ub\b|sachaufwand|refund|gutschein|guthaben|musikschul"
                r"|^\s*(treibstoff|diesel)\s+20\d\d")


def on():
    return os.environ.get("GP_CREDITS") == "net"


def apply(runConfig, df_original, df):
    if not on():
        return df
    prod = runConfig.jsonData['columns']['Products']
    cost = runConfig.jsonData['columns']['Cost']
    mass = "Menge (in Gramm)"
    df = df.copy()
    neg = (df[cost] < 0) & (df[prod] != TARGET) & df[prod].notna()
    text = df_original[prod].fillna("").astype(str)
    other = neg & text.str.contains(NOT_PURCHASE, case=False, regex=True)
    if "Belegart" in df_original:
        other = other | (neg & (df_original["Belegart"] == "CD"))
    good = neg & ~other
    pos = (df[cost] > 0) & df[mass].notna() & (df[mass] > 0)
    gpe = df[pos].groupby(prod)[mass].sum() / df[pos].groupby(prod)[cost].sum()
    old = df.loc[good, mass].copy()
    df.loc[good, mass] = df.loc[good, cost] * df.loc[good, prod].map(gpe)
    df.loc[other, prod] = TARGET
    df.loc[other, mass] = float("nan")
    rep = pd.DataFrame({"kind": "credit_for_good", "group": df.loc[good, prod], "text": text[good],
                        "eur": df.loc[good, cost], "mass_g_dataset": old, "mass_g_used": df.loc[good, mass]})
    rep = pd.concat([rep, pd.DataFrame({"kind": "not_purchase", "group": TARGET, "text": text[other],
                                        "eur": df_original.loc[other, cost]})])
    rep.to_csv(os.environ["GP_OUTPUT_DIR"] + "/credits_%s.csv" % runConfig.outFileNameWithoutExtension)
    print("[credits] %s: %d credit notes for goods (%.2f EUR, %.0f kg), %d not purchases (%.2f EUR) -> '%s'" % (
        runConfig.outFileNameWithoutExtension, good.sum(), df.loc[good, cost].sum(), df.loc[good, mass].sum() / 1000,
        other.sum(), df_original.loc[other, cost].sum(), TARGET))
    return df
