
import pandas as pd

df = pd.read_csv("parking_data.csv")

print("===== P1 PARKED: CAC MAU TREN 10 CM =====")

bad = df[
    (df["slot"] == "P1") &
    (df["label"] == "PARKED") &
    (df["distance_cm"] > 10)
]

print(bad[
    ["session_id", "sample_no", "time_ms",
     "distance_cm", "pulse_us"]
].to_string(index=False))

print("\nTong so mau bat thuong:", len(bad))

print("\n===== P1 EMPTY: CAC PHIEN KHAC 82 CM =====")

empty = df[
    (df["slot"] == "P1") &
    (df["label"] == "EMPTY")
]

print(
    empty.groupby("session_id")["distance_cm"]
    .agg(["count", "min", "mean", "max"])
    .round(2)
)

print("\n===== HOAN TAT =====")
