DOMAIN = "traefik_gate"

CONF_LISTEN_PORT = "listen_port"

DEFAULT_LISTEN_PORT = 8082

# Global, non-configurable duration bounds — every gate uses the same floor,
# increment, and hard ceiling. There is no per-gate min-hours or step-hours.
MIN_HOURS = 1
STEP_HOURS = 1
ABSOLUTE_MAX_HOURS = 720  # 30 days — hard ceiling on the Max Hours number entity

# Defaults offered when creating a new gate via the subentry flow.
DEFAULT_GATE_DEFAULT_HOURS = 1
DEFAULT_GATE_MAX_HOURS = 24

SUBENTRY_TYPE_GATE = "gate"

CONF_GATE_NAME = "name"
CONF_GATE_DEFAULT_HOURS = "default_hours"
CONF_GATE_MAX_HOURS = "max_hours"

STORAGE_KEY = "traefik_gate"
STORAGE_VERSION = 1

# --- Legacy (v1) constants -------------------------------------------------
# Used only by the one-time async_migrate_entry path to read the old flat
# entry.data and to keep the two existing gates' gate_id identical to their
# v1 profile literal, which is what preserves entity_id/unique_id and the
# /auth/protected + /auth/plex URLs Traefik already calls. Not used anywhere
# else post-migration.
PROFILE_PROTECTED = "protected"
PROFILE_PLEX = "plex"

CONF_PROTECTED_MIN_HOURS = "protected_min_hours"
CONF_PROTECTED_MAX_HOURS = "protected_max_hours"
CONF_PROTECTED_STEP_HOURS = "protected_step_hours"
CONF_PROTECTED_DEFAULT_HOURS = "protected_default_hours"
CONF_PLEX_MIN_HOURS = "plex_min_hours"
CONF_PLEX_MAX_HOURS = "plex_max_hours"
CONF_PLEX_STEP_HOURS = "plex_step_hours"
CONF_PLEX_DEFAULT_HOURS = "plex_default_hours"

DEFAULT_PROTECTED_DEFAULT_HOURS = 1
DEFAULT_PROTECTED_MAX_HOURS = 24
DEFAULT_PLEX_DEFAULT_HOURS = 24
DEFAULT_PLEX_MAX_HOURS = 168
