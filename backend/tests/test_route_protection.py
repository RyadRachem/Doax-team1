from fastapi.routing import APIRoute

from app.dependencies.auth import AUTH_CALLABLES

# Routes that are open by design (section 4). /api/internal/* will use the service-key check.
OPEN_ROUTES = {
    ("GET", "/health"),
    ("POST", "/auth/login"),
    ("POST", "/auth/refresh"),
}
OPEN_PREFIXES = ("/public/",)
SERVICE_KEY_PREFIXES = ("/api/internal/",)


def _calls(dependant):
    for dep in dependant.dependencies:
        yield dep.call
        yield from _calls(dep)


def test_every_route_is_authenticated_or_explicitly_open(app):
    unprotected = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue  # docs/openapi are plain routes, only present outside prod
        for method in route.methods:
            if (method, route.path) in OPEN_ROUTES or route.path.startswith(OPEN_PREFIXES):
                continue
            if route.path.startswith(SERVICE_KEY_PREFIXES):
                continue
            if not AUTH_CALLABLES.intersection(_calls(route.dependant)):
                unprotected.append(f"{method} {route.path}")
    assert not unprotected, f"routes without authentication: {unprotected}"


def test_the_check_actually_detects_an_unprotected_route(app):
    app.add_api_route("/__leak", lambda: {})
    found = [
        r.path
        for r in app.routes
        if isinstance(r, APIRoute)
        and r.path == "/__leak"
        and not AUTH_CALLABLES.intersection(_calls(r.dependant))
    ]
    assert found == ["/__leak"]
