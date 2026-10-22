import bcrypt
import getpass
from pathlib import Path

from dotenv import set_key


password = getpass.getpass(prompt='Enter a new healthcare app password: ')
confirmation = getpass.getpass(prompt='Confirm the password: ')
if not password or password != confirmation:
    raise SystemExit('Passwords were empty or did not match; no hash was saved')

hashed = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
secrets_file = Path(__file__).resolve().parent / '.streamlit' / 'secrets.toml'
if not secrets_file.is_file():
    raise SystemExit('Create .streamlit/secrets.toml before setting the login hash')
set_key(secrets_file, 'HASHED_PASSWORD', hashed)
print('Healthcare login hash saved to ignored Streamlit secrets')
