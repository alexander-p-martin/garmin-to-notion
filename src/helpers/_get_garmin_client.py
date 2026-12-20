import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from garminconnect import Garmin, GarminConnectAuthenticationError


@dataclass(frozen=True)
class GarminConfiguration:
    activity_fetch_limit: int


def get_garmin_client() -> tuple[Garmin, GarminConfiguration]:
    load_dotenv()

    # Surface token-refresh failures, which garminconnect otherwise only logs
    # at DEBUG level before carrying on with an expired access token.
    logging.basicConfig(format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("garminconnect.client.session").setLevel(logging.DEBUG)

    print("Initializing Garmin client...")

    garmin_client = _get_garmin_client()
    garmin_configuration = _get_garmin_configuration()

    print("Garmin client authenticated successfully.")

    return garmin_client, garmin_configuration


def _get_garmin_client() -> Garmin:
    # Garmin can issue a new OAuth refresh token whenever the access token is
    # refreshed (garminconnect keeps the new one), so the token in the secret
    # goes stale unless it's written back. To keep it alive:
    #
    #   1. If GARMIN_TOKEN_FILE is set, the token lives in that file. It's seeded
    #      from GARMIN_AUTH_TOKEN on first use; after that, each script in the
    #      run picks up the token the previous one refreshed.
    #   2. Without GARMIN_TOKEN_FILE (e.g. locally), GARMIN_AUTH_TOKEN is used
    #      inline and refreshed in memory only, as before.
    #   3. The workflow saves the file back to the GARMIN_AUTH_TOKEN secret at
    #      the end of the run, so next week starts from a valid token.
    token_file = os.getenv("GARMIN_TOKEN_FILE")
    garmin_auth_token = os.getenv("GARMIN_AUTH_TOKEN")

    if token_file:
        if not _has_token(token_file):
            if not garmin_auth_token:
                raise ValueError(_MISSING_TOKEN_MESSAGE)
            _write_token_file(token_file, garmin_auth_token)
        # Passing a path (rather than inline JSON) makes garminconnect write
        # every refreshed token back to this file itself.
        tokenstore = token_file
    elif garmin_auth_token:
        tokenstore = garmin_auth_token
    else:
        raise ValueError(_MISSING_TOKEN_MESSAGE)

    garmin_client = Garmin()
    try:
        garmin_client.login(tokenstore=tokenstore)
    except GarminConnectAuthenticationError as e:
        raise GarminConnectAuthenticationError(
            f"{e}. The Garmin token is no longer valid (check the DEBUG log above "
            "for 'DI token refresh failed'). Generate a new one per "
            "README_AUTH_SETUP.md and update the GARMIN_AUTH_TOKEN secret."
        ) from e

    if token_file:
        # Belt and braces: make sure the file holds the token we ended up with.
        _write_token_file(token_file, garmin_client.client.dumps())

    return garmin_client


_MISSING_TOKEN_MESSAGE = (
    "GARMIN_AUTH_TOKEN is required. "
    "See README_AUTH_SETUP.md for instructions on generating a token."
)


def _has_token(token_file: str) -> bool:
    path = Path(token_file)
    return path.is_file() and bool(path.read_text().strip())


def _write_token_file(token_file: str, token: str) -> None:
    path = Path(token_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)
    path.write_text(token)


def _get_garmin_configuration():
    return GarminConfiguration(
        activity_fetch_limit=int(os.getenv("GARMIN_ACTIVITIES_FETCH_LIMIT", "10")),
    )
