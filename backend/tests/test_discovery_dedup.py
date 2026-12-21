from app.discovery.deduplicator import _is_duplicate_candidate
from app.discovery.importer import CSV_TEMPLATE_CONTENT, parse_import_file
from app.discovery.normalizer import (
    normalize_business_name,
    normalize_phone,
    normalize_url_and_domain,
)
from app.intelligence.authenticity import (
    evaluate_listing_authenticity,
    extract_established_year_from_text,
)
from app.models.business import Business


def test_normalizers() -> None:
    assert normalize_business_name("ABC Waterproofing Services Pvt. Ltd.") == "abc waterproofing"
    assert normalize_phone("+91 (20) 2447-0101") == "2024470101"
    clean_url, domain = normalize_url_and_domain("www.example.com/about")
    assert clean_url == "https://www.example.com/about"
    assert domain == "example.com"


def test_duplicate_detection_is_accurate_and_conservative() -> None:
    existing = Business(
        organization_id="org-1",
        name="Apex Waterproofing Pvt Ltd",
        normalized_name="apex waterproofing",
        city="Pune",
        primary_phone="+91-20-5550101",
        website_url="https://apexwaterproofing.example",
        normalized_domain="apexwaterproofing.example",
    )

    # Same domain -> duplicate
    assert _is_duplicate_candidate(
        existing, {"name": "Apex WP", "website_url": "http://www.apexwaterproofing.example"}
    )

    # Similar name in DIFFERENT city and different phone -> NOT merged automatically
    assert not _is_duplicate_candidate(
        existing,
        {
            "name": "Apex Waterproofing Solutions",
            "city": "Mumbai",
            "primary_phone": "+91-22-9999000",
        },
    )

    # Shared hosts (google.com, instagram.com, sites.google.com) must NEVER merge different businesses
    prop_hunger = Business(
        organization_id="org-1",
        name="Prop Hunger",
        normalized_name="prop hunger",
        city="Pune",
        website_url="https://www.google.com/search?q=Prop+Hunger",
        normalized_domain="google.com",
    )
    assert not _is_duplicate_candidate(
        prop_hunger,
        {
            "name": "Google Office",
            "website_url": "https://www.google.com/",
            "source_name": "Manual Entry",
        },
    )


def test_csv_import_parser() -> None:
    records = parse_import_file("sample.csv", CSV_TEMPLATE_CONTENT.encode("utf-8"))
    assert len(records) == 1
    assert records[0]["name"] == "Example Waterproofing Co"
    assert records[0]["city"] == "Pune"


def test_authenticity_and_established_year() -> None:
    status, signals = evaluate_listing_authenticity(
        name="Best Top #1 Waterproofing Plumbing Painting Near Me 24x7",
        address="Pune",
        phone=None,
        website_url=None,
        google_review_count=0,
    )
    assert status == "suspicious_review"
    assert len(signals) >= 3

    ok_status, _ = evaluate_listing_authenticity(
        name="Sahyadri Waterproofing Works",
        address="42 Tilak Road, Sadashiv Peth, Pune",
        phone="+91-20-24470000",
        website_url="https://example.org",
        google_rating=4.6,
        google_review_count=28,
        website_reachable=True,
    )
    assert ok_status == "verified_signals"

    assert extract_established_year_from_text("Trusted waterproofing contractor in Pune since 2004.") == 2004
    assert extract_established_year_from_text("Established in 1998 with ISO quality") == 1998
    assert extract_established_year_from_text("No founding date mentioned here.") is None
