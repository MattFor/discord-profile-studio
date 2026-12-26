from pathlib import Path

import typer
from rich.markup import escape

from discord_profile_studio.auth.encrypted_store import EncryptedFileStore
from discord_profile_studio.auth.find import search
from discord_profile_studio.auth.oauth import (
    DEFAULT_REDIRECT_URI,
    DEFAULT_SCOPES,
    OAuthFlow,
    extract_code,
    new_state,
)
from discord_profile_studio.auth.redaction import mask
from discord_profile_studio.auth.store import (
    TokenStore,
    availability,
    canonical,
    open_store,
)
from discord_profile_studio.auth.token import Token, TokenKind
from discord_profile_studio.cli.console import (
    ask,
    confirm,
    console,
    line,
    note,
    print_json,
    success,
    table,
    warning,
)
from discord_profile_studio.cli.options import (
    BACKEND,
    JSON_OUTPUT,
    Command,
    checked_backend,
    complete_backend,
)
from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import AuthError, TokenNotFoundError, WidgetError
from discord_profile_studio.core.paths import token_file
from discord_profile_studio.widgets.api import Application, WidgetApi, token_account

app = typer.Typer(
    no_args_is_help=True,
    help="Sign in to Discord with OAuth2 and manage the stored tokens. "
    "Tokens live in the OS keyring or in a file encrypted with a passphrase.",
)

ACCOUNT = typer.Argument(
    ...,
    metavar="ACCOUNT",
    help="Name the token is stored under, any label you choose.",
    show_default=False,
)
CLIENT_SECRET = typer.Option(
    "",
    "--client-secret",
    metavar="SECRET",
    help="Client secret of the app. Asked for when left out, which keeps it out of the "
    "shell history.",
    show_default=False,
)
REDIRECT_URI = typer.Option(
    DEFAULT_REDIRECT_URI,
    "--redirect-uri",
    metavar="URL",
    help="Redirect URL registered for the app in the Developer Portal.",
)


# The encrypted store before its first token: nothing to read, so nothing to unlock or create
class _EmptyStore:
    def __init__(self, name: str) -> None:
        self.name: str = name

    def available(self) -> bool:
        return True

    def get(self, account: str) -> Token:
        msg = f"No token is stored for account {account!r}"
        raise TokenNotFoundError(msg)

    def set(self, account: str, token: Token) -> None:
        del token
        msg = f"cannot store a token for {account!r}, the token store is not open for writing"
        raise AuthError(msg)

    def delete(self, account: str) -> None:
        self.get(account)

    def accounts(self) -> list[str]:
        return []


# Only commands that store a token offer to create the encrypted store
def unlocked_store(backend: str | None, *, create: bool = False) -> TokenStore:
    store = open_store(backend)

    if not isinstance(store, EncryptedFileStore) or not store.locked:
        return store

    if store.initialized:
        store.unlock(ask("Store passphrase", secret=True))
    elif create:
        note(f"Creating a new encrypted token store at {store.path}")
        store.unlock(ask("New store passphrase", secret=True, confirm=True))
    else:
        return _EmptyStore(store.name)

    return store


def _expiry(token: Token) -> str:
    if token.expires_at is None:
        return "never"

    stamp = token.expires_at.isoformat(timespec="seconds")

    return f"{stamp} (expired)" if token.expired else stamp


def _tokens(store: TokenStore) -> list[tuple[str, Token]]:
    found: list[tuple[str, Token]] = []

    for account in store.accounts():
        try:
            found.append((account, store.get(account)))
        except TokenNotFoundError:
            continue  # Listed by a stale keyring index, the token itself is gone

    return found


@app.command(
    cls=Command,
    help="Sign in through the browser and store the token. "
    "Discord redirects to the redirect URL; paste that URL or its code back.",
)
def login(
    account: str = ACCOUNT,
    client_id: str = typer.Option(
        ...,
        "--client-id",
        "-c",
        metavar="ID",
        help="Application ID of your OAuth2 app, the number from the Developer Portal.",
        show_default=False,
    ),
    client_secret: str = CLIENT_SECRET,
    redirect_uri: str = REDIRECT_URI,
    scope: list[str] = typer.Option(
        [],
        "--scope",
        metavar="SCOPE",
        help=f"OAuth2 scope to ask for; repeat for more. Default: {' '.join(DEFAULT_SCOPES)}.",
        show_default=False,
    ),
    backend: str | None = BACKEND,
    browser: bool = typer.Option(
        True,
        "--browser/--no-browser",
        help="Open the approval page in the default browser.",
    ),
) -> None:
    secret = client_secret or ask("Client secret", secret=True)
    scopes = tuple(scope) if scope else DEFAULT_SCOPES
    flow = OAuthFlow(client_id, secret, redirect_uri)
    state = new_state()

    url = flow.authorize_url(scopes, state=state)
    store = unlocked_store(backend, create=True)

    note("Approve the request in a browser:")
    note(url)

    if browser:
        typer.launch(url)

    note(f"Discord then redirects to {redirect_uri}")

    # Hidden: the URL carries the one-time code
    answer = ask("Paste the redirect URL or the code", secret=True)
    token = flow.exchange(extract_code(answer, state))

    store.set(account, token)
    success(f"Stored a token for {account!r} in the {store.name} backend")


