from docx_extractor import extract_docx_content
from canonical_mapper import map_to_canonical   # ✅ THIS WAS MISSING
import json

DOCX_PATH = "b4.docx"

# 1️⃣ Extract raw content
content = extract_docx_content(DOCX_PATH)

# 2️⃣ Debug: see extractor output
print("---- PARAGRAPHS ----")
for i, p in enumerate(content["paragraphs"]):
    print(f"{i}: {p}")

print("\n---- TABLES ----")
print(json.dumps(content["tables"], indent=2))

# 3️⃣ Map to canonical schema
canonical = map_to_canonical(content)

# 4️⃣ Final output
print("\n---- CANONICAL OUTPUT ----")
print(json.dumps(canonical, indent=2))
