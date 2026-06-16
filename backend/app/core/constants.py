from datetime import date

BHAVCOPY_FORMAT_CHANGE = date(2024, 7, 8)

FUNDS = {
    "mirae_large_cap": {
        "scheme_code": "118825",
        "name": "Mirae Asset Large Cap Fund",
        "slug": "mirae-large-cap",
        "inception_date": "2013-01-01",
    },
    "nippon_growth": {
        "scheme_code": "118668",
        "name": "Nippon India Growth Fund",
        "slug": "nippon-growth",
        "inception_date": "2013-01-02",
    },
    "ppfas_flexi": {
        "scheme_code": "122639",
        "name": "Parag Parikh Flexi Cap Fund",
        "slug": "ppfas-flexi",
        "inception_date": "2013-05-28",
    },
}
# NOTE: slugs and inception_dates used by seed.py to populate funds table

BENCHMARKS = {
    "nifty_100":        "Nifty 100 TRI",
    "nifty_midcap_150": "Nifty Midcap 150 TRI",
    "nifty_500":        "Nifty 500 TRI",
}

AMFI_NAV_WINDOW_DAYS = 90
AMFI_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/95.0"
