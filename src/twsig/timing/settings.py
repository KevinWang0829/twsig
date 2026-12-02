"""Constants of the timing research (kept out of the frozen computation files)."""
from twsig import config
from twsig.pick import settings as pick_settings

TIMING_DIR = config.ROOT / "data" / "timing"
TRIALS = TIMING_DIR / "trials.jsonl"

DESIGN = config.DESIGN
US_DESIGN = pick_settings.US_DESIGN
HOLDOUT = (pick_settings.HOLDOUT_START, pick_settings.HOLDOUT_END)

CAP_PER_DIRECTION = 8
CAP_TOTAL = 40
DD_SLACK = 0.03

# rate cycle: mean of the last RATE_SMOOTH DFF observations, minus the same mean RATE_LOOK observations earlier
RATE_SMOOTH = 20
RATE_LOOK = 126
RATE_STEP = 0.25
