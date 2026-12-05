import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from gradbridge import create_app
from gradbridge.features.communities.community_constants import COUNTRY_HUBS
from gradbridge.features.communities.community_db import (
    create_community,
    ensure_indexes,
    migrate_legacy_communities,
)

UNIVERSITIES = [
    ("Arizona State University", "USA"),
    ("University of Waterloo", "Canada"),
    ("University of Melbourne", "Australia"),
    ("Technical University of Munich", "Germany"),
]

app = create_app()
with app.app_context():
    ensure_indexes()
    migrated = migrate_legacy_communities()
    added = 0
    for country in COUNTRY_HUBS:
        added += create_community(f"{country} Hub", country, "country", "seed@gradbridge.local")
    for name, country in UNIVERSITIES:
        added += create_community(name, country, "university", "seed@gradbridge.local")
    print(
        f"Indexes ready. Migrated {migrated} legacy communities. "
        f"Added {added} communities (existing ones were skipped)."
    )
