"""Offline defensive review cards and release inventory checks."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
import os
import stat
from zipfile import BadZipFile, ZipFile

from .verification import hash_input


@dataclass(frozen=True)
class Control:
    id: str
    domain: str
    question: str
    evidence: str
    action: str
    triggers: tuple[str, ...]


CONTROLS = (
    Control("web.authorization", "web", "Are role and resource ownership checked on every protected route?",
            "Route inventory and allow/deny tests using distinct users and roles.",
            "Apply server-side checks to every affected route.", ("auth", "routes", "admin", "api")),
    Control("web.sessions", "web", "Are revoked or expired sessions rejected by every entry point?",
            "Revocation and expiry tests covering API, reconnect and administrative routes.",
            "Unify session checks and verify propagation.", ("session", "token", "auth")),
    Control("web.dependencies", "web", "Do deployed dependencies match the reviewed inventory?",
            "Lockfile, package inventory and dated results from a dependency scanner.",
            "Resolve affected dependencies and record the deployed versions.", ("lock", "package", "deploy")),
    Control("ops.restore", "web", "Can a backup be restored with accounts and game state consistent?",
            "Isolated restoration result, data checks and measured recovery time.",
            "Exercise recovery and correct the runbook or backup coverage.", ("backup", "restore", "migration", "deploy")),
    Control("game.authority", "game", "Does the server decide every material game-state change?",
            "Enumerate write paths for movement, combat, inventory and economy, including reconnect, transfer, admin and legacy routes. Link each to the owning server rule and tests.",
            "Move decisions to validated server paths and close uncovered writers.", ("gameplay", "player", "combat", "movement", "inventory", "economy", "session")),
    Control("game.once", "game", "Is a purchase or reward applied only once across retries and restart?",
            "An isolated test observes one durable mutation after lost response, retry and reconnect.",
            "Bind operation identity and state mutation in one durable transaction.", ("inventory", "reward", "economy", "postgres", "session")),
    Control("game.visibility", "game", "Does the server filter hidden state before replication?",
            "Instrumented legitimate clients observe only state each is entitled to receive.",
            "Filter replication by recipient before serializing state.", ("replication", "visibility", "interest", "snapshot")),
    Control("anticheat.movement", "anticheat", "Can the detector distinguish irregular movement from legitimate corrections?",
            "Labeled sessions include latency, packet loss, authorized teleports and effects. Record false positives per scenario.",
            "Run in observation mode and tune against legitimate behavior.", ("movement", "anticheat", "teleport", "physics")),
    Control("anticheat.review", "anticheat", "Can a reviewer justify a durable sanction from server events?",
            "An alert links to attributable events, a rule version and a review decision.",
            "Require evidence and manual review before a durable sanction.", ("anticheat", "moderation", "ban", "telemetry")),
    Control("client.release", "client", "Does the delivered build expose only expected files and endpoints?",
            "Local build inventory, source/config review and a redacted observation of normal connections.",
            "Exclude debug assets, private material and unintended environments.", ("export", "build", "client", "release")),
    Control("transport.identity", "transport", "Does the game client verify the server identity on an encrypted transport?",
            "Recorded protocol and trust checks across each network segment, including TLS termination.",
            "Enforce verified transport and restrict any plaintext backend segment.", ("tls", "socket", "network", "transport", "proxy")),
    Control("transport.reconnect", "transport", "Does the same compatible build reconnect securely after restart?",
            "A normal reconnect after controlled restart establishes a new secure connection and preserves intended session and game state.",
            "Correct reconnect and session handling independently of the release process.", ("tls", "restart", "socket", "session", "transport")),
    Control("updates.trust", "updates", "Does the launcher authenticate metadata and content before installing?",
            "Tests accept a trusted release, reject a modified or stale one, and recover from interruption.",
            "Verify metadata and artifact before staging and activate with recovery.", ("update", "launcher", "manifest", "patcher", "release")),
    Control("updates.compatibility", "updates", "Is the minimum compatible client enforced at the game boundary?",
            "The server accepts the compatible build and directs an outdated one to the trusted update flow.",
            "Version the protocol and enforce the release policy server-side.", ("update", "version", "protocol", "handshake", "launcher", "patcher")),
)

DOMAINS = frozenset(control.domain for control in CONTROLS)
MAX_FILES = 20_000
MAX_ZIP_BYTES = 2 * 1024**3
MAX_ZIP_DIRECTORY_BYTES = 16 * 1024**2


def review(*, domains=None, changed_paths=None):
    """Return all requested controls, prioritizing path matches without dropping any."""
    if domains is None:
        domains = sorted(DOMAINS)
    if (not isinstance(domains, list) or not domains or len(domains) > len(DOMAINS)
            or any(not isinstance(domain, str) or domain not in DOMAINS for domain in domains)):
        raise ValueError("unknown defense review domain")
    if changed_paths is None:
        changed_paths = []
    if (not isinstance(changed_paths, list) or len(changed_paths) > 2000
            or any(not isinstance(path, str) or len(path) > 512 for path in changed_paths)):
        raise ValueError("invalid changed paths")

    cards = []
    for control in CONTROLS:
        if control.domain not in domains:
            continue
        paths = sorted({path for path in changed_paths
                        if any(trigger in path.casefold() for trigger in control.triggers)})
        card = asdict(control)
        del card["triggers"]
        card.update(status="unverified", matching_path_count=len(paths), matching_paths=paths[:8])
        cards.append(card)
    cards.sort(key=lambda card: (-bool(card["matching_path_count"]), card["id"]))
    return {
        "schema": "parcimonia.defense-review/1",
        "catalog_hash": hash_input([asdict(control) for control in CONTROLS]),
        "cards": cards,
    }


def _file_kind(name):
    basename = PurePosixPath(name.replace("\\", "/")).name.casefold()
    if (basename == ".env" or basename.startswith(".env.")
            or basename in {"id_rsa", "id_ed25519", "credentials.json"}
            or basename.endswith((".key", ".pfx", ".p12", ".pem"))):
        return "sensitive_filename"
    if basename.endswith((".pdb", ".map", ".dsym")) or basename in {"debug.log", "launchsettings.json"}:
        return "debug_or_symbol_filename"
    return None


def _is_reparse(info):
    return bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _directory_names(root):
    pending = [root]
    seen = 0
    while pending:
        directory = pending.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                seen += 1
                if seen > MAX_FILES:
                    raise ValueError("directory listing exceeds budget")
                info = entry.stat(follow_symlinks=False)
                if _is_reparse(info) or stat.S_ISLNK(info.st_mode):
                    yield Path(entry.path).relative_to(root).as_posix(), "link_skipped"
                elif stat.S_ISDIR(info.st_mode):
                    pending.append(Path(entry.path))
                elif stat.S_ISREG(info.st_mode):
                    yield Path(entry.path).relative_to(root).as_posix(), None


def _zip_names(path):
    # Bound central directory memory before opening attacker-controlled ZIPs.
    # ZIP64 and multi-disk archives are outside this inventory format.
    from struct import unpack

    size = path.stat().st_size
    if size > MAX_ZIP_BYTES or size < 22:
        raise ValueError("archive exceeds size limits")
    with path.open("rb") as stream:
        stream.seek(-min(size, 65557), os.SEEK_END)
        tail = stream.read(65557)
        marker = tail.rfind(b"PK\x05\x06")
        if marker < 0 or len(tail) - marker < 22:
            raise ValueError("invalid archive directory")
        disk, start_disk, disk_count, count, directory_bytes, offset, comment = unpack(
            "<4H2IH", tail[marker + 4:marker + 22])
        end_directory = size - len(tail) + marker
        if (disk or start_disk or disk_count != count or count > MAX_FILES
                or directory_bytes > MAX_ZIP_DIRECTORY_BYTES or end_directory != offset + directory_bytes
                or len(tail) - marker != 22 + comment):
            raise ValueError("unsupported or oversized archive directory")
        stream.seek(0)
        with ZipFile(stream) as archive:
            entries = archive.infolist()
            if len(entries) != count:
                raise ValueError("unexpected archive directory length")
            for item in entries:
                name = item.orig_filename.replace("\\", "/")
                parts = PurePosixPath(name).parts
                if (not parts or name.startswith("/") or ":" in name or ".." in parts
                        or any(ord(char) < 32 for char in name)):
                    yield None, "unsafe_archive_name"
                elif stat.S_ISLNK(item.external_attr >> 16):
                    yield name, "link_skipped"
                elif not item.is_dir():
                    yield name, None


def inventory(path):
    """Inspect file names only. Never extract, read payloads or run client code."""
    path = Path(path)
    info = path.lstat()
    if path.is_symlink() or _is_reparse(info):
        raise ValueError("explicit release path must not be a link")
    if stat.S_ISDIR(info.st_mode):
        names = _directory_names(path)
    elif stat.S_ISREG(info.st_mode) and path.suffix.lower() == ".zip":
        names = _zip_names(path)
    else:
        raise ValueError("expected a directory or ZIP release")
    findings = []
    scanned = 0
    try:
        for name, issue in names:
            scanned += 1
            if issue or (name and _file_kind(name)):
                findings.append({"path": name, "signal": issue or _file_kind(name)})
    except BadZipFile as error:
        raise ValueError("invalid ZIP release") from error
    findings.sort(key=lambda finding: (finding["path"] or "", finding["signal"]))
    return {"schema": "parcimonia.release-inventory/1", "entries_checked": scanned,
            "signal_count": len(findings), "signals": findings[:100],
            "scope": "filename_inventory_only"}
