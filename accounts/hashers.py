from django.contrib.auth.hashers import Argon2PasswordHasher


class OwaspArgon2PasswordHasher(Argon2PasswordHasher):
    """Argon2id with OWASP's baseline parameters: 19 MiB memory, 2 passes, 1 lane.

    Why not Django's default (PBKDF2, 1,000,000 iterations)? It is CPU-bound:
    measured at ~4.6 s per login on the development laptop, and the free
    hosting tier has only a fraction of a CPU. Argon2id is OWASP's first
    recommendation and, being memory-hard, gets its strength from memory
    rather than CPU time (~0.15 s per hash here). The parameters are stored
    inside each hash, so verification keeps working if they change later.
    """

    time_cost = 2
    memory_cost = 19 * 1024  # KiB
    parallelism = 1
