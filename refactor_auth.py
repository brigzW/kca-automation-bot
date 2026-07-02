import re
from pathlib import Path

path = Path('checker.py')
content = path.read_text(encoding='utf-8')

import_statement = "\nfrom auth_manager import ensure_logged_in, save_debug_snapshot\n"
if "from auth_manager import" not in content:
    content = content.replace("from moodle_utils import", import_statement + "from moodle_utils import")

# Remove save_debug_snapshot
save_snapshot_pattern = r'^async def save_debug_snapshot\(page: Page, label: str\):.*?^\s*log\.warning\(f"\[DEBUG\] Could not save snapshot.*?$'
content = re.sub(save_snapshot_pattern, '', content, flags=re.MULTILINE | re.DOTALL)

# Remove auth logic starting from is_guest_session up to ensure_logged_in
auth_pattern = r'^def is_guest_session\(page_text: str\) -> bool:.*?^async def ensure_logged_in\(page: Page\) -> bool:.*?return True\n'
content = re.sub(auth_pattern, '', content, flags=re.MULTILINE | re.DOTALL)

path.write_text(content, encoding='utf-8')
print("Refactored checker.py for auth logic")
