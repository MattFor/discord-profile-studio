class StudioError(Exception):
    pass


class ConfigError(StudioError):
    pass


class StorageError(StudioError):
    pass


class FavouriteNotFoundError(StorageError):
    pass


class RpcError(StudioError):
    pass


class DiscordUnavailableError(RpcError):
    pass


# The connection is open, but Discord lets it wait
class DiscordBusyError(DiscordUnavailableError):
    pass


class PlayerError(StudioError):
    pass


class ValidationError(StudioError):
    pass


class WidgetError(StudioError):
    pass


class AuthError(StudioError):
    pass


class TokenNotFoundError(AuthError):
    pass


class TokenExpiredError(AuthError):
    pass


class StoreLockedError(AuthError):
    pass


class TrayUnavailableError(StudioError):
    pass


class AutostartError(StudioError):
    pass


class AlreadyRunningError(StudioError):
    pass
