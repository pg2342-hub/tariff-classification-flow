"""Every assumption in one place."""

UA = "tariff-classification-flow/0.1 (+https://github.com/pg2342-hub/tariff-classification-flow)"

# Step 1, Source: public Shopify storefront catalogs (/products.json). Mid-market DTC brands,
# one per product family the flow has to handle. Labels are by category, not by brand.
CATALOGS = [
    {"id": "mens-apparel", "label": "Men's apparel", "domain": "www.taylorstitch.com"},
    {"id": "coastal-apparel", "label": "Men's and women's apparel", "domain": "www.outerknown.com"},
    {"id": "footwear", "label": "Footwear and leather goods", "domain": "thursdayboots.com"},
    {"id": "home-textiles", "label": "Home textiles", "domain": "www.parachutehome.com"},
]
MAX_PER_CATALOG = 150  # products, after variants are folded into their product
MAX_BODY_CHARS = 1800  # product description text sent to the model

# Not merchandise: these are dropped in code before any model call.
NOT_GOODS = (
    "gift card",
    "e-gift",
    "egift",
    "swatch",
    "shipping protection",
    "warranty",
    "route package",
    "donation",
    "sample",
    "mystery",
    "digital",
)

# Resale listings and co-branded items are left out (used goods; another brand's name).
SKIP_TITLES = ("outerworn", "madhappy", "resale", "pre-owned")

# Step 3, Duty: the official USITC HTS REST API (column 1 general rate).
HTS_API = "https://hts.usitc.gov/reststop/search"

MODEL = "claude-opus-5-5"
EFFORT = "low"
# Step 4, Exceptions: anything below this goes to a person.
AUTO_CONFIDENCE = ("high",)
# Lines whose rate depends on the customs value per unit; a retail price is not that value.
VALUE_WORDS = ("valued", "/pair", "per pair", "/doz", "/dozen")
