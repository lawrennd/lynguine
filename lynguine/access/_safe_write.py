"""Replace a store only when its new contents are complete."""
from __future__ import annotations

import errno
import os
import secrets
import stat
from collections.abc import Generator
from contextlib import contextmanager, suppress

from ..log import Logger

log = Logger(name=__name__, level="info", filename="lynguine.log")


@contextmanager
def replace_when_complete(
    filename: str | os.PathLike[str], suffix: str = ""
) -> Generator[str]:
    """Yield a temporary path to write, then move it onto ``filename``.

    If the block raises, including ``KeyboardInterrupt``, the temporary file is
    removed and ``filename`` is left as it was. So let errors leave the block: one
    caught inside it would put a partial file in place.

    The temporary file is in the same directory, because a move is only atomic within
    one file system. Its name starts with a dot, so ``*`` patterns do not match it.
    ``suffix`` is for writers that check the extension.

    Symbolic links are followed, and an existing file keeps its permissions. Devices
    and pipes are written directly. So is a file in a directory where nothing can be
    created, with a warning, because it has no protection.

    This does not stop two processes from overwriting each other's work.

    :param filename: The file to create or replace.
    :param suffix: An ending for the temporary name, such as ``.xlsx``.
    :return: The path to write to.
    """
    target = os.path.realpath(filename)
    try:
        existing = os.stat(target)
    except FileNotFoundError:
        existing = None

    if existing is not None:
        if not stat.S_ISREG(existing.st_mode):
            yield target
            return
        if not os.access(target, os.W_OK):
            # A move would succeed, and replace a file marked read-only.
            raise PermissionError(errno.EACCES, "Permission denied", os.fspath(filename))

    partial = os.path.join(
        os.path.dirname(target), f".lynguine-{secrets.token_hex(8)}.part{suffix}"
    )
    try:
        try:
            # Opened this way, a new file gets the usual permissions for this user.
            os.close(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666))
        except PermissionError:
            if existing is None:
                raise PermissionError(
                    errno.EACCES, "Permission denied", os.fspath(filename)
                ) from None
            log.warning(
                f'Cannot create files beside "{filename}", so it is written directly. '
                "If this is interrupted, its contents will be lost."
            )
            partial = target
        except FileNotFoundError:
            raise FileNotFoundError(
                errno.ENOENT, "No such file or directory", os.fspath(filename)
            ) from None

        if partial == target:
            yield target
            return
        if existing is not None:
            # Before writing, so that private contents are never readable by others.
            with suppress(PermissionError):
                os.chown(partial, -1, existing.st_gid)
            os.chmod(partial, stat.S_IMODE(existing.st_mode))
        yield partial
        os.replace(partial, target)
    finally:
        if partial != target:
            with suppress(FileNotFoundError):
                os.remove(partial)
