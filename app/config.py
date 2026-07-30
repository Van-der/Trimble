"""Single source of truth for tunable constants."""
from datetime import timedelta

# Reservation hold window. The customer-facing message must quote this same
# number -- keep it as one constant so the docs can never drift from the timer.
RESERVATION_TTL_MINUTES = 20
RESERVATION_TTL = timedelta(minutes=RESERVATION_TTL_MINUTES)

STATE_FILE = "sale_state.json"
