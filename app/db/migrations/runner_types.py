class MigrationError(RuntimeError):
    """A controlled migration could not be completed."""


class MigrationSafetyError(MigrationError):
    """Existing data requires review before a migration can proceed."""
