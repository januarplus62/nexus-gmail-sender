"""Kesalahan yang pesannya aman ditampilkan ke pengguna."""


class NexusError(Exception):
    pass


class ConfigError(NexusError):
    pass


class AuthError(NexusError):
    pass


class ValidationError(NexusError):
    pass


class ScanError(NexusError):
    pass


class SendError(NexusError):
    """uncertain=True: koneksi putus di akhir, email mungkin sudah terkirim."""

    def __init__(self, message: str, uncertain: bool = False):
        super().__init__(message)
        self.uncertain = uncertain
