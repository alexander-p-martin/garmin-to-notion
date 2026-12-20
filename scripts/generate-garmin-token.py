# /// script
# requires-python = ">=3.12"
# dependencies = ["garminconnect>=0.3.22"]
# ///
import getpass
import pathlib

from garminconnect import Garmin

token_path = pathlib.Path.home().joinpath(".garminconnect", "garmin_tokens.json")

# Always do a fresh email/password login. If a token is cached here, login()
# would load it instead of using the credentials, and a stale cached token just
# fails with a 401 ("Failed to retrieve social profile").
token_path.unlink(missing_ok=True)

client = Garmin(
    input("Garmin email: "),
    getpass.getpass("Garmin password: "),
    prompt_mfa=lambda: input("MFA code: "),
)
client.login("~/.garminconnect")

token = token_path.read_text()

print()
print("=" * 60)
print("SUCCESS! Copy everything between the lines below")
print("(the whole block, starting and ending with curly braces)")
print("=" * 60)
print(token)
print("=" * 60)
