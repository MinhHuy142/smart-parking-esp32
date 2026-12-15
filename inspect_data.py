
import pandas as pd

df = pd.read_csv("parking_data.csv")

print("===== KIEM TRA SESSION =====")

# Thong ke tung phien theo cam bien va nhan
sessions = df.groupby(
    ["slot", "label", "session_id"]
)["distance_cm"].agg(
    ["count", "min", "mean", "max"]
).round(2)

print("\n===== CAC PHIEN P1 EMPTY =====")
print(sessions.loc["P1", "EMPTY"])

print("\n===== CAC PHIEN P1 PARKED =====")
print(sessions.loc["P1", "PARKED"])

print("\n===== CAC PHIEN P1 ENTERING =====")
print(sessions.loc["P1", "ENTERING"])

print("\n===== HOAN TAT =====")
