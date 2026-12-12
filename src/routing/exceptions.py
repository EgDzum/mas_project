"""Expected routing failures and their stable diagnostic codes."""


class RoutingError(ValueError):
    code = "routing_error"


class InvalidRequest(RoutingError):
    code = "invalid_request"


class CatalogError(RoutingError):
    code = "invalid_catalog"


class UnknownLocation(RoutingError):
    code = "unknown_location"


class UnsupportedOperation(RoutingError):
    code = "unsupported_operation"


class ScheduleUnavailable(RoutingError):
    code = "schedule_unavailable"


class InvalidResponse(RoutingError):
    code = "invalid_response"


class DatasetMismatch(RoutingError):
    code = "dataset_mismatch"


class ServerUnavailable(RoutingError):
    code = "server_unavailable"


class ValhallaError(RoutingError):
    code = "valhalla_error"

    def __init__(self, message: str, *, http_status: int, error_code: int | None) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.error_code = error_code


class RouteNotFound(ValhallaError):
    code = "route_not_found"


class UnknownRoute(RoutingError):
    code = "unknown_route"


class StoreError(RoutingError):
    code = "store_error"
