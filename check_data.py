
import pandas as pd

df = pd.read_csv("parking_data.csv")

print("===== SMART PARKING =====")

print("\nTong so mau:", len(df))

print("\nSo mau tung cam bien:")
print(df["slot"].value_counts())

print("\nSo mau tung trang thai:")
print(df["label"].value_counts())

print("\nPhan bo trang thai:")
print(pd.crosstab(df["slot"], df["label"]))

print("\nDu lieu thieu:")
print(df.isnull().sum())

print("\nThong ke khoang cach:")
print(
    df.groupby(["slot", "label"])["distance_cm"]
    .agg(["count", "min", "mean", "max"])
    .round(2)
)

print("\n===== HOAN TAT =====")
