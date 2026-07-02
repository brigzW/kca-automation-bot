import os
import sys
from librarian import compile_markdown_context

course = "CSN_3206-FIREWALLS_AND_NETWORK_SECURITY-FT-MICHAEL_KANGETHE_MAIGWA-ZOOM-Stream_A"
result = compile_markdown_context(course)
print(f"Compilation result: {result}")
