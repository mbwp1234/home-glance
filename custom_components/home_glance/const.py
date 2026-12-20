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
CONF_SUBTRACT = "subtract"
CONF_PAGE = "page"
CONF_SHAPE = "shape"
MAX_PAGES = 3
PAGE_OFF = 0  # configured, on no widget

SHAPE_TILE = "tile"
SHAPE_CHIP = "chip"
SHAPES = (SHAPE_TILE, SHAPE_CHIP)

KIND_ENTITY = "entity"
KIND_COUNT = "count"

FEED_URL = "/api/home_glance/feed.json"
DATA_VIEW_REGISTERED = f"{DOMAIN}_view_registered"
DATA_WS_REGISTERED = f"{DOMAIN}_ws_registered"
DATA_STATIC_REGISTERED = f"{DOMAIN}_static_registered"

PANEL_URL_PATH = "home-glance"
PANEL_ELEMENT = "home-glance-panel"
STATIC_URL = "/home_glance_static"

KEY_PATTERN = r"^[a-z0-9_]{1,32}$"
