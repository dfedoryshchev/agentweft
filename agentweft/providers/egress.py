"""where a credential may go. the one place a credential is cleared for a
destination: every adapter asks `allowed` once a call, before it hands the
credential to its process or writes it into a request.

a login goes to the adapter's own first-party hosts and nowhere else, with no
field or kind that widens that; a key goes to the host and port of the
connector that declares it; a cloud chain goes to its cloud's endpoint for
the declared region; `none` carries nothing, so it may go anywhere.
"""
from collections import namedtuple
from urllib.parse import urlsplit

from .base import adapters

# `host` is the host the connector declares, with its port as `host_of`
# reads it, `cloud` "<cloud>:<region>" for a cloud chain, else None
Credential = namedtuple("Credential", "kind adapter host cloud")

CLOUD_HOSTS = {"aws": "bedrock-runtime.{region}.amazonaws.com"}
DEFAULT_PORTS = {"http": 80, "https": 443}


def host_of(url):
    """-> where `url` goes: its lower-case host, with ":<port>" after it when
    the url names a port that is not its scheme's own ("[<ipv6>]:<port>" for
    an IPv6 host); "" when it names no host, names a port that is no port, or
    holds a backslash, a space or a control character."""
    # urlsplit takes the host after a backslash's `@`, where the cli's url
    # parser starts the path at the backslash; no host needs a space or a
    # control character, so those go with it
    if not isinstance(url, str) or "\\" in url or any(
            c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return ""
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        return ""
    # the scheme's own port is dropped, so https://h and https://h:443 are
    # one place and a first-party host compares as its bare name
    if not host or port is None or \
            port == DEFAULT_PORTS.get(parts.scheme.lower()):
        return host
    return ("[" + host + "]" if ":" in host else host) + ":" + str(port)


def first_party(adapter):
    cls = adapters.get(adapter)
    return tuple(getattr(cls, "first_party", ()) or ())


def cloud_host(cloud):
    """-> the endpoint host of "<cloud>:<region>", "" for one not known."""
    name, _, region = (cloud or "").partition(":")
    shape = CLOUD_HOSTS.get(name)
    return shape.format(region=region) if shape and region else ""


def allowed(credential, host):
    """-> whether `credential` may be handed to a call that goes to `host`."""
    host = (host or "").lower()
    kind = credential.kind
    if kind == "none":
        return True
    # a step on no connector passes the run's own environment on, as it did
    # before connectors: nothing is handed, so nothing is cleared here
    if kind == "inherit":
        return True
    if not host:
        return False
    if kind == "login":
        return host in first_party(credential.adapter)
    if kind == "key":
        return bool(credential.host) and host == credential.host.lower()
    if kind == "cloud-chain":
        return host == cloud_host(credential.cloud)
    return False


def refusal(credential, host, who):
    """-> why `credential` may not go to `host`, said for `who`."""
    if credential.kind == "login":
        own = first_party(credential.adapter)
        return ("auth: a login goes only to " + credential.adapter + "'s own"
                " hosts (" + ", ".join(own) + "), never to " + (host or
                                                                "no host")
                + ": declare `auth: {kind: key, scheme: bearer, file: <full"
                " path>}`")
    return (who + " carries its credential to " + str(credential.host
                                                      or credential.cloud)
            + " only, never to " + (host or "no host"))
