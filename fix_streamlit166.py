"""Fix all Streamlit 1.66 breaking changes in app.py."""
import re

src = open('app.py', encoding='utf-8').read()

# Remove ALL use_container_width (not needed in 1.66 - it's the default)
src = re.sub(r',\s*use_container_width\s*=\s*(True|False)', '', src)
src = re.sub(r'use_container_width\s*=\s*(True|False)\s*,\s*', '', src)
src = re.sub(r'use_container_width\s*=\s*(True|False)', '', src)

# Remove width="stretch" and width="content" (invalid string for these components)
src = re.sub(r',\s*width\s*=\s*"(stretch|content)"', '', src)
src = re.sub(r'width\s*=\s*"(stretch|content)"\s*,\s*', '', src)
src = re.sub(r'width\s*=\s*"(stretch|content)"', '', src)

# Remove hide_index (removed in 1.66)
src = re.sub(r',\s*hide_index\s*=\s*(True|False)', '', src)
src = re.sub(r'hide_index\s*=\s*(True|False)\s*,\s*', '', src)
src = re.sub(r'hide_index\s*=\s*(True|False)', '', src)

open('app.py', 'w', encoding='utf-8').write(src)

# Verify syntax
import ast
try:
    ast.parse(src)
    print("app.py fixed and syntax OK")
except SyntaxError as e:
    print(f"Syntax ERROR line {e.lineno}: {e.msg}")
