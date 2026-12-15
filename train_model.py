
import pandas as pd
import numpy as np
import joblib

from sklearn.model_selection import GroupShuffleSplit
from sklearn.tree import DecisionTreeClassifier
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix
)
from sklearn.preprocessing import OneHotEncoder
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline

# 1. Doc du lieu
df = pd.read_csv("parking_data.csv")

# 2. Loai duy nhat mau PARKED bat thuong P1 = 47.8 cm
df = df[~(
    (df["slot"] == "P1") &
    (df["label"] == "PARKED") &
    (df["distance_cm"] == 47.8) &
    (df["sample_no"] == 1)
)].copy()

# 3. Sap xep theo phien va thoi gian
df = df.sort_values(["session_id", "sample_no"])

# 4. Tao dac trung bien dong khoang cach
df["delta"] = df.groupby("session_id")["distance_cm"].diff()
df["delta"] = df["delta"].fillna(0)

df["variation"] = (
    df.groupby("session_id")["distance_cm"]
    .transform(lambda x: x.rolling(3, min_periods=1).std())
    .fillna(0)
)

# 5. Chon dau vao va nhan
X = df[["slot", "distance_cm", "delta", "variation"]]
y = df["label"]
groups = df["session_id"]

# 6. Chia du lieu theo session, tranh ro ri du lieu
splitter = GroupShuffleSplit(
    n_splits=100,
    test_size=0.25,
    random_state=42
)

chosen = None

for train_idx, test_idx in splitter.split(X, y, groups):
    if (set(y.iloc[train_idx]) == set(y.unique())
            and set(y.iloc[test_idx]) == set(y.unique())):
        chosen = (train_idx, test_idx)
        break

if chosen is None:
    raise ValueError("Khong chia duoc du 4 nhan. Can kiem tra session.")

train_idx, test_idx = chosen

X_train = X.iloc[train_idx]
X_test = X.iloc[test_idx]
y_train = y.iloc[train_idx]
y_test = y.iloc[test_idx]

# 7. Xu ly cot slot
preprocess = ColumnTransformer([
    ("slot", OneHotEncoder(handle_unknown="ignore"), ["slot"]),
    ("number", "passthrough",
     ["distance_cm", "delta", "variation"])
])

# 8. Tao va huan luyen Decision Tree
model = Pipeline([
    ("preprocess", preprocess),
    ("tree", DecisionTreeClassifier(
        max_depth=6,
        min_samples_leaf=5,
        class_weight="balanced",
        random_state=42
    ))
])

model.fit(X_train, y_train)

# 9. Du doan
pred = model.predict(X_test)

print("\n===== KET QUA DECISION TREE =====")
print("So mau huan luyen:", len(X_train))
print("So mau kiem tra:", len(X_test))

print("\nAccuracy:", round(accuracy_score(y_test, pred) * 100, 2), "%")

print("\nClassification Report:")
print(classification_report(y_test, pred, zero_division=0))

labels = ["EMPTY", "ENTERING", "PARKED", "PASSING"]

print("\nConfusion Matrix:")
print(confusion_matrix(y_test, pred, labels=labels))

# 10. Luu mo hinh
joblib.dump(model, "smartparking_tree.pkl")

print("\nDa luu mo hinh smartparking_tree.pkl")
print("===== HOAN TAT =====")
