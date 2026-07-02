from pathlib import Path
from cryptography.fernet import Fernet

KEY_PATH = Path("secrets/vault.key")
VAULT_PATH = Path("vault.env")

def main():
    if not KEY_PATH.exists() or not VAULT_PATH.exists():
        print("❌ Error: Could not find vault.env or vault.key!")
        return

    fernet = Fernet(KEY_PATH.read_bytes())

    # 1. Unlock the current vault
    decrypted_text = fernet.decrypt(VAULT_PATH.read_bytes()).decode("utf-8")
    print("🔓 Vault Unlocked.")

    # 2. Update the specific variable
    lines = decrypted_text.splitlines()
    updated_lines = []
    key_found = False

    for line in lines:
        # Check if the line starts with our target variable
        if line.startswith("CHECK_INTERVAL_SECONDS="):
            updated_lines.append("CHECK_INTERVAL_SECONDS=3600")
            key_found = True
            print("🔄 Found CHECK_INTERVAL_SECONDS — updating to 3600.")
        else:
            updated_lines.append(line)

    # If the variable wasn't in the file at all, add it to the bottom
    if not key_found:
        updated_lines.append("CHECK_INTERVAL_SECONDS=3600")
        print("➕ CHECK_INTERVAL_SECONDS not found — adding it to the vault.")

    # Reassemble the text
    updated_text = "\n".join(updated_lines) + "\n"

    # 3. Re-lock the vault
    encrypted_data = fernet.encrypt(updated_text.encode("utf-8"))
    VAULT_PATH.write_bytes(encrypted_data)

    print("✅ Vault securely re-locked!")

if __name__ == "__main__":
    main()