@app.command(
    cls=Command,
    help="Find the bot tokens of your apps in a folder and store them.\n\n"
    "It reads .env, settings and source files, but no hidden folders. Discord confirms each token "
    "first. The tokens themselves are never shown.",
)
def find(
    path: Path = typer.Argument(
        ...,
        metavar="PATH",
        help="Folder of your bot, or one file.",
        exists=True,
        show_default=False,
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Store every token without a question."),
    backend: str | None = BACKEND,
) -> None:
    found = search(path)
    chosen: list[tuple[Application, Token]] = []

    for one in found:
        if not one.bot:
            owner = f" of application {one.application_id}" if one.application_id else ""
            note(f"{one.source} has the client secret{owner}, which dps auth login asks for")
            continue

        token = Token(kind=TokenKind.BOT, access_token=one.value)

        try:
            application = WidgetApi(token).application()
        except WidgetError as e:
            warning(f"{one.source}: {e}")
            continue

        name = f"{application.name} ({application.id})"

        if yes or confirm(f"Store the bot token of {name} from {one.source}?"):
            chosen.append((application, token))

    if chosen:
        store = unlocked_store(backend, create=True)

        for application, token in chosen:
            store.set(token_account(application.id), token)
            success(
                f"Stored the bot token for {application.name} ({application.id}) in {store.name}"
            )

    if not found:
        line(f"No bot token or client secret in {path}")


@app.command(
    cls=Command,
    help="Remove the stored token of an account.\n\nWith --revoke, cancel it on Discord too.",
)
def logout(
    account: str = ACCOUNT,
    backend: str | None = BACKEND,
    revoke: bool = typer.Option(
        False,
        "--revoke",
        help="Also have Discord revoke the token, so it stops working everywhere.",
    ),
    client_id: str = typer.Option(
        "",
        "--client-id",
        "-c",
        metavar="ID",
        help="Application ID of the app, for --revoke. Asked for when left out.",
        show_default=False,
    ),
    client_secret: str = CLIENT_SECRET,
    redirect_uri: str = REDIRECT_URI,
) -> None:
    store = unlocked_store(backend)
    token = store.get(account)

    if revoke:
        identifier = client_id or ask("Client ID")
        secret = client_secret or ask("Client secret", secret=True)

        OAuthFlow(identifier, secret, redirect_uri).revoke(token)

    store.delete(account)
    success(f"Removed the token for {account!r} from the {store.name} backend")


@app.command(
    cls=Command,
    help="Show which token stores work here.\n\n"
    "It also lists the accounts in the one in use. Tokens show masked.",
)
def status(backend: str | None = BACKEND, as_json: bool = JSON_OUTPUT) -> None:
    backends = availability()
    store = unlocked_store(backend)
    tokens = _tokens(store)

    if as_json:
        accounts = [
            {
                "account": account,
                "kind": token.kind.value,
                "scopes": list(token.scopes or []),
                "expires_at": token.expires_at.isoformat() if token.expires_at else None,
                "expired": token.expired,
                "access_token": mask(token.access_token),
            }
            for account, token in tokens
        ]
        print_json({"backends": backends, "backend": store.name, "accounts": accounts})
        return

    health = table("Token backends", ["Backend", "Available"])

    for name, ready in backends.items():
        health.add_row(name, "yes" if ready else "no")

    console.print(health)

    if not tokens:
        line(f"No accounts are stored in the {store.name} backend")
        return

    listing = table(
        f"Accounts in {store.name}",
        ["Account", "Kind", "Scopes", "Expires", "Access token"],
    )

    for account, token in tokens:
        listing.add_row(
            escape(account),
            token.kind.value,
            " ".join(token.scopes or []),
            _expiry(token),
            mask(token.access_token),
        )

    console.print(listing)


@app.command("list", cls=Command, help="List the stored account names, one per line.")
def list_accounts(backend: str | None = BACKEND, as_json: bool = JSON_OUTPUT) -> None:
    accounts = unlocked_store(backend).accounts()

    if as_json:
        print_json(accounts)
        return

    for account in accounts:
        line(account)


@app.command(
    cls=Command,
    help="Show the token stores.\n\nWith a name, choose the one every command uses from now on.",
)
def store(
    backend: str | None = typer.Argument(
        None,
        metavar="[BACKEND]",
        help="keyring (the OS keyring), encrypted-file (a file locked with a passphrase) "
        "or auto (the keyring where it works).",
        callback=checked_backend,
        autocompletion=complete_backend,
        show_default=False,
    ),
) -> None:
    settings = config.load()

    if backend is None:
        listing = table("Token backends", ["Backend", "Available", "Selected"])
        ready = availability()

        # auto is a choice between the others, so it has no row until it is the choice
        for name in dict.fromkeys([*ready, canonical(settings.token_backend)]):
            works = "yes" if ready.get(name, any(ready.values())) else "no"
            listing.add_row(name, works, "yes" if name == canonical(settings.token_backend) else "")

        console.print(listing)
        line(f"The encrypted store lives at {token_file()}")
        return

    open_store(backend)

    settings.token_backend = backend
    config.save(settings)

    success(f"The token backend is now {backend}")
