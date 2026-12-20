"""Constants for Home Glance."""

DOMAIN = "home_glance"

CONF_CARDS = "cards"
CONF_KEY = "key"
CONF_KIND = "kind"
CONF_ENTITY = "entity"
CONF_ENTITIES = "entities"
CONF_ATTRIBUTE = "attribute"
CONF_LABEL = "label"
CONF_MATCH = "match"

KIND_ENTITY = "entity"
KIND_COUNT = "count"

FEED_URL = "/api/home_glance/feed.json"
DATA_VIEW_REGISTERED = f"{DOMAIN}_view_registered"

KEY_PATTERN = r"^[a-z0-9_]{1,32}$"
