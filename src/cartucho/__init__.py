"""Cartucho: envia arquivos do PC para o Nintendo Switch por FTP."""

__version__ = "0.1.0"

from .client import CartuchoError, RemoteEntry, SwitchFTP  # noqa: E402

__all__ = ["CartuchoError", "RemoteEntry", "SwitchFTP", "__version__"]
