
import joblib
from sklearn.tree import export_text

# Đọc mô hình đã huấn luyện
pipeline = joblib.load("smartparking_tree.pkl")

print("\n===== CAC THANH PHAN MO HINH =====")
print(pipeline.named_steps)

# Tìm Decision Tree bên trong Pipeline
tree_model = None
preprocessor = None

for name, step in pipeline.named_steps.items():
    if hasattr(step, "tree_"):
        tree_model = step
    if hasattr(step, "get_feature_names_out"):
        preprocessor = step

if tree_model is None:
    raise Exception("Khong tim thay Decision Tree")

# Lấy tên các đặc trưng sau tiền xử lý
feature_names = preprocessor.get_feature_names_out()

# Xuất các quy tắc cây
rules = export_text(
    tree_model,
    feature_names=list(feature_names)
)

print("\n===== QUY TAC DECISION TREE =====")
print(rules)

with open("decision_tree_rules.txt", "w", encoding="utf-8") as f:
    f.write(rules)

print("\nDa luu decision_tree_rules.txt")
