import io
from typing import Any

import pandas as pd

COLUMN_ALIASES: dict[str, list[str]] = {
    "name": ["name", "business_name", "company", "company_name", "business"],
    "category": ["category", "industry", "type", "business_category"],
    "address": ["address", "street_address", "full_address", "street"],
    "city": ["city", "town"],
    "state": ["state", "province", "region"],
    "country": ["country"],
    "continent": ["continent"],
    "locality": ["village", "locality", "area", "suburb", "neighbourhood"],
    "postal_code": ["postal_code", "zip", "pincode", "postcode"],
    "primary_phone": ["phone", "telephone", "primary_phone", "mobile", "contact_number"],
    "primary_email": ["email", "primary_email", "contact_email"],
    "website_url": ["website", "website_url", "url", "domain", "site"],
    "source_record_url": ["source_url", "source_record_url"],
    "description": ["description", "notes"],
    "established_year": ["established_year", "established", "founded", "since"],
}

CSV_TEMPLATE_CONTENT = (
    "name,category,address,locality,city,state,country,postal_code,phone,email,website\n"
    '"Example Waterproofing Co","Waterproofing Services","12 MG Road","Camp","Pune","Maharashtra","India","411001","+91-20-5550101","info@example.com","https://example.com"\n'
)


def parse_import_file(filename: str, content: bytes) -> list[dict[str, Any]]:
    lower = filename.lower()
    if lower.endswith(".csv"):
        df = pd.read_csv(io.BytesIO(content), dtype=str).fillna("")
    elif lower.endswith(".xlsx") or lower.endswith(".xls"):
        df = pd.read_excel(io.BytesIO(content), dtype=str).fillna("")
    else:
        raise ValueError("Unsupported file format. Upload .csv or .xlsx")

    # Normalize column headers
    col_map: dict[str, str] = {}
    df_cols_norm = {str(c).strip().lower().replace(" ", "_"): str(c) for c in df.columns}
    for canonical, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in df_cols_norm:
                col_map[canonical] = df_cols_norm[alias]
                break

    if "name" not in col_map:
        raise ValueError("Import file must include a 'name' or 'business_name' column.")

    records: list[dict[str, Any]] = []
    for idx, row in df.iterrows():
        name_val = str(row[col_map["name"]]).strip()
        if not name_val:
            continue

        rec: dict[str, Any] = {
            "source_name": f"File Import ({filename})",
            "external_id": f"row:{idx + 2}",
        }
        for canonical, col_name in col_map.items():
            val = str(row[col_name]).strip()
            rec[canonical] = val if val else None

        if not rec.get("category"):
            rec["category"] = "General Business"
        records.append(rec)

    return records
