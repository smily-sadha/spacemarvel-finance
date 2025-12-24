import re
from copy import deepcopy
from universal_canonical_schema import UNIVERSAL_CANONICAL_SCHEMA


# -----------------------------
# REGEX PATTERNS
# -----------------------------
DATE_PATTERNS = [
    re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b"),
    re.compile(r"\b[A-Za-z]{3,9},?\s+\d{1,2}\s+\d{4}\b")
]

EMAIL_RE = re.compile(r"[\w\.-]+@[\w\.-]+\.\w+")
MONEY_RE = re.compile(r"[\$₹€]\s*([\d,]+\.\d{2})")
NUMBER_RE = re.compile(r"\b\d{3,}\b")


# -----------------------------
# HELPERS
# -----------------------------
def flatten_tables(tables):
    flat = []
    for table in tables:
        for row in table:
            flat.extend(row)
    return flat


def cleanup_audit(canonical):
    audit = canonical.get("audit", {})
    if not audit.get("validation_errors"):
        audit.pop("validation_errors", None)
    if not audit.get("source_traceability"):
        audit.pop("source_traceability", None)
    if not audit:
        canonical.pop("audit", None)


def set_if_empty(canonical, path, value):
    """Set value only if field is currently None"""
    if not value:
        return False
    keys = path.split(".")
    ref = canonical
    for k in keys[:-1]:
        ref = ref[k]
    if ref[keys[-1]] is None:
        ref[keys[-1]] = value
        return True
    return False


def clean_money(val):
    return (
        val.replace("₹", "")
        .replace("$", "")
        .replace("€", "")
        .replace(",", "")
        .strip()
    )


# -----------------------------
# MAIN MAPPER
# -----------------------------
def map_to_canonical(content):
    canonical = deepcopy(UNIVERSAL_CANONICAL_SCHEMA)

    paragraphs = content.get("paragraphs", [])
    tables = content.get("tables", [])
    all_text = paragraphs + flatten_tables(tables)

    # =================================================
    # 1️⃣ TABLE-FIRST EXTRACTION (HIGH CONFIDENCE)
    # =================================================
    for table in tables:

        # ---- Metadata table (Invoice No / Date) ----
        for row in table:
            for i in range(0, len(row) - 1, 2):
                label = row[i].lower().strip()
                value = row[i + 1].strip()

                if "invoice" in label and "no" in label:
                    if set_if_empty(canonical, "document_metadata.document_number", value):
                        canonical["audit"]["source_traceability"].append(
                            {"field": "document_metadata.document_number", "value": value}
                        )

                if "invoice" in label and "date" in label:
                    if set_if_empty(canonical, "document_metadata.document_date", value):
                        canonical["audit"]["source_traceability"].append(
                            {"field": "document_metadata.document_date", "value": value}
                        )

        # ---- Bill To block ----
        if len(table) == 1 and len(table[0]) == 2:
            left = table[0][0].lower()
            if "bill to" in left:
                lines = table[0][0].split("\n")
                if len(lines) > 1:
                    set_if_empty(canonical, "buyer.name", lines[1].strip())
                if len(lines) > 2:
                    set_if_empty(canonical, "buyer.email", lines[2].strip())
                if len(lines) > 3:
                    set_if_empty(canonical, "buyer.address", lines[3].strip())

        # ---- Line items table ----
        header = [h.lower() for h in table[0]]
        if {"qty", "rate", "amount"}.issubset(set(header)):
            idx = {h: header.index(h) for h in header}
            for row in table[1:]:
                canonical["line_items"].append({
                    "description": row[0],
                    "quantity": row[idx["qty"]],
                    "unit_price": clean_money(row[idx["rate"]]),
                    "line_total": clean_money(row[idx["amount"]])
                })

        # ---- Totals table ----
        for row in table:
            if len(row) == 2:
                label = row[0].lower()
                value = clean_money(row[1])

                if "subtotal" in label:
                    set_if_empty(canonical, "totals.subtotal", value)
                elif "tax" in label:
                    set_if_empty(canonical, "totals.tax_total", value)
                elif "total" in label or "balance due" in label:
                    set_if_empty(canonical, "totals.grand_total", value)
                    set_if_empty(canonical, "totals.balance_due", value)

    # =================================================
    # 2️⃣ EXISTING REGEX / TEXT FALLBACK (UNCHANGED)
    # =================================================

    # DOCUMENT NUMBER (regex fallback)
    for t in all_text:
        if "invoice" in t.lower():
            nums = NUMBER_RE.findall(t)
            if nums and set_if_empty(
                canonical, "document_metadata.document_number", nums[0]
            ):
                canonical["audit"]["source_traceability"].append(
                    {"field": "document_metadata.document_number", "value": nums[0]}
                )
                break

    # DOCUMENT DATE
    for t in all_text:
        for pattern in DATE_PATTERNS:
            m = pattern.search(t)
            if m and set_if_empty(
                canonical, "document_metadata.document_date", m.group()
            ):
                canonical["audit"]["source_traceability"].append(
                    {"field": "document_metadata.document_date", "value": m.group()}
                )
                break
        if canonical["document_metadata"]["document_date"]:
            break

    # SELLER EMAIL
    for t in all_text:
        m = EMAIL_RE.search(t)
        if m and set_if_empty(canonical, "seller.email", m.group()):
            canonical["audit"]["source_traceability"].append(
                {"field": "seller.email", "value": m.group()}
            )
            break

    # TOTAL (ignore 0.00)
    amounts = []
    for t in all_text:
        for m in MONEY_RE.findall(t):
            try:
                amounts.append(float(m.replace(",", "")))
            except ValueError:
                pass

    if amounts:
        max_total = max(amounts)
        if max_total > 0 and set_if_empty(
            canonical, "totals.grand_total", f"{max_total:.2f}"
        ):
            canonical["totals"]["balance_due"] = f"{max_total:.2f}"
            canonical["audit"]["source_traceability"].append(
                {"field": "totals.grand_total", "value": f"{max_total:.2f}"}
            )

    # -----------------------------
    # CLEAN AUDIT
    # -----------------------------
    cleanup_audit(canonical)

    return canonical
