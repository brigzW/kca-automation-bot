import re
from pathlib import Path

def refactor_file(filepath, add_import=False):
    path = Path(filepath)
    if not path.exists():
        return
    content = path.read_text(encoding='utf-8')
    
    # Add import at the top if needed
    if add_import:
        if 'from moodle_utils import' not in content:
            import_statement = "\nfrom moodle_utils import MOODLE_BASE, _sanitize_dir_name, _resolve_url, discover_courses\n"
            content = content.replace("from urllib.parse import urlparse, parse_qs\n", "from urllib.parse import urlparse, parse_qs" + import_statement)
            if filepath.endswith('notes_scraper.py'):
                content = content.replace("import asyncio\n", "import asyncio\n" + import_statement)
            if filepath.endswith('librarian.py'):
                content = content.replace("import pdfplumber\n", "import pdfplumber\nfrom moodle_utils import _sanitize_dir_name\n")

    # Remove MOODLE_BASE definitions
    content = re.sub(r'^MOODLE_BASE\s*=\s*".*?"\n', '', content, flags=re.MULTILINE)

    # Remove _sanitize_dir_name
    sanitize_pattern = r'^def _sanitize_dir_name\(name.*?return clean\n'
    content = re.sub(sanitize_pattern, '', content, flags=re.MULTILINE | re.DOTALL)

    # Remove _resolve_url
    resolve_pattern = r'^def _resolve_url\(base.*?return base \+ "/" \+ href\n'
    content = re.sub(resolve_pattern, '', content, flags=re.MULTILINE | re.DOTALL)

    # Remove discover_courses
    discover_pattern = r'^async def discover_courses\(page.*?(?:return courses\n)'
    content = re.sub(discover_pattern, '', content, flags=re.MULTILINE | re.DOTALL)

    path.write_text(content, encoding='utf-8')
    print(f"Refactored {filepath}")

refactor_file('checker.py', add_import=True)
refactor_file('notes_scraper.py', add_import=True)
refactor_file('librarian.py', add_import=True)
