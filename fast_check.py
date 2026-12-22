"""Does dropping the volume filter (biggest cause of WAIT) change results? Rules: 3-of-4 votes."""
import numpy as np
from tune import download, features, simulate, stats, fmt
df = download("ETHUSDC", 180); f = features(df); n = len(df); sp = int(n * 2 / 3)
f_nov = dict(f, vol_ok=np.ones(n, dtype=bool))
for tag, ff in (("with volume filter   ", f), ("WITHOUT volume filter", f_nov)):
    for sl, tp in ((1.5, 2.5), (1.0, 1.0)):
        print(f"{tag} SL {sl} TP {tp} | all: {fmt(stats(simulate(ff, 0, n, 2, 0, sl, tp)))}")
        print(f"{'':21}              | test: {fmt(stats(simulate(ff, sp, n, 2, 0, sl, tp)))}")
