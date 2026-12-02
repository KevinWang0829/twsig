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

# buy-back after a 60-day-mean sale (docs/2026-12-02-買回時機-design.md)
REBUY_HORIZON = 250                 # sessions from the sale open to the end of an event
REBUY_TRIALS = TIMING_DIR / "rebuy_trials.jsonl"
REBUY_CAP = 6
REBUY_THRESHOLDS = (0.50, 0.55, 0.60, 0.65, 0.70)
REBUY_LABEL_DAYS = 60
REBUY_FIRST_YEAR = 2010
REBUY_C = 1.0
